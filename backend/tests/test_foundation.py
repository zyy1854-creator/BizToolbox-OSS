"""Only for a freshly migrated, dedicated PostgreSQL database."""

import asyncio
import base64
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from io import BytesIO
from uuid import uuid4

from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import text
from sqlalchemy.engine import make_url

from app.core.database import engine, one
from app.core.security import COOKIE, ORIGIN, SETUP_KEY
from app.main import app
from app.service import tick

url = make_url(os.environ["BIZ_DATABASE_URL"])
if url.database != "biz_w01_test" or os.getenv("BIZ_TEST_DATABASE") != url.database:
    raise RuntimeError(
        "Refusing to run without an explicit, disposable biz_w01_test database"
    )

headers = {"origin": ORIGIN}


def test_input_errors_do_not_echo_secrets():
    with TestClient(app) as client:
        bad = {"password": "short-pw", "username": "owner"}
        response = client.post("/api/auth/login", json=bad, headers=headers)
        assert response.status_code == 422
        assert response.json()["code"] == "invalid_input"
        assert bad["password"] not in response.text
        assert response.headers["x-request-id"]
        assert client.get("/api/admin/users").status_code == 401


def logo(width):
    data = BytesIO()
    Image.new("RGB", (width, 16)).save(data, format="PNG")
    return "data:image/png;base64," + base64.b64encode(data.getvalue()).decode()


def login(client, name, password, status=200):
    client.cookies.clear()  # Independent simulated browser
    r = client.post(
        "/api/auth/login",
        json={"username": name, "password": password},
        headers=headers,
    )
    assert r.status_code == status, r.text
    if status == 200:
        assert "HttpOnly" in r.headers["set-cookie"]
        return {
            "cookie": COOKIE + "=" + r.cookies[COOKIE],
            "origin": ORIGIN,
            "X-CSRF-Token": r.json()["csrf"],
        }


