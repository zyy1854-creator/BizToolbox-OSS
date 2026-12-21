"""Exercise storage failures only on an isolated W08 tmpfs overlay."""

import argparse
import base64
import json
import os
import re
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from acceptance import (
    MANIFEST,
    PREVIOUS,
    check_kit,
    docker,
    local_engine,
    postflight,
    require,
    sha,
)
from upgrade import Client

OVERLAY = Path(__file__).with_name("disk.compose.json")
VOLUMES = {"/files": "jobdata", "/library": "librarydata"}
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)
# No host paths. At most 9 MiB or 96 empty files on the checked mount.
INJECT = """
import errno, os, sys
from pathlib import Path
root, prefix, mode = sys.argv[1:]
assert root in ("/files", "/library") and len(prefix)==32
os.chdir(root)
status = os.statvfs(".")
assert status.f_files == 96
assert status.f_blocks*status.f_frsize == (392 if root=="/files" else 264)*2**20
assert any(line.split()[4]==root and " - tmpfs " in line for line in open("/proc/self/mountinfo"))
def marker(i): return Path(prefix + ".disk-" + str(i))
if mode=="release":
    for i in range(96):
        marker(i).unlink(missing_ok=True)
elif mode=="reserve":
    with marker(0).open("xb") as f:
        os.posix_fallocate(f.fileno(),0,9*2**20)
elif mode=="inodes":
    for i in range(96):
        try:
            marker(i).touch(exist_ok=False)
        except OSError as exc:
            if exc.errno!=errno.ENOSPC or i==0: raise
            break
    else: raise ValueError("Expected ENOSPC")
else: raise ValueError("Unknown operation")
"""


def guard(project, containers):
    require(
        re.fullmatch(r"[a-z0-9][a-z0-9_-]*-disk", project),
        "Use a disposable -disk project",
    )
    spec = json.loads(OVERLAY.read_bytes())["volumes"]
    for path, volume in VOLUMES.items():
        name = project + "_" + volume
        (info,) = json.loads(docker("volume", "inspect", name))
        require(
            info["Driver"] == "local"
            and info["Options"] == spec[volume]["driver_opts"]
            and info["Labels"]["com.docker.compose.project"] == project,
            "Wrong volume " + name,
        )
        mounts = {m["Destination"]: m for m in containers["api"]["Mounts"]}
        require(
            mounts[path].get("Name") == name and mounts[path]["Type"] == "volume",
            "Unexpected mount",
        )


@contextmanager
def pressure(api, path, mode):
    prefix = uuid4().hex

    def change(action):
        docker("exec", api, "python", "-I", "-B", "-c", INJECT, path, prefix, action)

    try:
        change(mode)
        yield
    finally:
        change("release")


def upload(client, library=False, expected=201):
    path, mime, ext, content = (
        ("/software/uploads", "application/octet-stream", "zip", b"synthetic")
        if library
        else ("/files", "image/png", "png", PNG)
    )
    answer = client.request(
        path, content, expected, **{"Content-Type": mime, "X-File-Ext": ext}
    )
    if expected == 507:
        require(answer["code"] == "storage_full", "Expected storage_full")
    else:
        return answer["id"]


def convert(client, key, expected):
    request = {"files": [key], "request_id": str(uuid4()), "processor": "image-to-pdf"}
    job = client.request("/jobs", request, 202)
    url = "/jobs/" + job["id"]
    for _ in range(100):
        row = client.request(url)
        if row["finished_at"]:
            break
        time.sleep(0.25)
    require(row["state"] == expected, "Unexpected job state")
    if expected == "failed":
        client.request(url + "/result", status=409)
    else:
        require(client.request(url + "/result").startswith(b"%PDF"), "Missing PDF")
    client.request(url + "/files", {}, method="DELETE")
    client.request(url + "/result", status=410)
    return {
        "generation": row["generation"],
        "state": row["state"],
        "code": row.get("error_code"),
    }


def exercise(admin, actor, api, wait_clean):
    report = {}
    for mode in ("reserve", "inodes"):
        # A maintenance unlink during inode exhaustion would release a slot.
        wait_clean()
        key = upload(actor)
        with pressure(api, "/files", mode):
            if mode == "inodes":
                upload(actor, False, 507)
            failed = convert(actor, key, "failed")
            require(
                failed["generation"] == 1 and failed["code"] == "STORAGE",
                "Wrong worker error or retry",
            )
            report["worker_" + mode] = failed
        with pressure(api, "/library", mode):
            upload(admin, True, 507)
    report["recovered"] = convert(actor, upload(actor), "succeeded")
    asset = upload(admin, True)
    category = admin.request(
        "/software/categories", {"name": "disk-" + uuid4().hex[:10]}, 201
    )
    item = admin.request(
        "/software",
        {
            "name": "disk-recovery-" + uuid4().hex[:10],
            "version": "1.0",
            "license_note": "test",
            "asset_id": asset,
            "category_id": category["id"],
            "enabled": True,
        },
        201,
    )
    link = f"/software/{item['id']}/download?revision={item['revision']}"
    require(actor.request(link) == b"synthetic", "Download mismatch")
    return report | {
        "temporary_write": 507,
        "library_space": 507,
        "library_write": 507,
        "library_recovered": True,
    }


