"""Fetch or verify the exact Linux amd64 Worker inputs. No network in verify mode."""

import argparse
import csv
import hashlib
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import urlopen

LOCK = Path(__file__).resolve().parent.parent / "backend/worker-linux-amd64.csv"


def entries(lock):
    result = {}
    packages = set()
    with lock.open(encoding="utf8") as stream:
        for row in csv.DictReader(stream):
            name = row["file"]
            path = urlsplit(row["url"])
            wheel = name.endswith(".whl")
            host = "files.pythonhosted.org" if wheel else "deb.debian.org"
            if (
                not name.endswith((".whl", ".deb"))
                or "/" in name
                or "\\" in name
                or path.netloc != host
                or path.scheme != "https"
                or not path.path.endswith("/" + name)
            ):
                raise ValueError("Unexpected package source: " + name)
            file = Path("wheels" if wheel else "debs") / name
            key = (wheel, re.sub("[-_.]+", "-", row["package"].lower()))
            if file in result or key in packages:
                raise ValueError("Duplicate package: " + name)
            packages.add(key)
            result[file] = row
    if not result:
        raise ValueError("Empty package lock")
    return result


def check(file, row):
    with file.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != row["sha256"]:
            raise ValueError("SHA-256 mismatch: " + file.name)


def prepare(root, lock, fetch=False):
    expected = entries(lock)
    if fetch:
        root.mkdir(mode=0o700, exist_ok=True)
    if not root.is_dir() or root.is_symlink():
        raise ValueError("Expected a dedicated cache directory")
    for file in root.rglob("*"):
        key = file.relative_to(root)
        if file.is_symlink() or not (
            (file.is_file() and key in expected)
            or (file.is_dir() and key.as_posix() in {"wheels", "debs"})
        ):
            raise ValueError("Unexpected entry: " + str(key))

    def ensure(key):
        file = root / key
        row = expected[key]
        if fetch and not file.exists():
            file.parent.mkdir(exist_ok=True)
            temp = file.with_suffix(".part")
            with temp.open("xb") as dst:
                try:
                    with urlopen(row["url"], timeout=120) as response:
                        while chunk := response.read(1024 * 1024):
                            dst.write(chunk)
                    dst.flush()
                    check(temp, row)
                except BaseException:
                    dst.close()
                    temp.unlink(missing_ok=True)
                    raise
            temp.rename(file)
        check(file, row)

    with ThreadPoolExecutor(6) as pool:
        list(pool.map(ensure, expected))
    print(f"Verified {len(expected)} packages for Linux amd64")


def pinned(lock, requirements):
    """Print hash-locked CPython requirements for the Linux amd64 image."""
    wheels = {
        re.sub("[-_.]+", "-", r["package"].lower()): r
        for path, r in entries(lock).items()
        if path.suffix == ".whl"
    }
    for raw in requirements.read_text(encoding="utf8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        name, sep, version = line.partition(";")[0].strip().partition("==")
        wheel = wheels.get(re.sub("[-_.]+", "-", name.lower()))
        if (
            not sep
            or not wheel
            or wheel["version"] != version
            or not re.fullmatch("[0-9a-f]{64}", wheel["sha256"])
        ):
            raise ValueError("Missing or inconsistent Linux wheel: " + name)
        print(line + " --hash=sha256:" + wheel["sha256"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["fetch", "verify", "pin"])
    parser.add_argument("directory", type=Path)
    parser.add_argument("--lock", type=Path, default=LOCK)
    args = parser.parse_args()
    if args.mode == "pin":
        pinned(args.lock, args.directory)
    else:
        prepare(args.directory, args.lock, args.mode == "fetch")
