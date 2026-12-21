"""Three independent sessions against the disposable PostgreSQL database."""

import hashlib
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import make_url

from app.core import library, storage
from app.core.database import engine
from app.core.security import COOKIE, ORIGIN, csrf, digest
from app.main import app
from app.service import tick

if (
    make_url(os.environ["BIZ_DATABASE_URL"]).database != "biz_w01_test"
    or os.getenv("BIZ_TEST_DATABASE") != "biz_w01_test"
):
    raise RuntimeError("disposable test DB required")

MARK = "private-body-7"
PAYLOAD = MARK.encode() + b"<script>never</script>"
DAY = datetime.now(UTC).date().isoformat()


async def sql(stmt):
    async with engine.begin() as db:
        result = await db.execute(text(stmt))
        if result.returns_rows:
            return result.mappings().all()


@pytest.fixture
def lab(tmp_path, monkeypatch):
    monkeypatch.delenv("BIZ_ACCEL", raising=False)
    monkeypatch.setattr(library, "ROOT", tmp_path / "assets")
    monkeypatch.setattr(storage, "ROOT", tmp_path / "temporary")
    with TestClient(app) as client:
        call = client.portal.call
        users = []
        prior = call(sql, "SELECT software,sharing,audit_days FROM settings")[0]
        for uid in (-71, -72, -73):
            token = uuid4().hex
            call(
                sql,
                f"""INSERT INTO users(id,username,display_name,admin,password_hash,must_change) OVERRIDING SYSTEM VALUE VALUES ({uid},'demo{uid}','A',{uid == -71},'unused',false)""",
            )
            call(
                sql,
                f"""INSERT INTO sessions(digest,user_id,expires_at) VALUES ('{digest(token)}',{uid},now()+interval '1 hour')""",
            )
            users.append(
                {
                    "cookie": COOKIE + "=" + token,
                    "origin": ORIGIN,
                    "X-CSRF-Token": csrf(token),
                }
            )
        call(sql, "UPDATE settings SET software=true,sharing=true,audit_days=90")
        try:
            yield client, call, *users
        finally:
            for statement in [
                "DELETE FROM download_logs WHERE actor_id IN (-71,-72,-73)",
                "DELETE FROM audit_logs WHERE actor_id IN (-71,-72,-73)",
                "DELETE FROM job_events WHERE job_id IN (SELECT id FROM jobs WHERE owner_id=-72)",
                "DELETE FROM jobs WHERE owner_id=-72",
                "DELETE FROM shared_tools WHERE author_id IN (-71,-72,-73)",
                "DELETE FROM software_releases WHERE name='OpenDemo'",
                "DELETE FROM software_categories WHERE name LIKE 'W07%'",
                "DELETE FROM library_assets WHERE owner_id IN (-71,-72,-73)",
                "DELETE FROM users WHERE id IN (-71,-72,-73)",
                f"""UPDATE settings SET software={prior["software"]},sharing={prior["sharing"]},audit_days={prior["audit_days"]}""",
            ]:
                call(sql, statement)


def upload(c, h, module="sharing", payload=PAYLOAD, **extra):
    return c.post(
        f"/api/{module}/uploads",
        headers={
            **h,
            "content-type": "application/octet-stream",
            "x-file-ext": "zip",
            **extra,
        },
        content=payload,
    )


def download(module, row):
    return f"/api/{module}/{row['id']}/download?revision={row['revision']}"


def test_revoked_sessions_cannot_read_or_download(lab, monkeypatch):
    c, call, admin, author, peer = lab
    row = c.post(
        "/api/sharing",
        headers=author,
        json={
            "name": "示例",
            "description": MARK,
            "asset_id": upload(c, author).json()["id"],
        },
    ).json()
    link = download("sharing", row)
    original = storage.digest

    def revoke_during_verification(file):
        result = original(file)
        call(sql, "UPDATE users SET active=false WHERE id=-72")
        return result

    monkeypatch.setattr(storage, "digest", revoke_during_verification)
    assert c.get(link, headers=author).status_code == 401
    assert not call(sql, "SELECT id FROM download_logs WHERE actor_id=-72")
    call(sql, "UPDATE users SET active=false WHERE id=-71")
    for endpoint in (
        "/api/software",
        "/api/sharing",
        link,
        f"/api/admin/report?day={DAY}",
        f"/api/admin/records?day={DAY}&kind=audit",
    ):
        for headers in ({}, author, admin):
            assert c.get(endpoint, headers=headers).status_code == 401
    assert upload(c, author).status_code == 401
    assert c.get(link, headers=peer).status_code == 404