def test_foundation():
    secret = "unique-test-secret"
    setup = {
        "name": "合成组织",
        "username": "owner",
        "password": secret,
        "key": SETUP_KEY,
    }
    with TestClient(app) as client:
        assert client.get("/api/health/live").json() == {"api": "ok"}
        assert client.get("/api/health").json()["worker"] == "offline"
        assert client.get("/api/bootstrap").json()["initialized"] is False
        assert client.post("/api/setup", json=setup).status_code == 403
        assert (
            client.post(
                "/api/setup", json={**setup, "key": "bad"}, headers=headers
            ).status_code
            == 403
        )
        with ThreadPoolExecutor(4) as pool:
            outcomes = list(
                pool.map(
                    lambda _: (
                        client.post(
                            "/api/setup", json=setup, headers=headers
                        ).status_code
                    ),
                    range(4),
                )
            )
        assert sorted(outcomes) == [201, 409, 409, 409]
        owner = login(client, "Owner", secret)
        assert len(client.get("/api/admin/users", headers=owner).json()) == 1
        settings = client.get("/api/settings", headers=owner).json()
        assert not settings["sharing"] and not settings["software"]
        assert settings["audit_days"] == 90
        assert client.get("/api/modules/software", headers=owner).status_code == 403
        settings.update(
            software=True,
            sharing=True,
            name="实验室",
            logo=logo(64),
            max_upload_mb=12,
            retention_minutes=17,
            audit_days=60,
            dingtalk=True,
            feishu=True,
            wecom=True,
        )
        save = "/api/admin/settings"
        assert client.put(save, json=settings, headers=headers).status_code == 403
        assert (
            client.put(
                save, json={**settings, "logo": logo(513)}, headers=owner
            ).status_code
            == 422
        )
        assert (
            client.put(
                save,
                json=settings,
                headers={**owner, "origin": "https://untrusted.invalid"},
            ).status_code
            == 403
        )
        assert (
            client.put(
                save, json={**settings, "local": False}, headers=owner
            ).status_code
            == 422
        )
        assert (
            client.put(
                save,
                json={**settings, "logo": "https://example.invalid/a"},
                headers=owner,
            ).status_code
            == 422
        )
        assert client.put(save, json=settings, headers=owner).json() == settings
        assert client.get("/api/auth/providers").json() == ["local"]
        for name in ("software", "sharing"):
            assert client.get("/api/modules/" + name, headers=owner).status_code == 200
        account = "/api/admin/users"
        new = {
            "username": "alice",
            "display_name": "员工甲",
            "password": "temporary-pass",
            "admin": False,
        }
        assert client.post(account, json=new, headers=owner).status_code == 201
        assert client.post(account, json=new, headers=owner).status_code == 409
        for action in [{"active": False}, {"admin": False}]:
            assert (
                client.patch(account + "/1", json=action, headers=owner).status_code
                == 409
            )
        user = login(client, "alice", new["password"])
        assert client.get("/api/auth/me", headers=user).json()["user"]["must_change"]
        assert client.get("/api/settings", headers=user).status_code == 403
        change = {"current": new["password"], "password": "alice-secret"}
        assert (
            client.post("/api/auth/password", json=change, headers=user).status_code
            == 200
        )
        assert client.get("/api/auth/me", headers=user).status_code == 401
        user = login(client, "alice", change["password"])
        check_catalog(client, owner, user)
        assert client.get(account, headers=user).status_code == 403
        assert client.put(save, json=settings, headers=user).status_code == 403
        assert client.get("/api/modules/sharing", headers=user).status_code == 200
        settings.update(software=False, sharing=False)
        assert client.put(save, json=settings, headers=owner).status_code == 200
        for name in ("software", "sharing"):
            assert client.get("/api/modules/" + name, headers=user).status_code == 403
        target = account + "/2"
        assert (
            client.patch(
                target, json={"password": "reset-secret"}, headers=owner
            ).status_code
            == 200
        )
        assert client.get("/api/auth/me", headers=user).status_code == 401
        user = login(client, "alice", "reset-secret")
        assert (
            client.patch(target, json={"active": False}, headers=owner).status_code
            == 200
        )
        assert client.get("/api/auth/me", headers=user).status_code == 401
        login(client, "alice", "reset-secret", 401)
        assert (
            client.patch(target, json={"active": True}, headers=owner).status_code
            == 200
        )
        user = login(client, "alice", "reset-secret")
        assert (
            client.patch(target, json={"admin": True}, headers=owner).status_code == 200
        )
        assert client.get("/api/auth/me", headers=user).status_code == 401
        assert (
            client.patch(
                account + "/1", json={"active": False}, headers=owner
            ).status_code
            == 409
        )
        records = client.get(
            "/api/admin/records?day=" + datetime.now(UTC).date().isoformat(),
            headers=owner,
        )
        actions = [r["action"] for r in records.json()["items"]]
        assert {
            "account.create",
            "account.password",
            "account.admin.on",
            "account.active.off",
            "account.active.on",
        } <= set(actions)
        assert any("software=false" in action for action in actions)
        assert all(
            token not in records.text
            for token in [
                secret,
                "reset-secret",
                new["password"],
                change["password"],
                owner["X-CSRF-Token"],
                settings["logo"],
            ]
        )
        assert (
            client.post("/api/auth/logout", headers=owner, json={}).status_code == 200
        )
        assert client.get("/api/auth/me", headers=owner).status_code == 401

    with TestClient(app) as fresh:
        assert fresh.get("/api/bootstrap").json()["name"] == "实验室"
        assert fresh.post("/api/setup", json=setup, headers=headers).status_code == 409
        owner = login(fresh, "owner", secret)
        assert fresh.get("/api/settings", headers=owner).json() == settings
        # Two fully activated admins try to remove their own privileges simultaneously.
        second = {
            "username": "backup",
            "display_name": "备用管理员",
            "admin": True,
            "password": "initial-backup",
        }
        created = fresh.post(account, json=second, headers=owner)
        assert created.status_code == 201
        backup_id = created.json()["id"]
        temporary = login(fresh, "backup", second["password"])
        assert (
            fresh.post(
                "/api/auth/password",
                json={"current": second["password"], "password": "new-backup"},
                headers=temporary,
            ).status_code
            == 200
        )
        backup = login(fresh, "backup", "new-backup")

        def demote(pair):
            uid, session = pair
            return fresh.patch(
                f"{account}/{uid}", json={"admin": False}, headers=session
            ).status_code

        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(demote, [(1, owner), (backup_id, backup)]))
        assert sorted(results) == [200, 409]
        survivor = [owner, backup][results.index(409)]
        admins = fresh.get(account, headers=survivor).json()
        assert (
            sum(u["admin"] and u["active"] and not u["must_change"] for u in admins)
            == 1
        )
        for _ in range(5):
            login(fresh, "alice", "wrong-password", 401)
        login(fresh, "alice", "reset-secret", 401)

        async def backoff(seconds):
            async with engine.begin() as db:
                row = await one(
                    db,
                    "SELECT failures,extract(epoch from retry_after-now()) AS delay FROM users WHERE username='alice'",
                )
                assert seconds - 10 < row["delay"] <= seconds
                await db.execute(
                    text(
                        "UPDATE users SET retry_after=now()-interval '1 second' WHERE username='alice'"
                    )
                )

        fresh.portal.call(backoff, 60)
        login(fresh, "alice", "wrong-password", 401)
        fresh.portal.call(backoff, 120)
        login(fresh, "alice", "reset-secret")
    asyncio.run(check_maintenance())


