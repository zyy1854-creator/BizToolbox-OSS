"""First-party enterprise applications. Only server-selected HTTPS destinations."""

import asyncio
import base64
import hashlib
import http.client
import json
import os
import re
import time
from dataclasses import dataclass, field
from typing import Literal
from urllib.parse import urlencode

from starlette.concurrency import run_in_threadpool

from .security import ORIGIN, SECURE, offline

Provider = Literal["dingtalk", "feishu", "wecom"]
NAMES = ("dingtalk", "feishu", "wecom")
DING = "api.dingtalk.com"
TOP = "oapi.dingtalk.com"
WX = "qyapi.weixin.qq.com"
FEISHU = "accounts.feishu.cn"


class Rejected(Exception):
    """Only fixed, non-sensitive reason codes may be returned to the browser."""


@dataclass(frozen=True)
class App:
    provider: str
    tenant: str
    application: str
    secret: str = field(repr=False)

    @property
    def callback(self):
        return f"{ORIGIN}/api/auth/{self.provider}/callback"

    def authorize(self, state, browser, channel):
        params = {
            "state": state,
            "redirect_uri": self.callback,
            "response_type": "code",
        }
        if self.provider == "wecom":
            params.update(appid=self.tenant, agentid=self.application)
            if channel == "workbench":
                params.update(scope="snsapi_base")
                return {
                    "url": "https://open.weixin.qq.com/connect/oauth2/authorize?"
                    + urlencode(params)
                    + "#wechat_redirect"
                }
            params.pop("response_type")
            params.update(login_type="CorpApp")
            return {
                "url": "https://login.work.weixin.qq.com/wwlogin/sso/login?"
                + urlencode(params)
            }
        if self.provider == "dingtalk":
            if channel == "workbench":
                return {
                    "state": state,
                    "corpId": self.tenant,
                    "clientId": self.application,
                }
            params.update(client_id=self.application, scope="openid", prompt="consent")
            return {
                "url": "https://login.dingtalk.com/oauth2/auth?" + urlencode(params)
            }
        challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(browser.encode()).digest())
            .decode()
            .rstrip("=")
        )
        params.update(
            client_id=self.application,
            code_challenge=challenge,
            code_challenge_method="S256",
        )
        return {
            "url": "https://accounts.feishu.cn/open-apis/authen/v1/authorize?"
            + urlencode(params)
        }