def test_software_and_integrity(lab, monkeypatch):
    c, call, admin, user, _ = lab
    root = "/api/software"
    assert c.get(root, headers=user).json() == {"items": [], "categories": []}
    assert upload(c, user, "software").status_code == 403
    cat = c.post(root + "/categories", json={"name": "W07"}, headers=admin).json()["id"]
    assert (
        c.post(root + "/categories", json={"name": "w07"}, headers=admin).status_code
        == 409
    )
    assert (
        c.put(
            root + "/categories/" + cat, json={"name": "W07 工具"}, headers=admin
        ).status_code
        == 200
    )
    up = upload(c, admin, "software").json()
    assert up["sha256"] == hashlib.sha256(PAYLOAD).hexdigest()
    body = {
        "name": "OpenDemo",
        "category_id": cat,
        "version": "v1",
        "license_note": "内部授权",
        "asset_id": up["id"],
        "enabled": True,
    }
    assert c.post(root, headers=user, json=body).status_code == 403
    row = c.post(root, headers=admin, json=body).json()
    assert (
        c.request(
            "DELETE", root + "/categories/" + cat, headers=admin, json={}
        ).status_code
        == 409
    )
    assert c.post(root, headers=admin, json=body).status_code == 409
    assert (
        c.get(root + "?q=EndE&category_id=" + cat, headers=user).json()["items"][0][
            "sha256"
        ]
        == up["sha256"]
    )
    assert not c.get(root + "?q=%25", headers=user).json()["items"]
    link = download("software", row)
    assert c.get(link, headers=user).content == PAYLOAD
    library.path(up["id"]).write_bytes(b"tampered")
    assert c.get(link, headers=user).status_code == 409
    result = c.put(
        root + "/" + row["id"],
        headers=admin,
        json={**body, "enabled": False, "revision": 1},
    )
    assert result.status_code == 200
    assert c.get(link, headers=user).status_code == 404
    assert c.get(download("software", result.json()), headers=admin).status_code == 404
    web = {
        **body,
        "version": "v2",
        "asset_id": None,
        "website": "https://docs.example.org/w07",
    }
    for bad in (
        "javascript:alert(1)",
        "https://127.0.0.1/example",
        "https://admin:x@docs.example.org",
    ):
        assert (
            c.post(root, headers=admin, json={**web, "website": bad}).status_code == 422
        )
    row = c.post(root, headers=admin, json=web).json()
    href = download("software", row)
    response = c.get(href, headers=user, follow_redirects=False)
    assert (
        response.status_code == 303 and response.headers["location"] == web["website"]
    )
    with monkeypatch.context() as env:
        env.setenv("BIZ_OFFLINE", "1")
        assert c.get("/api/bootstrap").json()["offline"] is True
        assert c.get(href, headers=user, follow_redirects=False).status_code == 403
        assert c.get("/api/auth/providers").json() == ["local"]
    call(sql, "UPDATE settings SET software=false")
    assert c.get(href, headers=user, follow_redirects=False).status_code == 403
    assert c.get(root, headers=admin).status_code == 403
    assert upload(c, admin, "software").status_code == 403
    assert c.get("/api/sharing", headers=user).status_code == 200
    assert len(call(sql, "SELECT id FROM download_logs WHERE actor_id=-72")) == 2


