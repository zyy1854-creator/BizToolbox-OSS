"""Prepare and verify a minimal R8 build context without Docker or network access."""

import argparse
import json
import re
import subprocess
import tarfile
from pathlib import Path

from research.w08 import companion, release_scope
from research.w08.base_sources import require, sha
from research.w08.release_notices import digest, read, verify
from scripts import worker_cache

CREDITS = "docs/release/ACKNOWLEDGMENTS.txt"
EMBEDDED = "backend/notices/ACKNOWLEDGMENTS.txt"
INPUTS = {
    CREDITS,
    "compose.yaml",
    ".dockerignore",
    "backend/Dockerfile",
    "backend/alembic.ini",
    "backend/requirements.txt",
    "backend/requirements-ocr.txt",
    "backend/worker-linux-amd64.csv",
    "frontend/Dockerfile",
    "frontend/.dockerignore",
    "frontend/vite.config.js",
    "frontend/index.html",
    "frontend/nginx.conf",
    "frontend/package-lock.json",
    "frontend/package.json",
    "scripts/worker_cache.py",
    "scripts/ops.py",
    "scripts/pack_kit.py",
    "scripts/configure.py",
    "scripts/init-role.sql",
    "scripts/assets.py",
}
PREFIXES = (
    "backend/notices/",
    "backend/alembic/",
    "backend/app/",
    "frontend/build/",
    "frontend/src/",
)


def source_files(archive, stamp):
    verify(archive, stamp)
    allowed = set(
        (release_scope.ROOT / release_scope.LIST)
        .read_text(encoding="utf8")
        .splitlines()
    )
    # These sealed reviews predate the three GitHub templates. Keep checking
    # their entire original path set, including every build input.
    historical = {
        "522c5a3c14973bb39907b3396c719156ec792693415b6eab74ae86593fc08034",
        "f4ea8244343fa9894dd5556068bb32dae2064344c234fbdddc9159c0b2b2c4a8",
        "01f06449c1e01f889bf5c64d97ace4a52ee6fdd63a2217294749b0cda62ae221",
    }
    if (
        stamp in historical
        or stamp == "4718d82222d17f8bcf80e8dbfe06e8d46df743ebd754f2dcb2cbd8b05bb75359"
    ):
        allowed.discard("frontend/src/boot/theme.js")
    if stamp in historical:
        allowed.difference_update(
            {
                ".github/ISSUE_TEMPLATE/bug.md",
                ".github/ISSUE_TEMPLATE/feature.md",
                ".github/pull_request_template.md",
            }
        )
    allowed.remove(release_scope.INTRO)
    allowed.add("README.md")
    seen = set()
    files = {}
    with tarfile.open(archive, "r:") as tar:
        for member in tar:
            name = member.name.removeprefix("biztoolbox-oss/")
            release_scope.validate(name)
            require(
                name != member.name
                and member.isfile()
                and name in allowed
                and name not in seen,
                "Invalid review member",
            )
            seen.add(name)
            if name in INPUTS or name.startswith(PREFIXES):
                require(not release_scope.restricted(name), "Unexpected build input")
                files[name] = tar.extractfile(member).read()
    require(
        seen == allowed
        and INPUTS <= files.keys()
        and all(any(k.startswith(p) for k in files) for p in PREFIXES),
        "Incomplete source context",
    )
    return files


def verified_credits(current, original):
    current = current.replace(b"\r\n", b"\n")
    title, _, body = current.partition(b"\n")
    require(
        title == "BizToolbox OSS — Third-party acknowledgments".encode()
        and body
        and body == original.partition(b"\n")[2],
        "Review changed acknowledgments",
    )
    return current


def additions(archive, credits):
    report = read("round11/report.json")
    companion.check(archive, report["sha256"])
    files = {}
    with tarfile.open(archive, "r:") as tar:
        for member in tar:
            name = member.name
            if name.startswith(("pip-vendor/", "python/")):
                dest = "backend/notices/runtime/" + name
            elif name == "web/third-party-licenses.txt":
                dest = "checks/web.txt"
            elif name == "ACKNOWLEDGMENTS.txt":
                files[EMBEDDED] = verified_credits(
                    credits, tar.extractfile(member).read()
                )
                continue
            else:
                continue
            files[dest] = tar.extractfile(member).read()
    require(
        len(files) == 27
        and digest(files["checks/web.txt"])
        == report["comparison"]["web"]["notices_sha256"],
        "Wrong notice inputs",
    )
    return files


