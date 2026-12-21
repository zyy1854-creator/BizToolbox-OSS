"""Read-only comparison of a possible source release against the committed Git tree."""

import argparse
import json
import subprocess
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[2]
REQUIRED = {
    "README.md",
    "LICENSE",
    "CONTRIBUTING.md",
    "SECURITY.md",
    "THIRD_PARTY_NOTICES.md",
    "compose.yaml",
    ".dockerignore",
    "backend/Dockerfile",
    "backend/app/main.py",
    "backend/notices/xlwt-1.3.0/licenses.rst",
    "backend/worker-linux-amd64.csv",
    "frontend/Dockerfile",
    "frontend/package-lock.json",
    "frontend/vite.config.js",
    "frontend/build/third-party.mjs",
    "scripts/configure.py",
    "scripts/ops.py",
    "scripts/init-role.sql",
    "scripts/worker_cache.py",
}
PRODUCT = {"backend", "frontend", "templates", "scripts", "tests", ".github"}


def paths(*args):
    data = subprocess.check_output(["git", "--no-optional-locks", *args], cwd=ROOT)
    return {p.decode("utf8") for p in data.split(b"\0") if p}


def restricted(name):
    p = PurePosixPath(name.lower())
    return (
        bool(
            set(p.parts)
            & {
                ".local",
                ".git",
                "node_modules",
                "dist",
                ".data",
                ".venv",
                "__pycache__",
            }
        )
        or (p.name.startswith(".env") and p.name != ".env.example")
        or p.name.endswith(
            (
                ".dump",
                ".bin",
                ".key",
                ".pfx",
                ".pem",
                ".pyc",
                ".tar",
                ".tar.gz",
                ".whl",
                ".zip",
                ".onnx",
                ".log",
                ".sqlite",
                ".sqlite3",
            )
        )
    )


def check(committed, working, changed):
    missing = sorted(REQUIRED - committed)
    unexpected = sorted(s for s in committed | working if restricted(s))
    candidates = {s for s in working if s in REQUIRED or s.split("/")[0] in PRODUCT}
    absent = sorted(candidates - committed)
    drift = sorted((changed | (committed - working)) & (candidates | committed))
    return {
        "distribution_approved": False,
        "scope": "tree_and_names_only",
        "committed_file_count": len(committed),
        "missing_required": missing,
        "uncommitted_product_files": absent,
        "uncommitted_other_files": sorted(working - committed - candidates),
        "changed_or_deleted": drift,
        "restricted_paths": unexpected,
        "tree_ready": not (missing or unexpected or working - committed or drift),
    }


def inspect():
    revision = subprocess.check_output(
        ["git", "rev-parse", "--verify", "HEAD"], cwd=ROOT, text=True
    ).strip()
    committed = paths("ls-tree", "-r", "-z", "--name-only", revision)
    working = paths("ls-files", "-z", "--cached", "--others", "--exclude-standard")
    changed = paths("diff", "--no-ext-diff", "--name-only", "-z", revision, "--")
    return {"revision": revision, **check(committed, working, changed)}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 for a missing, inconsistent or unsafe source tree",
    )
    args = cli.parse_args()
    report = inspect()
    print(json.dumps(report, indent=2, ensure_ascii=False))
    raise SystemExit(args.strict and not report["tree_ready"])
