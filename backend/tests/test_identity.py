"""Real disposable PostgreSQL and provider response fixtures. Never contact a tenant."""

import os
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import make_url

from app.core import providers as p
from app.core.database import engine
from app.core.security import COOKIE, ORIGIN, digest
from app.main import app
from app.modules.enterprise import flow_cookie

ORIGIN_HEADER = {"origin": ORIGIN, "Content-Type": "application/json"}
TARGET = "/tools/json-formatter"
AUTH = "/api/auth/"
if (
    make_url(os.environ["BIZ_DATABASE_URL"]).database != "biz_w01_test"
    or os.getenv("BIZ_TEST_DATABASE") != "biz_w01_test"
):
    raise RuntimeError("disposable test DB required")


async def sql(stmt, params):
    async with engine.begin() as db:
        rows = await db.execute(text(stmt), params)
        if rows.returns_rows:
            return rows.mappings().all()


class Fake:
    member = "member-a"
    tenant = "team"
    visible = True
    external = False
    agent = 105

    def __init__(self):
        self.calls = []

    def __call__(self, host, path, **kw):
        self.calls.append((host, path, kw))
        ok = {"errcode": 0}
        person = {
            "userid": self.member,
            "unionid": "union",
            "active": self.visible,
            "name": "同名",
            "status": 1 if self.visible else 2,
        }
        if path == "/v1.0/oauth2/accessToken" or path == "/v1.0/oauth2/userAccessToken":
            return {"accessToken": "token"}
        if path == "/v1.0/contact/users/me":
            return {"unionId": "union"}
        if path in (
            "/topapi/user/getbyunionid",
            "/topapi/v2/user/getuserinfo",
            "/topapi/v2/user/get",
        ):
            return {**ok, "result": {**person, "corp_id": self.tenant}}
        if path == "/oauth/v3/token":
            assert host == "accounts.feishu.cn" and kw["form"]
            return {"code": 0, "access_token": "token"}
        if path == "/open-apis/authen/v1/user_info":
            return {
                "code": 0,
                "data": {
                    "tenant_key": self.tenant,
                    "open_id": self.member,
                    "name": "同名",
                },
            }
        if path == "/cgi-bin/gettoken":
            assert kw["query"]["corpid"] == "team"
            return {**ok, "access_token": "token"}
        if path == "/cgi-bin/agent/get":
            return {**ok, "agentid": self.agent, "close": 0}
        if path == "/cgi-bin/auth/getuserinfo":
            return (
                {**ok, "openid": "visitor"}
                if self.external
                else {**ok, "userid": self.member, "corpid": self.tenant}
            )
        if path == "/cgi-bin/user/get":
            return {**ok, **person}
        raise AssertionError(path)


@pytest.fixture
def lab(monkeypatch):
    fake = Fake()
    monkeypatch.setattr(p, "fetch", fake)
    monkeypatch.setattr(p, "_app_tokens", {})
    monkeypatch.setattr(p, "SECURE", True)
    monkeypatch.delenv("BIZ_DINGTALK_REACTIVATE", raising=False)
    for platform in p.NAMES:
        for k, v in {
            "TENANT": "team",
            "APP": "105",
            "SECRET": "only-on-server",
        }.items():
            monkeypatch.setenv(f"BIZ_{platform.upper()}_{k}", v)
    with TestClient(app, follow_redirects=False) as client:

        def run(stmt, **params):
            return client.portal.call(sql, stmt, params)

        old = dict(
            run(
                "SELECT initialized,dingtalk,feishu,wecom,auto_register FROM settings WHERE id=1"
            )[0]
        )
        seq = run("SELECT last_value,is_called FROM users_id_seq")[0]
        run(
            "UPDATE settings SET initialized=true,dingtalk=true,feishu=true,wecom=true,auto_register=true WHERE id=1"
        )
        try:
            yield client, run, fake
        finally:
            run("DELETE FROM auth_flows WHERE tenant='team'")
            run(
                "DELETE FROM audit_logs WHERE actor_id IN (SELECT id FROM users WHERE username LIKE 'sso\\_%')"
            )
            run("DELETE FROM users WHERE username LIKE 'sso\\_%'")
            run(
                "SELECT setval('users_id_seq',:v,:called)",
                v=seq["last_value"],
                called=seq["is_called"],
            )
            run(
                "UPDATE settings SET initialized=:initialized,dingtalk=:dingtalk,feishu=:feishu,wecom=:wecom,auto_register=:auto_register WHERE id=1",
                **old,
            )


