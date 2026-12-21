"""Read-only preflight and acceptance checks for the sealed W08 offline kit."""

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import time
from http.client import HTTPConnection
from pathlib import Path

MANIFEST = "c94bf2c321732be3991e008e1a65c73c7f989bf4d34fd7e14f42fdf6cf44023d"
PREVIOUS = "7eba966ac1cae11a2ce0271eb7a6e70d14afa8349bf8d48288591a37f8304581"
NOTICES = "7bea89e2f694d3673fc5d1bae258cd6aa79f39d89191a0a8e7613f2cb4ebd917"
FILES = {
    "compose.yaml",
    "images.json",
    "images.tar",
    "scripts/ops.py",
    "scripts/assets.py",
    "scripts/configure.py",
    "scripts/init-role.sql",
}
SERVICES = {"web", "postgres", "api", "worker", "maintenance", "migrate"}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def docker(*args):
    return subprocess.check_output(
        ["docker", *args],
        text=True,
        timeout=20,
        stdin=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ).strip()


def sha(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check_kit(kit):
    manifest = kit / "checksums.json"
    require(
        not manifest.is_symlink() and sha(manifest) in (MANIFEST, PREVIOUS),
        "Unrecognized W08 manifest",
    )
    entries = json.loads(manifest.read_bytes())
    require(
        set(entries) == FILES and not (kit / "scripts").is_symlink(),
        "Unexpected bundle structure",
    )
    for name, expected in entries.items():
        file = kit / name
        require(
            not file.is_symlink() and file.is_file() and sha(file) == expected,
            "Invalid kit file " + name,
        )
    return json.loads((kit / "images.json").read_bytes())


def preflight(project, kit, report):
    require(
        not (kit / ".env").exists() and not (kit / ".env").is_symlink(),
        "Existing environment",
    )
    require(os.access(kit, os.W_OK), "Use a writable copy of the kit")
    for kind, names in (
        ("network", ["default", "private", "frontend"]),
        ("volume", ["pgdata", "jobdata", "librarydata"]),
    ):
        used = set(docker(kind, "ls", "--format", "{{.Name}}").splitlines())
        require(
            not used.intersection(project + "_" + n for n in names),
            "Name conflict: " + kind,
        )
        require(
            not docker(
                kind,
                "ls",
                "-q",
                "--filter",
                "label=com.docker.compose.project=" + project,
            ),
            "Existing project " + kind,
        )
    report["empty_engine"] = not any(
        docker(*cmd)
        for cmd in (["ps", "-aq"], ["image", "ls", "-q"], ["volume", "ls", "-q"])
    )
    require(report["empty_engine"], "Use an empty, dedicated Docker engine")
    require(
        report["disk_available"] >= (kit / "images.tar").stat().st_size * 3,
        "Insufficient Docker scratch space",
    )


def request(port, path, status=200):
    c = HTTPConnection("127.0.0.1", port, timeout=8)
    try:
        c.request("GET", path)
        r = c.getresponse()
        require(r.status == status, "Unexpected response " + path)
        return r.read()
    finally:
        c.close()


def verify_service(name, meta, images, project):
    require(
        name in SERVICES and meta["Image"] == images[name], "Image mismatch " + name
    )
    require(
        meta["RestartCount"] == 0 and not meta["State"]["OOMKilled"],
        "Restart or OOM " + name,
    )
    if name == "migrate":
        require(
            meta["State"]["Status"] == "exited" and meta["State"]["ExitCode"] == 0,
            "Migration failure",
        )
        return
    require(meta["State"]["Running"], "Not running " + name)
    host = meta["HostConfig"]
    require(not host["Privileged"], "Privileged " + name)
    if name != "postgres":
        require(
            host["ReadonlyRootfs"] and meta["Config"]["User"].split(":")[0] == "10001",
            "Unexpected runtime user or root " + name,
        )
    if name == "worker":
        require(
            "ALL" in (host["CapDrop"] or [])
            and host["Memory"] == 1280 * 2**20
            and host["PidsLimit"] == 64,
            "Missing Worker limits",
        )
    networks = set(meta["NetworkSettings"]["Networks"])
    expected = {"web": {"default", "frontend"}, "api": {"frontend", "private"}}.get(
        name, {"private"}
    )
    require(
        networks == {project + "_" + v for v in expected}, "Unexpected networks " + name
    )
    bindings = host["PortBindings"] or {}
    if name != "web":
        require(not bindings, "Unexpected published ports " + name)
    for mount in meta["Mounts"]:
        if mount["Type"] == "volume":
            require(
                mount["Name"]
                in {project + "_" + n for n in ("librarydata", "pgdata", "jobdata")},
                "Non-project volume",
            )


def postflight(project, kit, containers, images, report):
    env = kit / ".env"
    require(
        env.is_file() and not env.is_symlink() and not env.stat().st_mode & 0o077,
        "Unsafe .env mode",
    )
    require(len(containers) == len(SERVICES), "Expected six project containers")
    records = json.loads(docker("inspect", *containers))
    observed = {}
    for meta in records:
        service = meta["Config"]["Labels"]["com.docker.compose.service"]
        verify_service(service, meta, images, project)
        observed[service] = meta
    require(set(observed) == SERVICES, "Service set mismatch")
    for net in ("private", "frontend"):
        require(
            docker("network", "inspect", "-f", "{{.Internal}}", project + "_" + net)
            == "true",
            "Missing network isolation",
        )
    ports = observed["web"]["HostConfig"]["PortBindings"]
    require(
        set(ports) == {"8080/tcp"} and len(ports["8080/tcp"]) == 1,
        "Unexpected Web bindings",
    )
    port = ports["8080/tcp"][0]
    require(port["HostIp"] == "127.0.0.1", "Non-loopback Web")
    number = int(port["HostPort"])
    require(request(number, "/"), "Empty Web response")
    health = json.loads(request(number, "/api/health"))
    require(
        all(
            health.get(k) == "ok" for k in ("api", "worker", "maintenance", "database")
        ),
        "Unhealthy service",
    )
    require(
        json.loads(request(number, "/api/bootstrap"))["offline"] is True, "Not offline"
    )
    require(
        json.loads(request(number, "/api/auth/providers")) == ["local"],
        "External login enabled",
    )
    request(number, "/api/admin/users", 401)
    require(
        hashlib.sha256(request(number, "/third-party-licenses.txt")).hexdigest()
        == NOTICES,
        "Web notices changed",
    )
    report.update(
        images=images, web_notices=NOTICES, offline=True, anonymous_admin_denied=True
    )


def local_engine():
    require(platform.system() == "Linux", "Run on the deployment host")
    require(
        os.environ.get("DOCKER_CONTEXT", "") in ("", "default"),
        "Unexpected Docker context",
    )
    endpoint = os.environ.get("DOCKER_HOST")
    if not endpoint or os.environ.get("DOCKER_CONTEXT"):
        endpoint = docker("context", "inspect", "-f", "{{.Endpoints.docker.Host}}")
    require(endpoint.startswith("unix:///"), "Local Docker socket required")


def main(args, report):
    p = args.project
    require(re.fullmatch("[a-z0-9][a-z0-9_-]*", p), "Invalid project")
    local_engine()
    info = json.loads(docker("info", "-f", "{{json .}}"))
    require(
        info["OSType"] == "linux" and info["Architecture"] in ("amd64", "x86_64"),
        "Linux amd64 required",
    )
    ids = check_kit(args.kit)
    report.update(
        engine=info["ServerVersion"],
        compose=docker("compose", "version", "--short"),
        kernel=platform.release(),
        cpus=info["NCPU"],
        memory_bytes=info["MemTotal"],
        disk_available=shutil.disk_usage(info["DockerRootDir"]).free,
        cgroup=info["CgroupVersion"],
        manifest=sha(args.kit / "checksums.json"),
    )
    containers = docker(
        "ps", "-aq", "--filter", "label=com.docker.compose.project=" + p
    ).splitlines()
    if args.phase == "before":
        require(not containers, "Existing project")
        preflight(p, args.kit, report)
    else:
        postflight(p, args.kit, containers, ids, report)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("phase", choices=["before", "after"])
    cli.add_argument("kit", type=Path)
    cli.add_argument("project")
    args = cli.parse_args()
    report = {"phase": args.phase, "utc": time.time(), "ok": False}
    try:
        main(args, report)
        report["ok"] = True
    except ValueError as e:
        report["error"] = str(e)
    except (OSError, subprocess.SubprocessError, KeyError, TypeError) as e:
        report["error"] = type(e).__name__
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if report["ok"] else 1)
