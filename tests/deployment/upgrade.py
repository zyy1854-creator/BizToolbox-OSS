"""Disposable 005_links -> 006_library and switchback exercise with prebuilt images."""

import argparse
import hashlib
import json
import os
import secrets
import shutil
import subprocess
import tempfile
import time
from http.client import HTTPConnection
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
WRITERS = ("web", "api", "maintenance", "worker")
FINGERPRINT = """SELECT sha256(convert_to(jsonb_build_array(
(SELECT jsonb_agg(u ORDER BY id) FROM users u),
(SELECT jsonb_agg(s ORDER BY id) FROM settings s),
(SELECT jsonb_agg(l ORDER BY id) FROM external_links l),
(SELECT jsonb_agg(t ORDER BY tool_id) FROM tool_settings t))::text,'UTF8'))"""


def run(*cmd):
    result = subprocess.run(
        cmd,
        check=False,
        cwd=ROOT,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
    )
    if result.returncode:
        raise RuntimeError(result.stderr[-1500:] or "Unexpected command result")
    return result.stdout.strip()


class Client:
    def __init__(self, origin):
        self.origin = origin
        self.headers = {"Origin": origin}

    def request(self, path, body=None, status=200, method=None, **headers):
        conn = HTTPConnection(
            "127.0.0.1", int(self.origin.rsplit(":", 1)[1]), timeout=12
        )
        try:
            if body is not None and not isinstance(body, bytes):
                headers["Content-Type"] = "application/json"
                body = json.dumps(body).encode()
            conn.request(
                method or ("GET" if body is None else "POST"),
                "/api" + path,
                body,
                self.headers | headers,
            )
            response = conn.getresponse()
            data = response.read()
            assert response.status == status, (path, response.status, status)
            if response.getheader("Set-Cookie"):
                self.headers["Cookie"] = response.getheader("Set-Cookie").split(";")[0]
            if "application/json" in response.getheader("Content-Type", ""):
                data = json.loads(data)
                if isinstance(data, dict) and data.get("csrf"):
                    self.headers["X-CSRF-Token"] = data["csrf"]
            return data
        finally:
            conn.close()

    def login(self, user, password, status=200):
        self.request("/auth/login", {"username": user, "password": password}, status)
        return self


def seed(env, password):
    client = Client(env["BIZ_ORIGIN"])
    client.request(
        "/setup",
        {
            "name": "Upgrade",
            "username": "owner",
            "password": password,
            "key": env["BIZ_SETUP_KEY"],
        },
        201,
    )
    client.login("owner", password)
    settings = client.request("/settings")
    client.request(
        "/admin/settings",
        settings | {"retention_minutes": 42, "software": True, "sharing": True},
        method="PUT",
    )
    for name in ("member", "disabled"):
        client.request(
            "/admin/users",
            {
                "username": name,
                "display_name": name,
                "password": password,
                "admin": False,
            },
            201,
        )
    users = client.request("/admin/users")
    uid = next(u["id"] for u in users if u["username"] == "disabled")
    client.request(f"/admin/users/{uid}", {"active": False}, method="PATCH")
    member = Client(client.origin).login("member", password)
    member.request(
        "/auth/password", {"current": password, "password": password + "-new"}
    )
    return client


def verify(stale, password, upgraded):
    previous = Client(stale.origin)
    previous.headers.update(stale.headers)
    previous.request("/auth/me", status=401)
    owner = Client(stale.origin).login("owner", password)
    assert len(owner.request("/admin/users")) == 3
    member = Client(stale.origin).login("member", password + "-new")
    member.request("/admin/users", status=403)
    assert member.request("/settings")["retention_minutes"] == 42
    Client(stale.origin).login("disabled", password, 401)
    if upgraded:
        assert not member.request("/software")["items"]
        assert not member.request("/sharing")