def begin(client, name="feishu", channel="browser", bind=False):
    headers = ORIGIN_HEADER.copy()
    if bind:
        headers["X-CSRF-Token"] = client.get(AUTH + "me").json()["csrf"]
    res = client.post(
        AUTH + name + "/start",
        headers=headers,
        json={
            "channel": channel,
            "intent": "bind" if bind else "login",
            "return_to": TARGET,
        },
    )
    assert res.status_code == 200, res.text
    assert "only-on-server" not in res.text and "HttpOnly" in res.headers["set-cookie"]
    data = res.json()
    if "url" in data:
        url = urlsplit(data["url"])
        params = parse_qs(url.query)
        assert params["redirect_uri"] == [ORIGIN + AUTH + name + "/callback"]
        if name == "feishu":
            assert params["code_challenge_method"] == ["S256"]
        if name == "wecom":
            assert url.hostname == (
                "open.weixin.qq.com"
                if channel == "workbench"
                else "login.work.weixin.qq.com"
            )
        return params["state"][0]
    assert data["corpId"] == "team" and data["clientId"] == "105"
    return data["state"]


def callback(client, state, name="feishu", code="sample", headers=None):
    res = client.get(
        AUTH + name + "/callback",
        params={"state": state, "code": code},
        headers=headers,
    )
    assert res.status_code == 303, res.text
    return res.headers["location"]


def actor(client):
    session = client.get(AUTH + "me").json()
    return session["user"], {**ORIGIN_HEADER, "X-CSRF-Token": session["csrf"]}


@pytest.mark.parametrize("name", p.NAMES)
def test_channels_and_registration(lab, name):
    c, db, fake = lab
    assert c.get(AUTH + "providers").json() == ["local", *p.NAMES]
    db("UPDATE settings SET auto_register=false")
    assert callback(c, begin(c, name), name) == TARGET + "?identity=unlinked"
    db("UPDATE settings SET auto_register=true")
    assert callback(c, begin(c, name), name) == TARGET
    user, h = actor(c)
    assert not user["admin"] and not user["local_password"] and not user["must_change"]
    assert c.delete(AUTH + "identities/" + name, headers=h).status_code == 409
    old = c.cookies[COOKIE]
    c.cookies.clear()
    state = begin(c, name, "workbench")
    if name == "dingtalk":
        assert callback(c, state, name) == "/?identity=expired"
        res = c.post(
            AUTH + "dingtalk/complete",
            json={"state": state, "code": "123"},
            headers=ORIGIN_HEADER,
        )
        assert res.json() == {"redirect": TARGET}
    else:
        assert callback(c, state, name) == TARGET
    assert c.cookies[COOKIE] != old and actor(c)[0] == user
    c.cookies.clear()
    fake.member = "member-b"
    assert callback(c, begin(c, name), name) == TARGET
    other, _ = actor(c)
    assert user["display_name"] == other["display_name"] and user["id"] != other["id"]
    c.cookies.clear()
    assert (
        c.post(
            AUTH + "login",
            json={"username": user["username"], "password": "arbitrary-password"},
            headers=ORIGIN_HEADER,
        ).status_code
        == 401
    )


@pytest.mark.parametrize("name", p.NAMES)
def test_scope(lab, name):
    c, db, fake = lab
    fake.tenant = "another-org"
    assert callback(c, begin(c, name), name).endswith("identity=denied")
    fake.tenant = "team"
    if name != "feishu":
        fake.visible = False
        assert callback(c, begin(c, name), name).endswith("identity=denied")
    if name == "wecom":
        fake.external = True
        assert callback(c, begin(c, name), name).endswith("identity=denied")
    assert not db("SELECT 1 FROM user_identities")
    assert c.get(AUTH + "me").status_code == 401


