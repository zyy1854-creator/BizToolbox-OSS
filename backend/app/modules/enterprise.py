"""OAuth state is consumed before any network I/O. Only local IDs own sessions."""

import os
import re
import secrets
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import Field
from sqlalchemy import text

from app.core import providers
from app.core.database import audit, engine, one
from app.core.providers import Provider, Rejected
from app.core.security import COOKIE, SECURE, digest, identity, lock_settings, revoke

from .accounts import Input, issue_session

router = APIRouter(prefix="/api/auth")
RETURN = r"^/(?:tools/[a-z0-9][a-z0-9-]{0,63}|jobs|software|sharing|identities|settings|users|manage-tools|status|password)?$"


class Start(Input):
    intent: Literal["login", "bind"] = "login"
    channel: Literal["browser", "workbench"] = "browser"
    return_to: str = Field(default="/", pattern=RETURN)


class Bridge(Input):
    state: str = Field(max_length=128)
    code: str = Field(max_length=1024)


def flow_cookie(provider):
    return COOKIE + "_flow_" + provider


def session(request):
    return digest(request.cookies.get(COOKIE, ""))


def scope(app):
    return {
        "provider": app.provider,
        "tenant": app.tenant,
        "application": app.application,
    }


async def recent(db, request):
    user = await identity(request, db)
    if not await one(
        db,
        """SELECT 1 FROM sessions WHERE digest=:key
        AND authenticated_at>now()-interval '10 minutes'""",
        key=session(request),
    ):
        raise HTTPException(403, "为保护账号，请退出并重新登录后再操作")
    return user


async def linked(db, uid, apps):
    rows = (
        await db.execute(
            text(
                "SELECT provider,tenant,application FROM user_identities WHERE user_id=:uid"
            ),
            {"uid": uid},
        )
    ).mappings()
    return sorted(
        row["provider"]
        for row in rows
        if row["provider"] in apps and dict(row) == scope(apps[row["provider"]])
    )


@router.get("/providers")
async def entries():
    async with engine.begin() as db:
        settings = await one(db, "SELECT * FROM settings WHERE id=1")
        return ["local", *providers.available(settings)]


@router.get("/identities")
async def identities(request: Request):
    async with engine.begin() as db:
        user = await identity(request, db)
        apps = providers.available(await one(db, "SELECT * FROM settings WHERE id=1"))
        return {"available": list(apps), "linked": await linked(db, user["id"], apps)}


@router.delete("/identities/{provider}")
async def unlink(provider: Provider, request: Request, response: Response):
    async with engine.begin() as db:
        apps = providers.available(await lock_settings(db))
        user = await recent(db, request)
        current = await linked(db, user["id"], apps)
        if provider not in current:
            raise HTTPException(404, "此登录方式未绑定或不可用")
        if not user["password_hash"] and len(current) == 1:
            raise HTTPException(409, "需先绑定其他可用身份，或请管理员设置临时密码")
        await db.execute(
            text("""DELETE FROM user_identities WHERE user_id=:uid AND
           provider=:provider AND tenant=:tenant AND application=:application"""),
            {"uid": user["id"], **scope(apps[provider])},
        )
        await revoke(db, user["id"])
        await audit(db, user["id"], "identity.unlink." + provider, user["id"])
    response.delete_cookie(COOKIE, path="/", secure=SECURE, httponly=True)
    return {"logged_out": True}


@router.post("/{provider}/start")
async def start(provider: Provider, body: Start, request: Request, response: Response):
    state = secrets.token_hex(24)
    browser = secrets.token_urlsafe(48)
    async with engine.begin() as db:
        settings = await one(db, "SELECT * FROM settings WHERE id=1")
        app = providers.available(settings).get(provider)
        if not app:
            raise HTTPException(403, "未启用或缺少企业登录配置")
        uid = None
        if body.intent == "bind":
            uid = (await recent(db, request))["id"]
        elif await one(
            db,
            "SELECT 1 FROM sessions WHERE digest=:key AND expires_at>now()",
            key=session(request),
        ):
            raise HTTPException(409, "当前已登录，请先退出或使用身份绑定")
        await db.execute(
            text("""
        INSERT INTO auth_flows(state_hash,browser_hash,provider,tenant,application,channel,return_to,bind_user,session_hash)
        VALUES(:state,:browser,:provider,:tenant,:application,:channel,:path,:uid,:session)
        """),
            dict(
                scope(app),
                state=digest(state),
                browser=digest(browser),
                channel=body.channel,
                path="/identities" if uid else body.return_to,
                uid=uid,
                session=session(request),
            ),
        )
    response.set_cookie(
        flow_cookie(provider),
        browser,
        httponly=True,
        secure=SECURE,
        samesite="lax",
        max_age=300,
        path="/",
    )
    return app.authorize(state, browser, body.channel)


def active_app(settings, flow):
    app = providers.available(settings).get(flow["provider"])
    if (
        not app
        or app.tenant != flow["tenant"]
        or app.application != flow["application"]
    ):
        raise Rejected("disabled")
    return app