def configured(provider):
    prefix = "BIZ_" + provider.upper() + "_"
    tenant, app, secret = (
        os.getenv(prefix + key, "").strip() for key in ("TENANT", "APP", "SECRET")
    )
    if (
        provider not in NAMES
        or not SECURE
        or not secret
        or not all(re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", key) for key in [tenant, app])
        or (provider == "wecom" and not app.isdigit())
    ):
        return None
    return App(provider, tenant, app, secret)


def available(settings):
    if offline():
        return {}
    return {
        name: app
        for name in NAMES
        if settings["initialized"] and settings[name] and (app := configured(name))
    }


@dataclass(frozen=True)
class Member:
    subject: str
    name: str


def required(data, key):
    value = data.get(key)
    if (
        not isinstance(value, str)
        or not value.strip()
        or len(value) > 4096
        or not value.isprintable()
    ):
        raise Rejected("invalid")
    return value


def member(info, key, name):
    uid = required(info, key)
    if "/" in uid or len(uid) > 256 or uid != uid.strip():
        raise Rejected("denied")
    label = info.get(name)
    return Member(
        uid,
        label.strip()[:64]
        if isinstance(label, str) and label.strip() and label.isprintable()
        else "企业成员",
    )


def fetch(host, path, *, query=None, body=None, headers=None, form=False):
    # http.client follows no redirects, reads no proxy settings and logs no URLs.
    if host not in (DING, TOP, WX, FEISHU, "open.feishu.cn"):
        raise ValueError("Unknown identity host")
    if query:
        path += "?" + urlencode(query)
    headers = dict(headers or {})
    data = None
    if body is not None:
        data = (urlencode(body) if form else json.dumps(body)).encode()
        headers["Content-Type"] = (
            "application/x-www-form-urlencoded" if form else "application/json"
        ) + "; charset=utf-8"
    conn = http.client.HTTPSConnection(host, timeout=4)
    try:
        conn.request("POST" if data else "GET", path, body=data, headers=headers)
        response = conn.getresponse()
        if response.status != 200:
            raise Rejected("unavailable" if response.status >= 500 else "denied")
        raw = response.read(262145)
        if len(raw) > 262144:
            raise Rejected("invalid")
        result = json.loads(raw)
        if not isinstance(result, dict):
            raise Rejected("invalid")
        return result
    finally:
        conn.close()


async def call(*args, **kwargs):
    return await run_in_threadpool(fetch, *args, **kwargs)


def checked(obj, field="errcode", nested=None):
    if type(obj.get(field)) is not int or obj[field] != 0 or obj.get("error"):
        raise Rejected("denied")
    if nested:
        obj = obj.get(nested)
        if not isinstance(obj, dict):
            raise Rejected("invalid")
    return obj


async def feishu(app, code, verifier):
    tokens = checked(
        await call(
            FEISHU,
            "/oauth/v3/token",
            form=True,
            body={
                "client_id": app.application,
                "client_secret": app.secret,
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": app.callback,
                "code_verifier": verifier,
            },
        ),
        "code",
    )
    info = checked(
        await call(
            "open.feishu.cn",
            "/open-apis/authen/v1/user_info",
            headers={"Authorization": "Bearer " + required(tokens, "access_token")},
        ),
        "code",
        "data",
    )
    if info.get("tenant_key") != app.tenant:
        raise Rejected("denied")
    return member(info, "open_id", "name")


# Cache only short-lived app credentials. User grants are never cached.
_app_tokens = {}
_token_lock = asyncio.Lock()


async def app_token(app):
    async with _token_lock:
        now = time.monotonic()
        token, until = _app_tokens.get(app, ("", 0))
        if now < until:
            return token
        if app.provider == "wecom":
            result = checked(
                await call(
                    WX,
                    "/cgi-bin/gettoken",
                    query={"corpid": app.tenant, "corpsecret": app.secret},
                )
            )
            token = required(result, "access_token")
            ttl = result.get("expires_in")
        else:
            result = await call(
                DING,
                "/v1.0/oauth2/accessToken",
                body={"appKey": app.application, "appSecret": app.secret},
            )
            token = required(result, "accessToken")
            ttl = result.get("expireIn")
        if type(ttl) is int and ttl > 120:
            _app_tokens[app] = (token, now + min(ttl - 120, 3600))
        return token


async def wecom(app, code):
    token = await app_token(app)
    agent = checked(
        await call(
            WX,
            "/cgi-bin/agent/get",
            query={"access_token": token, "agentid": app.application},
        )
    )
    if str(agent.get("agentid")) != app.application or agent.get("close") != 0:
        raise Rejected("denied")
    grant = checked(
        await call(
            WX, "/cgi-bin/auth/getuserinfo", query={"access_token": token, "code": code}
        )
    )
    uid = grant.get("userid") or grant.get("UserId")
    if (
        not isinstance(uid, str)
        or not uid
        or "/" in uid
        or grant.get("corpid", app.tenant) != app.tenant
    ):
        raise Rejected("denied")
    # getuserinfo alone also returns members outside the app's visible range.
    info = checked(
        await call(
            WX, "/cgi-bin/user/get", query={"access_token": token, "userid": uid}
        )
    )
    if info.get("userid") != uid or info.get("status") != 1:
        raise Rejected("denied")
    return member(info, "userid", "name")


async def dingtalk(app, code, channel):
    token = await app_token(app)

    async def top(endpoint, body):
        return checked(
            await call(
                TOP, "/topapi/" + endpoint, query={"access_token": token}, body=body
            ),
            "errcode",
            "result",
        )

    if channel == "workbench":
        result = await top("v2/user/getuserinfo", {"code": code})
        union = required(result, "unionid")
    else:
        oauth = await call(
            DING,
            "/v1.0/oauth2/userAccessToken",
            body={
                "clientId": app.application,
                "clientSecret": app.secret,
                "grantType": "authorization_code",
                "code": code,
            },
        )
        profile = await call(
            DING,
            "/v1.0/contact/users/me",
            headers={"x-acs-dingtalk-access-token": required(oauth, "accessToken")},
        )
        if (
            oauth.get("corpId", app.tenant) != app.tenant
            or profile.get("corpId", app.tenant) != app.tenant
        ):
            raise Rejected("denied")
        union = required(profile, "unionId")
        result = await top("user/getbyunionid", {"unionid": union})
    uid = required(result, "userid")
    info = await top("v2/user/get", {"userid": uid})
    if (
        result.get("contact_type", 0) != 0
        or info.get("active") is not True
        or info.get("userid") != uid
        or info.get("unionid") != union
        or info.get("corp_id", app.tenant) != app.tenant
        or result.get("corp_id", app.tenant) != app.tenant
    ):
        raise Rejected("denied")
    return member(info, "userid", "name")


async def exchange(app, code, browser, channel):
    try:
        async with asyncio.timeout(15):
            if app.provider == "feishu":
                return await feishu(app, code, browser)
            if app.provider == "wecom":
                return await wecom(app, code)
            return await dingtalk(app, code, channel)
    except (OSError, http.client.HTTPException, ValueError, RecursionError):
        raise Rejected("unavailable") from None
