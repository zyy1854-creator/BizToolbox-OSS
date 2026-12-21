"""Destructive only to a disposable W08 lab. Stop/start exact verified container IDs."""

import argparse
import base64
import json
import os
import re
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from acceptance import check_kit, docker, local_engine, postflight, require
from upgrade import Client


@contextmanager
def paused(key):
    try:
        docker("stop", "-t", "8", key)
        yield
    finally:
        docker("start", key)


def healthy(client):
    for _ in range(45):
        try:
            state = client.request("/health")
            if all(
                state[k] == "ok" for k in ("api", "worker", "database", "maintenance")
            ):
                return
        except (AssertionError, OSError):
            pass
        time.sleep(1)
    raise RuntimeError("Service recovery timeout")


def run(args):
    require(
        __debug__ and os.environ.get("BIZ_E2E_TEST") == "disposable",
        "Dedicated test environment required",
    )
    require(re.fullmatch("[a-z0-9][a-z0-9_-]*", args.project), "Invalid project")
    local_engine()
    ids = docker(
        "ps",
        "-aq",
        "--no-trunc",
        "--filter",
        "label=com.docker.compose.project=" + args.project,
    ).splitlines()
    postflight(args.project, args.kit, ids, check_kit(args.kit), {})
    containers = {
        c["Config"]["Labels"]["com.docker.compose.service"]: c
        for c in json.loads(docker("inspect", *ids))
    }
    port = containers["web"]["HostConfig"]["PortBindings"]["8080/tcp"][0]["HostPort"]
    origin = "http://127.0.0.1:" + port
    pwd = os.environ["LAB_PASSWORD"]
    admin = Client(origin).login("w04_0", pwd)
    require(admin.request("/settings")["name"] == "W04", "Expected performance fixture")
    require(
        {r["username"] for r in admin.request("/admin/users")}
        == {f"w04_{i}" for i in range(5)},
        "Unexpected accounts",
    )
    actor = Client(origin).login("w04_1", pwd)
    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    )
    with paused(containers["worker"]["Id"]):
        fid = actor.request(
            "/files", png, 201, **{"Content-Type": "image/png", "X-File-Ext": "png"}
        )["id"]
        task = {"processor": "image-to-pdf", "request_id": str(uuid4()), "files": [fid]}
        jid = actor.request("/jobs", task, 202)["id"]
        path = "/jobs/" + jid
        require(actor.request(path)["state"] == "queued", "Queue not preserved")
        with paused(containers["api"]["Id"]):
            pass
        for _ in range(30):
            try:
                if actor.request(path)["state"] == "queued":
                    break
            except (AssertionError, OSError):
                pass
            time.sleep(1)
        else:
            raise RuntimeError("API session did not recover")
        require(
            actor.request("/jobs", task, 202)["id"] == jid, "Duplicate after restart"
        )
    healthy(actor)
    for _ in range(30):
        job = actor.request(path)
        if job["finished_at"]:
            break
        time.sleep(1)
    require(
        job["state"] == "succeeded" and job["generation"] == 1,
        "Expected one successful execution",
    )
    before = actor.request(path + "/result")
    require(before.startswith(b"%PDF"), "Result mismatch")
    with paused(containers["postgres"]["Id"]):
        require(actor.request("/health/live")["api"] == "ok", "Liveness failed")
        require(
            actor.request("/health", status=503)["database"] == "unavailable",
            "Readiness failed",
        )
    healthy(actor)
    # Require a new successful execution after reconnection even if the
    # readiness endpoint still has a recent pre-outage heartbeat.
    fresh = actor.request(
        "/files", png, 201, **{"Content-Type": "image/png", "X-File-Ext": "png"}
    )["id"]
    retry = actor.request(
        "/jobs", task | {"request_id": str(uuid4()), "files": [fresh]}, 202
    )
    other = "/jobs/" + retry["id"]
    for _ in range(45):
        recovered = actor.request(other)
        if recovered["finished_at"]:
            break
        time.sleep(1)
    require(
        recovered["state"] == "succeeded" and recovered["generation"] == 1,
        "Worker did not recover",
    )
    actor.request(other + "/files", {}, method="DELETE")
    postflight(args.project, args.kit, ids, check_kit(args.kit), {})
    require(
        actor.request(path + "/result") == before,
        "Changed output after database reconnect",
    )
    admin.request(path + "/result", status=404)
    actor.request(path + "/files", {}, method="DELETE")
    actor.request(path + "/result", status=410)
    print(
        json.dumps(
            {
                "queued_while_stopped": True,
                "api_session_recovered": True,
                "original_executions": 1,
                "worker_restarts": 0,
                "post_reconnect_jobs": 1,
                "db_readiness_status": 503,
                "result_verified": True,
                "cross_account_status": 404,
                "deleted_status": 410,
            }
        )
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("kit", type=Path)
    cli.add_argument("project")
    run(cli.parse_args())
