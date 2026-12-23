"""Real PostgreSQL plus an isolated filesystem. No real accounts or file names."""

import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from io import BytesIO
from uuid import uuid4
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pypdf import PdfReader, PdfWriter
from sqlalchemy import text
from sqlalchemy.engine import make_url
from starlette.requests import ClientDisconnect, Request

from app import worker
from app.core import storage
from app.core.database import engine
from app.core.security import COOKIE, ORIGIN, csrf, digest
from app.main import app

if (
    make_url(os.environ["BIZ_DATABASE_URL"]).database != "biz_w01_test"
    or os.getenv("BIZ_TEST_DATABASE") != "biz_w01_test"
):
    raise RuntimeError("disposable test DB required")


def image(color, rotated=False):
    buf = BytesIO()
    pic = Image.new("RGB", (80, 40), color)
    if rotated:
        exif = Image.Exif()
        exif[274] = 6
        pic.save(buf, "JPEG", exif=exif)
    else:
        pic.save(buf, "PNG")
    return buf.getvalue()


async def sql(stmt, **values):
    async with engine.begin() as db:
        result = await db.execute(text(stmt), values)
        if result.returns_rows:
            return result.mappings().all()


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "ROOT", tmp_path)
    monkeypatch.delenv("BIZ_ACCEL", raising=False)
    with TestClient(app) as client:
        call = client.portal.call
        headers = []
        for uid in (-31, -32):
            token = uuid4().hex
            call(
                sql,
                f"""INSERT INTO users(id,username,display_name,password_hash,admin,must_change) OVERRIDING SYSTEM VALUE
     VALUES({uid},'tester{uid}','test','unused',{uid == -32},false)""",
            )
            call(
                sql,
                f"INSERT INTO sessions(digest,user_id,expires_at) VALUES ('{digest(token)}',{uid},now()+interval '1 hour')",
            )
            headers.append(
                {
                    "cookie": COOKIE + "=" + token,
                    "origin": ORIGIN,
                    "X-CSRF-Token": csrf(token),
                }
            )
        try:
            yield client, call, *headers
        finally:
            for statement in (
                "DELETE FROM job_events WHERE job_id IN (SELECT id FROM jobs WHERE owner_id IN (-31,-32))",
                "DELETE FROM job_files WHERE job_id IN (SELECT id FROM jobs WHERE owner_id IN (-31,-32))",
                "DELETE FROM jobs WHERE owner_id IN (-31,-32)",
                "DELETE FROM files WHERE owner_id IN (-31,-32)",
                "DELETE FROM audit_logs WHERE actor_id IN (-31,-32)",
                "DELETE FROM users WHERE id IN (-31,-32)",
                "DELETE FROM usage_daily WHERE tool_id IN ('image-to-pdf','pdf-split')",
            ):
                call(sql, statement)


def upload(c, h, data, mime="image/png"):
    return c.post(
        "/api/files",
        headers={
            **h,
            "content-type": mime,
            "x-file-ext": "png" if mime == "image/png" else "jpeg",
        },
        content=data,
    )


def post(c, h, files, rid=None):
    return c.post(
        "/api/jobs",
        headers=h,
        json={
            "processor": "image-to-pdf",
            "files": files,
            "request_id": rid or str(uuid4()),
        },
    )


def delete(c, h, url):
    return c.request("DELETE", url, headers=h, json={})


def test_limits_and_interruption(site, monkeypatch):
    c, call, user, _ = site
    assert upload(c, user, b"wrong").status_code == 415
    assert upload(c, user, b"").status_code == 413
    assert (
        upload(c, {**user, "X-CSRF-Token": "invalid"}, image("red")).status_code == 403
    )

    async def interrupted(self):
        yield image("red")[:10]
        raise ClientDisconnect()

    with monkeypatch.context() as patch:
        patch.setattr(Request, "stream", interrupted)
        assert upload(c, user, image("red")).status_code == 408
    assert not list(storage.ROOT.iterdir())
    with monkeypatch.context() as patch:
        patch.setattr(
            storage.shutil, "disk_usage", lambda _: type("Space", (), {"free": 0})
        )
        assert upload(c, user, image("blue")).status_code == 507
    with monkeypatch.context() as patch:
        patch.setattr(storage, "USER_QUOTA", 32)
        assert upload(c, user, image("blue")).status_code == 429
    assert not list(storage.ROOT.iterdir())
    for n in range(4):
        fid = upload(c, user, image("red")).json()["id"]
        assert post(c, user, [fid]).status_code == (202 if n < 3 else 429)
    assert delete(c, user, "/api/files/" + fid).status_code == 200
    call(storage.collect)
    assert not storage.path(fid).exists()