def exercise(tmp, previous, current):
    (tmp / "scripts").mkdir()
    shutil.copy(ROOT / "scripts/configure.py", tmp / "scripts")
    run("python3", tmp / "scripts/configure.py")
    os.environ["COMPOSE_ENV_FILES"] = str(tmp / ".env")
    os.environ["BIZ_OFFLINE"] = "1"
    env = dict(line.split("=", 1) for line in (tmp / ".env").read_text().splitlines())
    base = "biz-oss-check-" + uuid4().hex[:12]
    old, new, back = (base + "-" + s for s in ("old", "new", "back"))
    password = secrets.token_hex(20)
    ops = ["python3", "scripts/ops.py"]
    projects = []
    for project in (old, new, back):
        prefix = current if project == new else previous
        services = {
            s: {
                "image": run(
                    "docker", "image", "inspect", "-f", "{{.Id}}", prefix + "-" + s
                )
            }
            for s in (*WRITERS, "migrate")
        }
        (tmp / project).write_text(json.dumps({"services": services}))

    def compose(project, *args):
        return run(
            "docker",
            "compose",
            "-p",
            project,
            "-f",
            "compose.yaml",
            "-f",
            tmp / project,
            *args,
        )

    def sql(project, stmt):
        return compose(
            project,
            "exec",
            "-T",
            "postgres",
            "psql",
            "-XAtq",
            "-U",
            "biz_oss",
            "-d",
            "biz_oss",
            "-v",
            "ON_ERROR_STOP=1",
            "-c",
            stmt,
        )

    def up(project, revision):
        compose(
            project,
            "up",
            "-d",
            "--wait",
            "--wait-timeout",
            "90",
            "--pull",
            "never",
            "--no-build",
        )
        assert sql(project, "SELECT version_num FROM alembic_version") == revision

    try:
        projects.append(old)
        up(old, "005_links")
        stale = seed(env, password)
        compose(old, "stop", *WRITERS)
        sql(
            old,
            """INSERT INTO external_links VALUES(gen_random_uuid(),'sample','https://example.org/',false,2);
        INSERT INTO tool_settings VALUES('pdf-merge',false,12);
        INSERT INTO jobs(id,owner_id,request_id,processor,version)
        SELECT gen_random_uuid(),id,gen_random_uuid(),'image-to-pdf','1' FROM users WHERE username='owner'""",
        )
        original = sql(old, FINGERPRINT)
        assert int(sql(old, "SELECT count(*) FROM sessions")) > 0
        snapshot = tmp / "snapshot"
        start = time.monotonic()
        run(*ops, "backup", "-p", old, snapshot)
        assert (snapshot / "library.bin").stat().st_size == 0
        checksum = hashlib.sha256(
            (snapshot / "checksums.json").read_bytes()
        ).hexdigest()
        restore = [*ops, "restore", snapshot, "--sha256", checksum, "-p"]
        for project in (new, back):
            projects.append(project)
            run(*restore, project)
            assert sql(project, FINGERPRINT) == original
            assert sql(project, "SELECT count(*) FROM sessions") == "0"
            assert (
                sql(project, "SELECT state,expires_at<=now() FROM jobs")
                == "cancelled|t"
            )
            up(project, "006_library" if project == new else "005_links")
            assert sql(project, FINGERPRINT) == original
            verify(stale, password, project == new)
            print(
                project, "passed", round(time.monotonic() - start, 1), "s", flush=True
            )
            compose(project, "stop", *WRITERS)
            start = time.monotonic()
        assert sql(old, FINGERPRINT) == original
        sql(
            old,
            "TRUNCATE sessions,auth_flows; UPDATE jobs SET state='cancelled' WHERE state='queued'",
        )
        up(old, "005_links")
        verify(stale, password, False)
        print(
            "Original volume switchback passed", round(time.monotonic() - start, 1), "s"
        )
        sql(new, "UPDATE alembic_version SET version_num='005_links'")
        for revision, message in (
            ("005_links", "Library schema mismatch"),
            ("unknown", "Schema mismatch"),
        ):
            if revision == "unknown":
                sql(new, "UPDATE alembic_version SET version_num='unknown'")
            try:
                run(*ops, "backup", "-p", new, tmp / revision)
            except RuntimeError as error:
                assert message in str(error)
            else:
                raise AssertionError("Incorrect schema accepted")
        print("Rejected inconsistent and unknown revisions")
    finally:
        for project in reversed(projects):
            compose(project, "down", "--volumes", "-t", "6")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "previous", help="Previous local image prefix, without -api etc."
    )
    parser.add_argument("current", help="Current local image prefix")
    args = parser.parse_args()
    if not __debug__ or os.getenv("BIZ_E2E_TEST") != "disposable":
        raise SystemExit("Requires disposable test environment and assertions")
    for key in list(os.environ):
        if key.startswith(("BIZ_", "COMPOSE_")):
            del os.environ[key]
    with tempfile.TemporaryDirectory() as work:
        exercise(Path(work), args.previous, args.current)