def verify_worker(worker):
    require(
        not any(m["Type"] == "bind" for m in worker["Mounts"]),
        "Unexpected bind on sealed Worker",
    )
    files = ["worker.py", "core/storage.py"]
    result = {}
    for name in files:
        actual = docker("exec", worker["Id"], "sha256sum", "/srv/app/" + name).split()[
            0
        ]
        expected = sha(Path(__file__).resolve().parents[2] / "backend/app" / name)
        require(actual == expected, "Worker file mismatch: " + name)
        result[name] = actual
    return result


def run(args):
    require(
        __debug__ and os.getenv("BIZ_E2E_TEST") == "disposable",
        "Dedicated lab required",
    )
    local_engine()
    ids = docker(
        "ps",
        "-aq",
        "--no-trunc",
        "--filter",
        "label=com.docker.compose.project=" + args.project,
    ).splitlines()
    images = check_kit(args.kit)
    postflight(args.project, args.kit, ids, images, {})
    containers = {
        c["Config"]["Labels"]["com.docker.compose.service"]: c
        for c in json.loads(docker("inspect", *ids))
    }
    guard(args.project, containers)
    worker = containers["worker"]
    if not args.previous_overlay:
        require(
            sha(args.kit / "checksums.json") == MANIFEST, "Use the current sealed kit"
        )
        hashes = verify_worker(worker)
        source = {"worker_image_sha256": hashes, "worker_bind_mounts": 0}
    else:
        require(sha(args.kit / "checksums.json") == PREVIOUS, "Expected previous kit")
        patch = {}
        mounts = {m["Destination"]: m for m in containers["worker"]["Mounts"]}
        for name in ("worker.py", "core/storage.py"):
            target = "/srv/app/" + name
            host = Path(__file__).resolve().parents[2] / "backend/app" / name
            mount = mounts[target]
            require(
                mount["Type"] == "bind"
                and not mount["RW"]
                and Path(mount["Source"]).resolve() == host.resolve(),
                "Wrong Worker patch",
            )
            patch[name] = sha(host)
        source = {"worker_overlay_sha256": patch}

    port = containers["web"]["HostConfig"]["PortBindings"]["8080/tcp"][0]["HostPort"]
    origin = "http://127.0.0.1:" + port
    pwd = os.environ["LAB_PASSWORD"]
    admin = Client(origin).login("w04_0", pwd)
    actor = Client(origin).login("w04_1", pwd)
    settings = admin.request("/settings")
    require(
        settings["name"] == "W04"
        and {r["username"] for r in admin.request("/admin/users")}
        == {f"w04_{i}" for i in range(5)},
        "Unexpected lab",
    )
    api = containers["api"]["Id"]
    pg = containers["postgres"]["Id"]

    def pending():
        return docker(
            "exec",
            pg,
            "psql",
            "-XAtq",
            "-U",
            "biz_oss",
            "-d",
            "biz_oss",
            "-c",
            "SELECT (SELECT count(*) FROM files WHERE purged_at IS NULL)+(SELECT count(*) FROM library_assets WHERE expires_at IS NOT NULL)",
        )

    def wait_clean():
        for _ in range(25):
            if pending() == "0":
                break
            time.sleep(1)
        require(pending() == "0", "Uncollected reservations")

    wait_clean()

    def count_library():
        return int(
            docker(
                "exec",
                api,
                "python",
                "-c",
                "import os;print(len(os.listdir('/library')))",
            )
        )

    before = count_library()
    try:
        admin.request("/admin/settings", settings | {"software": True}, method="PUT")
        result = exercise(admin, actor, api, wait_clean)
    finally:
        admin.request("/admin/settings", settings, method="PUT")
    wait_clean()
    require(
        docker(
            "exec", api, "python", "-c", "import os;print(len(os.listdir('/files')))"
        )
        == "0",
        "Leaked job files",
    )
    require(count_library() == before + 1, "Orphaned attachment")
    postflight(args.project, args.kit, ids, images, {})
    print(
        json.dumps(
            result | {"pending": 0, "restarts": 0, **source},
            indent=2,
        )
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("kit", type=Path)
    cli.add_argument("project")
    cli.add_argument(
        "--previous-overlay",
        action="store_true",
        help="Reproduce the archived W08 round 6 overlay",
    )
    run(cli.parse_args())