def test_state_and_settings(lab, monkeypatch):
    c, db, fake = lab
    for path in [
        "//outside",
        "/\\host",
        "https://other.invalid",
        "/tools/b?auth=1",
        "/%2fhost",
    ]:
        assert (
            c.post(
                AUTH + "feishu/start", headers=ORIGIN_HEADER, json={"return_to": path}
            ).status_code
            == 422
        )
    state = begin(c)
    cookie = c.cookies[flow_cookie("feishu")]
    c.cookies.clear()
    assert callback(c, state).endswith("identity=expired")
    headers = {"cookie": flow_cookie("feishu") + "=" + cookie}
    assert callback(c, state, "wecom", headers=headers).endswith("identity=expired")
    assert not fake.calls
    assert callback(c, state, headers=headers) == TARGET
    assert fake.calls[0][2]["body"]["code_verifier"] == cookie
    assert callback(c, state, headers=headers).endswith("identity=expired")
    assert len(fake.calls) == 2
    c.cookies.clear()
    state = begin(c)
    db("UPDATE auth_flows SET expires_at=now() WHERE state_hash=:s", s=digest(state))
    assert callback(c, state).endswith("identity=expired")
    assert callback(c, begin(c), code="").endswith("identity=cancelled")
    state = begin(c)
    db("UPDATE settings SET feishu=false")
    assert callback(c, state).endswith("identity=disabled")
    monkeypatch.delenv("BIZ_DINGTALK_SECRET")
    monkeypatch.setenv("BIZ_WECOM_APP", "invalid")
    assert c.get(AUTH + "providers").json() == ["local"]
    assert (
        c.post(AUTH + "wecom/start", headers=ORIGIN_HEADER, json={}).status_code == 403
    )


def test_binding_revocation_conflicts(lab):
    c, db, fake = lab
    assert callback(c, begin(c)) == TARGET
    user, _h = actor(c)
    assert (
        c.post(
            AUTH + "wecom/start", headers=ORIGIN_HEADER, json={"intent": "bind"}
        ).status_code
        == 403
    )
    assert (
        callback(c, begin(c, "wecom", bind=True), "wecom")
        == "/identities?identity=bound"
    )
    assert c.get(AUTH + "identities").json()["linked"] == ["feishu", "wecom"]
    first = c.cookies[COOKIE]
    c.cookies.clear()
    fake.member = "member-b"
    assert callback(c, begin(c)) == TARGET
    fake.member = "member-a"
    assert callback(c, begin(c, "wecom", bind=True), "wecom").endswith(
        "identity=conflict"
    )
    c.cookies.clear()
    assert callback(c, begin(c, "wecom"), "wecom") == TARGET
    assert actor(c)[0] == user
    assert c.delete(AUTH + "identities/wecom", headers=actor(c)[1]).status_code == 200
    assert (
        c.get(AUTH + "me", headers={"cookie": COOKIE + "=" + first}).status_code == 401
    )
    assert db("SELECT action FROM audit_logs WHERE action='identity.unlink.wecom'")
    assert callback(c, begin(c)) == TARGET
    state = begin(c, "dingtalk", bind=True)
    db("DELETE FROM sessions WHERE user_id=:uid", uid=user["id"])
    assert callback(c, state, "dingtalk").endswith("identity=expired")


def test_compatibility_is_explicit_and_scoped(lab, monkeypatch):
    c, db, _ = lab
    assert callback(c, begin(c, "dingtalk"), "dingtalk") == TARGET
    uid = actor(c)[0]["id"]
    db("UPDATE users SET active=false WHERE id=:uid", uid=uid)
    c.cookies.clear()
    assert callback(c, begin(c, "dingtalk"), "dingtalk").endswith("identity=inactive")
    monkeypatch.setenv("BIZ_DINGTALK_REACTIVATE", "another:105:member-a")
    assert callback(c, begin(c, "dingtalk"), "dingtalk").endswith("identity=inactive")
    monkeypatch.setenv("BIZ_DINGTALK_REACTIVATE", "team:105:member-a")
    assert callback(c, begin(c, "dingtalk"), "dingtalk") == TARGET
    assert db("SELECT 1 FROM audit_logs WHERE action='identity.reactivate.dingtalk'")
    c.cookies.clear()
    db("UPDATE users SET active=false,admin=true WHERE id=:uid", uid=uid)
    assert callback(c, begin(c, "dingtalk"), "dingtalk").endswith("identity=inactive")


