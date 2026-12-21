"""Plan R8 by default. Build only on an explicitly selected, isolated Linux engine."""

import argparse
import json
import os
import subprocess
import sys
import tarfile
from pathlib import Path

from research.w08 import release_notices as image
from research.w08.base_sources import require, sha
from research.w08.prepare_offline import verify_stage
from scripts import ops, pack_kit

NOTICE_ROOT = "usr/share/doc/biztoolbox-oss/"


def commands(cache, project):
    result = []
    flags = [
        "docker",
        "buildx",
        "build",
        "--builder=default",
        "--load",
        "--network=none",
        "--pull=false",
        "--no-cache",
        "--platform=linux/amd64",
        "--build-arg",
        "OFFLINE_BUILD=1",
    ]
    for name, switch in (("api", "0"), ("worker", "1")):
        result.append(
            [
                *flags,
                "--build-context",
                "worker_cache=" + str(cache / "worker-cache"),
                "--build-arg",
                "WITH_OFFICE=" + switch,
                "--build-arg",
                "WITH_OCR=" + switch,
                "-f",
                "backend/Dockerfile",
                "-t",
                project + "-" + name,
                ".",
            ]
        )
    result.append(
        [
            *flags,
            "--build-context",
            "frontend_cache=" + str(cache / "frontend-cache"),
            "-f",
            "frontend/Dockerfile",
            "-t",
            project + "-web",
            "frontend",
        ]
    )
    for service in ("maintenance", "migrate"):
        result.append(["docker", "tag", project + "-api", project + "-" + service])
    return result


def check_layers(kit, spec):
    ids = json.loads((kit / "images.json").read_bytes())
    require(
        set(ids) == ops.SERVICES and ids["api"] == ids["maintenance"] == ids["migrate"],
        "Unexpected service image mapping",
    )
    backend = {
        NOTICE_ROOT + name.removeprefix("backend/notices/"): h
        for name, h in spec["files"].items()
        if name.startswith("backend/notices/")
    }
    backend.update(
        {
            "srv/" + name.removeprefix("backend/"): h
            for name, h in spec["files"].items()
            if name.startswith(("backend/app/", "backend/alembic/"))
        }
    )
    web = {image.WEB: spec["files"]["checks/web.txt"]}
    keep = set(backend) | set(web)
    layers = {}
    with tarfile.open(kit / "images.tar", "r:") as archive:
        images = {}
        for entry in json.load(archive.extractfile("manifest.json")):
            raw = archive.extractfile(entry["Config"]).read()
            config = json.loads(raw)
            require(
                config["os"] == "linux"
                and config["architecture"] == "amd64"
                and not entry.get("RepoTags"),
                "Wrong platform or tagged image",
            )
            images["sha256:" + image.digest(raw)] = entry["Layers"]
        require(
            set(images) == set(ids.values()) and len(images) == 4,
            "Unexpected exported images",
        )
        for svc, expected in (("web", web), ("api", backend), ("worker", backend)):
            fs = {}
            for layer in images[ids[svc]]:
                if layer not in layers:
                    layers[layer] = image.selected(archive.extractfile(layer), keep)
                image.merge(fs, layers[layer])
            for name, h in expected.items():
                body = fs.get(name)
                require(
                    isinstance(body, bytes) and image.digest(body) == h,
                    "Image input mismatch " + name,
                )


def build(stage, cache, expected, out, host, root):
    stage = stage.resolve()
    cache = cache.resolve()
    plan = verify_stage(stage, cache, expected)
    require(plan["target"] in ("W08-R8", "W08-R8.1"), "Unknown release")
    version = plan["target"].lower().removeprefix("w08-")
    project = "bizoss-" + version.replace(".", "-") + "-" + expected[:12]
    steps = commands(cache, project)
    if out is None:
        print(
            json.dumps(
                {
                    "project": project,
                    "base_images": plan["base_images"],
                    "steps": steps,
                    "executed": False,
                },
                indent=2,
            )
        )
        return
    require(
        host and root and root.is_absolute() and host.startswith("unix:///"),
        "Specify a dedicated local build socket and engine root",
    )
    socket = Path(host.removeprefix("unix://"))
    require(
        socket.is_socket()
        and socket.resolve() != Path("/var/run/docker.sock").resolve(),
        "Expected a dedicated socket",
    )
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(
            ("DOCKER_", "BIZ_", "BUILDX_", "COMPOSE_", "BUILDKIT_", "PYTHON")
        )
    }
    env.update(DOCKER_HOST=host, PYTHONDONTWRITEBYTECODE="1")

    def docker(*args):
        return subprocess.check_output(
            ["docker", *args], env=env, cwd=stage / "context", text=True, timeout=30
        ).strip()

    require(
        docker("info", "--format", "{{.DockerRootDir}}") == str(root),
        "Build engine mismatch",
    )
    require(
        not docker("ps", "-aq") and not docker("volume", "ls", "-q"),
        "Use a dedicated engine without containers or volumes",
    )
    for pin in plan["base_images"].values():
        require(
            docker("image", "inspect", "--format", "{{.Os}}/{{.Architecture}}", pin)
            == "linux/amd64",
            "Missing amd64 base",
        )
    for service in sorted(ops.SERVICES - {"postgres"}):
        require(
            not docker("image", "ls", "-q", project + "-" + service + ":latest"),
            "Existing build tag",
        )
    out = out.resolve()
    require(
        not out.is_relative_to(stage)
        and not out.is_relative_to(cache / "worker-cache")
        and not out.is_relative_to(cache / "frontend-cache"),
        "Keep output outside inputs",
    )
    out.mkdir(mode=0o700)
    kit = out / "kit"
    for cmd in steps + [
        [sys.executable, "-B", "scripts/ops.py", "export", "-p", project, str(kit)]
    ]:
        subprocess.run(
            cmd, cwd=stage / "context", env=env, check=True, stdin=subprocess.DEVNULL
        )
    verify_stage(stage, cache, expected)
    check_layers(kit, plan)
    manifest = sha(kit / "checksums.json")
    path = out / f"biztoolbox-oss-w08-{version}-linux-amd64.tar.gz"
    stamp = pack_kit.pack(kit, path, manifest)
    receipt = {
        "archive_sha256": stamp,
        "manifest_sha256": manifest,
        "plan_sha256": expected,
        "distribution_approved": False,
        "installation_verified": False,
    }
    (out / "receipt.json").write_text(
        json.dumps(receipt, indent=2) + "\n", encoding="utf8"
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", type=Path)
    cli.add_argument("--cache", required=True, type=Path)
    cli.add_argument("--sha256", required=True)
    cli.add_argument("--execute-into", type=Path)
    cli.add_argument("--socket")
    cli.add_argument("--engine-root", type=Path)
    args = cli.parse_args()
    build(
        args.stage,
        args.cache,
        args.sha256,
        args.execute_into,
        args.socket,
        args.engine_root,
    )