def test_review_revision_and_visibility(lab):
    c, call, admin, author, peer = lab
    url = "/api/sharing"
    asset = upload(c, author).json()["id"]
    body = {"name": "示例", "description": MARK, "asset_id": asset}
    assert c.post(url, headers=peer, json=body).status_code == 409
    row = c.post(url, headers=author, json=body).json()
    assert c.post(url, headers=author, json=body).status_code == 409
    item = url + "/" + row["id"]

    def review(revision, decision="published", h=admin, reason=""):
        return c.post(
            item + "/review",
            headers=h,
            json={"revision": revision, "decision": decision, "reason": reason},
        )

    def private(row):
        assert not c.get(url, headers=peer).json()
        assert c.get(download("sharing", row), headers=peer).status_code == 404
        for who in (author, admin):
            res = c.get(download("sharing", row), headers=who)
            assert (
                res.content == PAYLOAD
                and "attachment" in res.headers["content-disposition"]
            )
            assert res.headers["content-type"] == "application/octet-stream"
            assert res.headers["x-content-type-options"] == "nosniff"

    private(row)
    assert review(1, h=author).status_code == 403
    assert review(1, "rejected").status_code == 422
    assert review(1, "rejected", reason=MARK).status_code == 200
    assert c.get(url, headers=author).json()[0]["reason"] == MARK
    assert c.get(item + "/download?revision=1", headers=admin).status_code == 404

    def replace(revision):
        return c.put(
            item,
            headers=author,
            json={
                **body,
                "revision": revision,
                "asset_id": upload(c, author).json()["id"],
            },
        ).json()

    row = replace(2)
    assert (
        row["revision"] == 3
        and c.get(url, headers=author).json()[0]["state"] == "pending"
    )
    assert review(1).status_code == 409
    with ThreadPoolExecutor(2) as pool:
        statuses = list(pool.map(lambda _: review(3).status_code, range(2)))
    assert sorted(statuses) == [200, 409]
    public = item + "/download?revision=4"
    assert c.get(public, headers=peer).content == PAYLOAD
    call(storage.collect)
    call(library.collect)
    assert c.get(public, headers=peer).content == PAYLOAD
    assert c.put(item, headers=peer, json={**body, "revision": 4}).status_code == 404
    row = replace(4)
    private(row)
    assert c.get(public, headers=peer).status_code == 404
    assert review(5).status_code == 200 and review(6, "removed").status_code == 200
    private({"id": row["id"], "revision": 7})
    assert not c.get(url, headers=peer).json()
    call(sql, "UPDATE settings SET sharing=false")
    assert c.get(url, headers=author).status_code == 403
    assert upload(c, author).status_code == 403 and review(7).status_code == 403
    assert c.get(item + "/download?revision=7", headers=admin).status_code == 403
    assert c.get("/api/software", headers=author).status_code == 200
    for kind in ("audit", "downloads"):
        report = c.get(f"/api/admin/records?day={DAY}&kind={kind}", headers=admin)
        assert (
            report.json()["items"]
            and MARK not in report.text
            and admin["X-CSRF-Token"] not in report.text
        )
        assert (
            c.get(f"/api/admin/records?day={DAY}&kind={kind}", headers=peer).status_code
            == 403
        )


def test_staging_and_quota(lab, monkeypatch):
    c, call, _, author, _ = lab
    assert upload(c, author, **{"x-file-ext": "../exe"}).status_code == 415
    assert upload(c, author, **{"X-CSRF-Token": "bad"}).status_code == 403
    assert upload(c, author, **{"x-content-sha256": "0" * 64}).status_code == 422
    call(library.collect)
    assert not list(library.ROOT.iterdir())
    monkeypatch.setattr(library, "QUOTA", len(PAYLOAD))
    asset = upload(c, author).json()["id"]
    assert upload(c, author).status_code == 507
    call(sql, "UPDATE library_assets SET expires_at=now() WHERE owner_id=-72")
    call(library.collect)
    assert not library.path(asset).exists()


def test_report_and_retention(lab):
    c, call, admin, _, peer = lab
    for state in ("queued", "running", "succeeded", "cancelled", "failed"):
        call(
            sql,
            f"""INSERT INTO jobs(id,owner_id,request_id,processor,version,state,finished_at)
    VALUES ('{uuid4()}',-72,'{uuid4()}','pdf-merge','1.0.0','{state}',{"now()" if state not in ("queued", "running") else "NULL"})""",
        )
    url = f"/api/admin/report?day={DAY}&tool=pdf-merge"
    assert c.get(url, headers=peer).status_code == 403
    row = c.get(url, headers=admin).json()[0]
    assert all(
        row[k] == 1 for k in ("queued", "running", "succeeded", "failed", "cancelled")
    )
    past = c.get(
        "/api/admin/report?day=2000-01-01&tool=pdf-merge", headers=admin
    ).json()[0]
    assert not past["succeeded"] and past["queued"] == 1
    for days in (89, 91):
        call(
            sql,
            f"INSERT INTO download_logs(actor_id,module,resource_id,revision,created_at) VALUES(-71,'software','{uuid4()}',1,now()-interval '{days} days')",
        )
        call(
            sql,
            f"INSERT INTO audit_logs(actor_id,action,created_at) VALUES(-71,'settings.software',now()-interval '{days} days')",
        )
    call(tick, "maintenance")
    for table in ("download_logs", "audit_logs"):
        assert len(call(sql, f"SELECT * FROM {table} WHERE actor_id=-71")) == 1
    call(sql, "UPDATE settings SET audit_days=30")
    call(tick, "maintenance")
    for table in ("download_logs", "audit_logs"):
        assert not call(sql, f"SELECT * FROM {table} WHERE actor_id=-71")