def test_simultaneous_first_login(lab):
    c, db, _ = lab
    flows = []
    for _ in range(2):
        c.cookies.clear()
        state = begin(c)
        flows.append(
            (
                state,
                {
                    "cookie": flow_cookie("feishu")
                    + "="
                    + c.cookies[flow_cookie("feishu")]
                },
            )
        )
    with ThreadPoolExecutor(2) as pool:
        results = list(
            pool.map(lambda pair: callback(c, pair[0], headers=pair[1]), flows)
        )
    assert results == [TARGET, TARGET]
    assert len(db("SELECT * FROM user_identities")) == 1
    assert len(db("SELECT * FROM users WHERE username LIKE 'sso\\_%'")) == 1


def test_wrong_agent_and_transport_failure(lab, monkeypatch):
    c, db, fake = lab
    fake.agent = 106
    assert callback(c, begin(c, "wecom"), "wecom").endswith("identity=denied")

    def fail(*args, **kw):
        raise TimeoutError("sensitive upstream response")

    monkeypatch.setattr(p, "fetch", fail)
    state = begin(c)
    assert callback(c, state) == TARGET + "?identity=unavailable"
    assert callback(c, state).endswith("identity=expired")
    assert not db("SELECT 1 FROM user_identities")
    monkeypatch.setattr(p, "SECURE", False)
    assert c.get(AUTH + "providers").json() == ["local"]


def test_local_prebinding_and_freshness(lab):
    c, db, _ = lab
    db("UPDATE settings SET auto_register=false")
    # Test-only local account with a real session. Never use a pre-seeded shared password.
    uid = db("""INSERT INTO users(username,display_name,password_hash,must_change)
        VALUES('sso_fixture','普通用户','unused',false) RETURNING id""")[0]["id"]
    c.cookies.set(COOKIE, "session-local")
    db(
        "INSERT INTO sessions(digest,user_id,expires_at) VALUES(:session,:uid,now()+interval '1 hour')",
        session=digest("session-local"),
        uid=uid,
    )
    assert callback(c, begin(c, "feishu", bind=True)) == "/identities?identity=bound"
    c.cookies.clear()
    assert callback(c, begin(c)) == TARGET
    assert actor(c)[0]["id"] == uid
    db(
        "UPDATE sessions SET authenticated_at=now()-interval '15 minutes' WHERE user_id=:uid",
        uid=uid,
    )
    assert (
        c.post(
            AUTH + "wecom/start", json={"intent": "bind"}, headers=actor(c)[1]
        ).status_code
        == 403
    )
    assert c.delete(AUTH + "identities/feishu", headers=actor(c)[1]).status_code == 403


def test_concurrent_replay_consumes_once(lab):
    c, db, fake = lab
    state = begin(c)
    headers = {"cookie": flow_cookie("feishu") + "=" + c.cookies[flow_cookie("feishu")]}
    with ThreadPoolExecutor(2) as pool:
        results = list(
            pool.map(lambda _: callback(c, state, headers=headers), range(2))
        )
    assert sorted(results) == ["/?identity=expired", TARGET]
    assert len(fake.calls) == 2
    assert len(db("SELECT 1 FROM user_identities")) == 1


def test_registration_and_source_rechecked_after_exchange(lab, monkeypatch):
    c, db, _ = lab

    async def switch_off(app, *args):
        await sql("UPDATE settings SET feishu=false", {})
        return p.Member("late", "同名")

    monkeypatch.setattr(p, "exchange", switch_off)
    assert callback(c, begin(c)) == TARGET + "?identity=disabled"
    assert not db("SELECT 1 FROM user_identities")
    assert c.get(AUTH + "me").status_code == 401