def pins(files):
    refs = {}
    for name in ("backend/Dockerfile", "frontend/Dockerfile", "compose.yaml"):
        for line in files[name].decode().splitlines():
            if not re.match(r"^\s*(FROM |image: )", line) or line.startswith(
                "FROM scratch AS "
            ):
                continue
            ref = line.strip().split()[1]
            require(
                re.fullmatch(r"(node|nginx|python|postgres)@sha256:[a-f0-9]{64}", ref),
                "Unpinned base image",
            )
            key = ref.split("@")[0]
            require(key not in refs, "Duplicate base image")
            refs[key] = ref
    require(set(refs) == {"node", "nginx", "postgres", "python"}, "Missing pinned base")
    return refs


def hash_tree(root):
    require(root.is_dir() and not root.is_symlink(), "Missing or linked context")
    found = {}
    for p in root.rglob("*"):
        require(not p.is_symlink(), "Linked input")
        if p.is_dir():
            continue
        require(p.is_file(), "Unsupported input")
        found[p.relative_to(root).as_posix()] = sha(p)
    return found


def verify_stage(stage, cache, expected):
    plan = stage / "plan.json"
    verify(plan, expected)
    spec = json.loads(plan.read_bytes())
    context = stage / "context"
    require(hash_tree(context) == spec["files"], "Build context mismatch")
    require(
        spec["platform"] == "linux/amd64" and not spec["distribution_approved"],
        "Invalid scope",
    )
    verify_caches(context, cache)
    return spec


def verify_caches(context, cache):
    for key in ("worker-cache", "frontend-cache"):
        folder = cache / key
        require(folder.is_dir() and not folder.is_symlink(), "Missing or linked cache")
    worker_cache.prepare(
        cache / "worker-cache", context / "backend/worker-linux-amd64.csv"
    )
    subprocess.run(
        ["node", "build/cache.mjs", "verify", (cache / "frontend-cache").resolve()],
        cwd=context / "frontend",
        check=True,
        timeout=90,
    )


def prepare(archive, cache, stage, expected):
    files = source_files(archive, expected)
    more = additions(cache / "w08-r7-notices/r7-notices-review.tar", files.pop(CREDITS))
    if b"ARG LOCAL_AUTH_ONLY=$OFFLINE_BUILD" in files["frontend/Dockerfile"]:
        # Expected inventory only. Never edit the notice emitted by the bundler.
        blocks = re.split(rb"(?m)(?=^## )", more["checks/web.txt"])
        more["checks/web.txt"] = b"".join(
            block
            for block in blocks
            if not block.startswith((b"## dingtalk-jsapi ", b"## promise-polyfill "))
        )
        require(
            digest(more["checks/web.txt"])
            == "bcdcf88169508cf9e8b1874517abc766bc9dcdbd13349494443d5145d2aea486",
            "Unexpected local-only web notices",
        )
    require(not files.keys() & more.keys(), "Duplicated notices")
    files.update(more)
    plan = {
        "target": "W08-R8.1",
        "platform": "linux/amd64",
        "source_review_sha256": expected,
        "notice_inputs_sha256": read("round11/report.json")["sha256"],
        "base_images": pins(files),
        "base_images_verified": False,
        "distribution_approved": False,
        "files": {name: digest(body) for name, body in files.items()},
    }
    stage.mkdir(mode=0o700)
    for name, data in files.items():
        path = stage / "context" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    # Publish a usable plan only after checking all inputs.
    scratch = stage / "plan.pending"
    scratch.write_bytes(companion.encoded(plan))
    stamp = sha(scratch)
    require(hash_tree(stage / "context") == plan["files"], "Staging mismatch")
    verify_caches(stage / "context", cache)
    scratch.rename(stage / "plan.json")
    print("Plan SHA-256", stamp)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=["prepare", "verify"])
    cli.add_argument("stage", type=Path)
    cli.add_argument("--cache", type=Path, required=True)
    cli.add_argument("--sha256", required=True)
    cli.add_argument("--source", type=Path)
    args = cli.parse_args()
    if args.mode == "prepare":
        if not args.source:
            cli.error("prepare requires --source")
        prepare(args.source, args.cache, args.stage, args.sha256)
    else:
        if args.source:
            cli.error("verify takes the plan digest only")
        result = verify_stage(args.stage, args.cache, args.sha256)
        print("Verified", len(result["files"]), "files")