async def consume(provider, state, request, bridge):
    browser = request.cookies.get(flow_cookie(provider), "")
    if not re.fullmatch("[0-9a-f]{48}", state) or not browser:
        raise Rejected("expired")
    async with engine.begin() as db:
        flow = await one(
            db,
            """DELETE FROM auth_flows WHERE state_hash=:state AND browser_hash=:browser
        AND provider=:provider AND session_hash=:session AND expires_at>clock_timestamp()
        AND ((provider='dingtalk' AND channel='workbench')=:bridge) RETURNING *""",
            state=digest(state),
            browser=digest(browser),
            provider=provider,
            session=session(request),
            bridge=bridge,
        )
    if not flow:
        raise Rejected("expired")
    return flow, browser


async def associate(db, app, member, flow, settings):
    provider = app.provider
    key = dict(scope(app), subject=member.subject)
    existing = await one(
        db,
        """SELECT u.* FROM user_identities i JOIN users u ON u.id=i.user_id
      WHERE i.provider=:provider AND i.tenant=:tenant AND i.application=:application
      AND i.subject=:subject FOR UPDATE OF u""",
        **key,
    )
    uid = flow["bind_user"]
    if uid is not None:
        if not await one(
            db,
            """SELECT 1 FROM users u JOIN sessions s ON s.user_id=u.id
            WHERE u.id=:uid AND u.active AND NOT u.must_change AND s.digest=:session
            AND s.expires_at>clock_timestamp() AND s.authenticated_at>now()-interval '10 minutes'
            FOR UPDATE OF u,s""",
            uid=uid,
            session=flow["session_hash"],
        ):
            raise Rejected("expired")
        if existing:
            raise Rejected("conflict")
    elif existing:
        uid = existing["id"]
        if not existing["active"]:
            allowed = os.environ.get("BIZ_DINGTALK_REACTIVATE", "").split(",")
            if (
                provider != "dingtalk"
                or existing["admin"]
                or f"{app.tenant}:{app.application}:{member.subject}" not in allowed
            ):
                raise Rejected("inactive")
            await db.execute(
                text("UPDATE users SET active=true WHERE id=:uid"), {"uid": uid}
            )
            await audit(db, uid, "identity.reactivate.dingtalk", uid)
        if existing["must_change"]:
            raise Rejected("password")
        return uid
    else:
        if not settings["auto_register"]:
            raise Rejected("unlinked")
        uid = (
            await one(
                db,
                """INSERT INTO users(username,display_name,password_hash,admin,must_change)
            VALUES(:name,:display,NULL,false,false) RETURNING id""",
                name="sso_" + secrets.token_hex(12),
                display=member.name,
            )
        )["id"]
        await audit(db, uid, "identity.register." + provider, uid)
    if not await one(
        db,
        """INSERT INTO user_identities(user_id,provider,tenant,application,subject)
        VALUES(:uid,:provider,:tenant,:application,:subject)
        ON CONFLICT DO NOTHING RETURNING user_id""",
        uid=uid,
        **key,
    ):
        raise Rejected("conflict")
    await audit(db, uid, "identity.bind." + provider, uid)
    return uid


async def finish(request, provider, state, code, bridge=False):
    path = "/"
    try:
        flow, browser = await consume(provider, state, request, bridge)
        path = flow["return_to"]
        if not code or len(code) > 1024 or not code.isprintable():
            raise Rejected("cancelled")
        async with engine.begin() as db:
            app = active_app(await one(db, "SELECT * FROM settings WHERE id=1"), flow)
        member = await providers.exchange(app, code, browser, flow["channel"])
        binding = flow["bind_user"] is not None
        location = path + ("?identity=bound" if binding else "")
        response = (
            JSONResponse({"redirect": location})
            if bridge
            else RedirectResponse(location, status_code=303)
        )
        async with engine.begin() as db:
            # Serialize short identity writes with account changes. No platform call here.
            settings = await lock_settings(db)
            active_app(settings, flow)
            uid = await associate(db, app, member, flow, settings)
            if not binding:
                await audit(db, uid, "identity.login." + provider, uid)
                await issue_session(db, request, response, uid)
    except Rejected as reason:
        location = path + "?identity=" + str(reason)
        response = (
            JSONResponse({"redirect": location})
            if bridge
            else RedirectResponse(location, status_code=303)
        )
    response.headers["Referrer-Policy"] = "no-referrer"
    if "identity=expired" not in location:
        response.delete_cookie(
            flow_cookie(provider), path="/", secure=SECURE, httponly=True
        )
    return response


@router.get("/{provider}/callback")
async def callback(provider: Provider, request: Request):
    args = request.query_params
    states = args.getlist("state")
    codes = args.getlist("code")
    if provider == "dingtalk":
        codes += args.getlist("authCode")
    return await finish(
        request,
        provider,
        states[0] if len(states) == 1 else "",
        codes[0] if len(codes) == 1 and "error" not in args else "",
    )


@router.post("/dingtalk/complete")
async def bridge_callback(body: Bridge, request: Request):
    return await finish(request, "dingtalk", body.state, body.code, True)