def test_order_access_and_recovery(site, monkeypatch):
    c, call, user, admin = site
    ids = [upload(c, user, image(color)).json()["id"] for color in ("red", "blue")]
    ids.reverse()
    ids.append(upload(c, user, image("green", True), "image/jpeg").json()["id"])
    assert post(c, admin, ids).status_code == 404
    rid = str(uuid4())
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda _: post(c, user, ids, rid), range(4)))
    assert all(r.status_code == 202 for r in results), results[0].text
    assert len({r.json()["id"] for r in results}) == 1
    assert post(c, user, ids[::-1], rid).status_code == 409
    jid = results[0].json()["id"]
    url = "/api/jobs/" + jid
    for suffix in ("", "/result", "/events"):
        assert c.get(url + suffix, headers=admin).status_code == 404
    assert not c.get("/api/jobs", headers=admin).json()
    assert delete(c, admin, url + "/files").status_code == 404
    assert c.post(url + "/cancel", headers=admin, json={}).status_code == 404
    assert delete(c, user, url + "/files").status_code == 409
    first = call(worker.claim)
    assert call(worker.claim) is None
    call(
        sql, "UPDATE jobs SET lease_until=now()-interval '1 second' WHERE owner_id=-31"
    )
    call(worker.recover)
    next_attempt = call(worker.claim)
    assert next_attempt["generation"] == 2 and first["output"] != next_attempt["output"]
    assert not call(worker.finish, first, "IO")
    call(worker.execute, next_attempt, asyncio.Event())
    job = c.get(url, headers=user).json()
    assert job["state"] == "succeeded", job
    assert job["progress"] == 100
    assert "data: " in c.get(url + "/events", headers=user).text
    assert c.get(url + "/result", headers=admin).status_code == 404
    result = c.get(url + "/result", headers=user)
    assert result.status_code == 200
    part = c.get(url + "/result", headers={**user, "Range": "bytes=0-4"})
    assert part.status_code == 206 and part.content == b"%PDF-"
    from app.modules.jobs import OpenResult

    original = OpenResult.__call__

    async def raced(self, scope, receive, send):
        self.path = tmp_missing
        await original(self, scope, receive, send)

    tmp_missing = storage.ROOT / "missing"
    with monkeypatch.context() as patch:
        patch.setattr(OpenResult, "__call__", raced)
        assert c.get(url + "/result", headers=user).status_code == 410
    pdf = PdfReader(BytesIO(result.content))
    assert len(pdf.pages) == 3
    for page, channel in zip(pdf.pages, [2, 0]):
        assert page.images[0].image.getpixel((1, 1))[channel] > 230
    assert pdf.pages[2].mediabox.height > pdf.pages[2].mediabox.width
    assert len(call(sql, "SELECT * FROM job_files WHERE position=0")) == 1
    assert delete(c, user, url + "/files").status_code == 200
    assert c.get(url + "/result", headers=user).status_code == 410
    call(storage.collect)
    assert not storage.path(next_attempt["output"]).exists()


def test_cancel_retry_and_expiry(site):
    c, call, user, _ = site
    fid = upload(c, user, image("red")).json()["id"]
    url = "/api/jobs/" + post(c, user, [fid]).json()["id"]
    first = call(worker.claim)
    assert (
        c.post(url + "/cancel", headers=user, json={}).json()["state"] == "cancelling"
    )
    call(worker.finish, first, "IO")
    assert c.post(url + "/cancel", headers=user, json={}).json()["state"] == "cancelled"
    retry = {"request_id": str(uuid4())}
    nxt = c.post(url + "/retry", headers=user, json=retry)
    assert nxt.status_code == 202, nxt.text
    assert c.post(url + "/retry", headers=user, json=retry).json() == nxt.json()
    delete(c, user, url + "/files")
    call(storage.collect)
    assert storage.path(fid).exists()
    call(worker.execute, call(worker.claim), asyncio.Event())
    url = "/api/jobs/" + nxt.json()["id"]
    assert c.get(url + "/result", headers=user).status_code == 200
    call(sql, "UPDATE jobs SET expires_at=now() WHERE owner_id=-31")
    assert c.get(url + "/result", headers=user).status_code == 410
    assert storage.path(fid).exists()
    call(storage.collect)
    call(storage.collect)
    assert not list(storage.ROOT.iterdir())