async def check_maintenance():
    async with engine.begin() as db:
        await db.execute(
            text("""
            INSERT INTO audit_logs(actor_id, action, created_at)
            VALUES (1, 'old', now()-interval '61 days'), (1, 'recent', now()-interval '59 days')
        """)
        )
        await db.execute(
            text("""
            INSERT INTO sessions(digest,user_id,expires_at) VALUES ('expired',1,now()-interval '1 hour')
        """)
        )
    await tick("maintenance")
    async with engine.begin() as db:
        assert await one(db, "SELECT id FROM audit_logs WHERE action='recent'")
        assert not await one(db, "SELECT id FROM audit_logs WHERE action='old'")
        assert not await one(db, "SELECT user_id FROM sessions WHERE digest='expired'")
    await engine.dispose()


def check_catalog(client, owner, user):
    catalog = "/api/tools"
    manage = "/api/admin/tools"
    key = "/json-formatter"
    detail = catalog + key
    stats = "/api/admin/usage?day=" + datetime.now(UTC).date().isoformat()
    assert client.get(manage, headers=user).status_code == 403
    assert client.get(stats, headers=user).status_code == 403
    assert client.get(catalog + "/unknown", headers=user).status_code == 404
    preference = {"enabled": False, "position": 0}
    assert client.put(manage + key, headers=user, json=preference).status_code == 403
    assert (
        client.put(manage + "/unknown", headers=owner, json=preference).status_code
        == 404
    )
    assert client.put(manage + key, headers=owner, json=preference).status_code == 200
    assert not any(
        t["id"] == "json-formatter" for t in client.get(catalog, headers=user).json()
    )
    assert client.get(detail, headers=owner).status_code == 404
    event = {"event_id": str(uuid4())}
    assert client.post(detail + "/uses", headers=user, json=event).status_code == 404
    preference["enabled"] = True
    assert client.put(manage + key, headers=owner, json=preference).status_code == 200
    assert client.get(catalog, headers=user).json()[0]["id"] == "json-formatter"
    assert (
        client.post(
            detail + "/uses", headers=user, json={**event, "input": "blocked"}
        ).status_code
        == 422
    )
    with ThreadPoolExecutor(4) as pool:
        results = list(
            pool.map(
                lambda _: client.post(
                    detail + "/uses", headers=user, json=event
                ).json(),
                range(4),
            )
        )
    assert sum(r["counted"] for r in results) == 1
    assert client.get(stats, headers=owner).json() == {"json-formatter": 1}