def test_bad_image_does_not_publish(site):
    c, call, user, _ = site
    ids = [upload(c, user, b).json()["id"] for b in (image("red"), image("blue")[:15])]
    url = "/api/jobs/" + post(c, user, ids).json()["id"]
    call(worker.execute, call(worker.claim), asyncio.Event())
    job = c.get(url, headers=user).json()
    assert job["state"] == "failed" and job["error_code"] == "INVALID_IMAGE"
    assert job["generation"] == 1
    assert datetime.fromisoformat(job["expires_at"]) > datetime.fromisoformat(
        job["finished_at"]
    )
    assert c.get(url + "/result", headers=user).status_code == 409
    call(sql, "UPDATE jobs SET expires_at=now() WHERE owner_id=-31")
    assert (
        c.post(
            url + "/retry", headers=user, json={"request_id": str(uuid4())}
        ).status_code
        == 410
    )
    call(storage.collect)
    assert not list(storage.ROOT.iterdir())


def test_second_lease_loss_and_abandoned_reservations(site):
    c, call, user, _ = site
    fid = upload(c, user, image("red")).json()["id"]
    url = "/api/jobs/" + post(c, user, [fid]).json()["id"]
    for generation in (1, 2):
        attempt = call(worker.claim)
        assert attempt["generation"] == generation
        storage.path(attempt["output"]).write_bytes(b"incomplete")
        call(
            sql,
            "UPDATE jobs SET lease_until=now()-interval '1 second' WHERE owner_id=-31",
        )
        call(worker.recover)
        assert not call(worker.pulse, attempt, 80)
        assert not call(worker.finish, attempt)
    row = c.get(url, headers=user).json()
    assert row["state"] == "failed"
    assert row["error_code"] == "LEASE_LOST"
    assert not call(sql, "SELECT * FROM job_files WHERE position=0")
    call(sql, "UPDATE files SET expires_at=now() WHERE kind='output' AND owner_id=-31")
    call(storage.collect)
    assert list(storage.ROOT.iterdir()) == [storage.path(fid)]


def test_submission_reserves_output_and_enforces_policy(site, monkeypatch):
    c, call, user, _ = site
    fid = upload(c, user, image("blue")).json()["id"]
    with monkeypatch.context() as patch:
        patch.setattr(storage, "USER_QUOTA", storage.MAX_OUTPUT)
        assert post(c, user, [fid]).status_code == 429
    call(sql, "UPDATE files SET expires_at=now() WHERE owner_id=-31")
    assert post(c, user, [fid]).status_code == 410
    call(storage.collect)
    assert not storage.path(fid).exists()


def test_document_queue_and_retry(site):
    c, call, user, admin = site
    buf = BytesIO()
    writer = PdfWriter()
    for width in (50, 60, 70):
        writer.add_blank_page(width, 100)
    writer.write(buf)

    def send():
        res = c.post(
            "/api/files",
            headers={
                **user,
                "Content-Type": "application/pdf",
                "X-File-Ext": "pdf",
                "X-Processor": "pdf-split",
            },
            content=buf.getvalue(),
        )
        assert res.status_code == 201, res.text
        return res.json()["id"]

    fid = send()
    assert post(c, user, [fid]).status_code == 415

    def submit(name, params, request_id):
        return c.post(
            "/api/jobs",
            headers=user,
            json={
                "processor": name,
                "params": params,
                "files": [fid],
                "request_id": request_id,
            },
        )

    rid = str(uuid4())
    assert submit("pdf-rotate", {"angle": 45}, rid).status_code == 422
    assert submit("pdf-split", {"pages": "-1"}, rid).status_code == 422
    assert submit("pdf-merge", {}, rid).status_code == 422
    request = submit("pdf-split", {"pages": "3,1-2"}, rid)
    assert request.status_code == 202, request.text
    assert submit("pdf-split", {"pages": "2"}, rid).status_code == 409
    path = "/api/jobs/" + request.json()["id"]
    c.post(path + "/cancel", headers=user, json={})
    retry = c.post(path + "/retry", headers=user, json={"request_id": str(uuid4())})
    path = "/api/jobs/" + retry.json()["id"]
    call(worker.execute, call(worker.claim), asyncio.Event())
    job = c.get(path, headers=user).json()
    assert job["params"] == {"pages": "3,1-2"} and job["state"] == "succeeded", job
    assert c.get(path + "/result", headers=admin).status_code == 404
    data = c.get(path + "/result", headers=user)
    assert data.headers["content-type"] == "application/zip"
    with ZipFile(BytesIO(data.content)) as archive:
        assert [
            [p.mediabox.width for p in PdfReader(BytesIO(archive.read(name))).pages]
            for name in archive.namelist()
        ] == [[70], [50, 60]]
    call(
        sql,
        f"UPDATE jobs SET expires_at=now()-interval '1 minute' WHERE id='{job['id']}'",
    )
    assert c.get(path + "/result", headers=user).status_code == 410


def test_link_roles(site):
    c, _, user, admin = site
    url = "/api/admin/links"
    body = {
        "name": "Docs",
        "url": "https://docs.example.org/help",
        "enabled": True,
        "position": 2,
    }
    assert c.post(url, headers=user, json=body).status_code == 403
    for dest in [
        "javascript:alert(0)",
        "http://example.org",
        "https://admin:password@example.org",
        "https://127.0.0.1:7777",
    ]:
        assert c.post(url, headers=admin, json={**body, "url": dest}).status_code == 422
    created = c.post(url, headers=admin, json=body)
    assert created.status_code == 201, created.text
    key = created.json()["id"]
    assert c.get("/api/links", headers=user).json() == [{"id": key, **body}]
    assert len(c.get("/api/tools", headers=user).json()) == 30
    assert (
        c.put(
            url + "/" + key, headers=admin, json={**body, "enabled": False}
        ).status_code
        == 200
    )
    assert c.get("/api/links", headers=user).json() == []
    assert delete(c, admin, url + "/" + key).status_code == 200


def test_engine_admission_and_replay(site):
    from app.service import tick

    c, call, user, _ = site
    try:
        call(tick, "worker")
        requests = []
        for processor, ext, mime, content, opts in [
            (
                "word-to-pdf",
                "docx",
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                b"PK\x03\x04sample",
                {},
            ),
            ("pdf-to-word", "pdf", "application/pdf", b"%PDF-sample", {"ocr": True}),
        ]:
            fid = c.post(
                "/api/files",
                headers={
                    **user,
                    "Content-Type": mime,
                    "X-File-Ext": ext,
                    "X-Processor": processor,
                },
                content=content,
            ).json()["id"]
            body = {
                "files": [fid],
                "processor": processor,
                "request_id": str(uuid4()),
                "params": opts,
            }
            assert c.post("/api/jobs", headers=user, json=body).status_code == 409
            requests.append(body)
        call(tick, "worker", ["worker-office", "worker-ocr"])
        for body in requests:
            assert c.post("/api/jobs", headers=user, json=body).status_code == 202
        call(tick, "worker")
        assert c.post("/api/jobs", headers=user, json=requests[0]).status_code == 202
        assert call(worker.claim) is None
        attempt = call(worker.claim, ["worker-office"])
        assert attempt["processor"] == "word-to-pdf"
        call(
            sql,
            "UPDATE jobs SET heartbeat_at=now()-interval '15 seconds' WHERE owner_id=-31 AND state='running'",
        )
        assert call(worker.pulse, attempt, 42)
        row = call(
            sql,
            "SELECT progress,lease_until>now()+interval '55 seconds' AS renewed FROM jobs WHERE owner_id=-31 AND state='running'",
        )[0]
        assert row["renewed"] and row["progress"] == 42
        call(worker.finish, attempt, "INTERRUPTED")
        again = call(worker.claim, ["worker-office"])
        assert again["generation"] == 2
        call(worker.finish, again, "INTERRUPTED")
        assert (
            call(
                sql, "SELECT error_code FROM jobs WHERE owner_id=-31 AND state='failed'"
            )[0]["error_code"]
            == "INTERRUPTED"
        )
    finally:
        call(sql, "DELETE FROM heartbeats WHERE service LIKE 'worker%'")
