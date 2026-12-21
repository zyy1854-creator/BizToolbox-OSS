"""Collect and check the Debian source sets pinned in the W08 Office inventory."""

import argparse
import csv
import hashlib
import re
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from http.client import IncompleteRead
from pathlib import Path
from urllib.request import Request, urlopen

INDEX = Path(__file__).resolve().parents[2] / "docs/w08/engines/sources.csv"


def check(file, row):
    if file.stat().st_size != int(row["bytes"]):
        raise ValueError("Incorrect size: " + file.name)
    with file.open("rb") as data:
        if hashlib.file_digest(data, "sha256").hexdigest() != row["sha256"]:
            raise ValueError("Incorrect SHA-256: " + file.name)


def transfer(out, url, size):
    for attempt in range(6):
        offset = out.tell()
        request = Request(url)
        if offset:
            request.add_header("Range", f"bytes={offset}-")
        try:
            with urlopen(request, timeout=60) as stream:
                if stream.status == 206:
                    if (
                        stream.headers.get("Content-Range")
                        != f"bytes {offset}-{size - 1}/{size}"
                    ):
                        raise ValueError("Unexpected range: " + url)
                elif stream.status == 200:
                    out.seek(0)
                    out.truncate()
                else:
                    raise ValueError("Unexpected response: " + url)
                while block := stream.read(1024 * 1024):
                    if out.tell() + len(block) > size:
                        raise ValueError("Oversized response: " + url)
                    out.write(block)
                if out.tell() == size:
                    return
                raise OSError("Incomplete response: " + url)
        except (OSError, IncompleteRead):
            if attempt == 5:
                raise
            time.sleep(2**attempt)


def download(file, row):
    with tempfile.TemporaryDirectory(dir=file.parent) as folder:
        temp = Path(folder) / file.name
        with temp.open("xb") as out:
            transfer(out, row["source"], int(row["bytes"]))
        check(temp, row)
        temp.rename(file)


PYTHON_INDEX = INDEX.parents[1] / "distribution/python-sources.csv"


def prepare(root, fetch=False, index=INDEX):
    python_sources = index == PYTHON_INDEX
    pattern = (
        r"https://files\.pythonhosted\.org/packages/[a-f0-9/]+/[\w.+-]+\.tar\.gz"
        if python_sources
        else r"https://deb\.debian\.org/debian(?:-security)?/pool/[\w.+~/-]+"
    )
    files = {}
    groups = {}
    with index.open(encoding="utf8") as stream:
        for row in csv.DictReader(stream):
            url = row["source"]
            if not re.fullmatch(pattern, url):
                raise ValueError(url)
            name = url.rsplit("/", 1)[1]
            if (
                not name
                or name in (".", "..")
                or name in files
                or ".." in url.split("/")
            ):
                raise ValueError(name)
            if int(row["bytes"]) <= 0 or not re.fullmatch(
                "[a-f0-9]{64}", row["sha256"]
            ):
                raise ValueError("Invalid source record: " + name)
            files[name] = row
            groups.setdefault((row["name"], row["version"]), []).append(name)
    if not files:
        raise ValueError("Empty inventory")
    if fetch:
        root.mkdir(mode=0o700, exist_ok=True)
    if root.is_symlink() or any(
        p.is_symlink() or not p.is_file() or p.name not in files for p in root.iterdir()
    ):
        raise ValueError("Unexpected cache entry")

    def ensure(name):
        file = root / name
        if fetch and not file.exists():
            download(file, files[name])
        check(file, files[name])

    with ThreadPoolExecutor(6) as pool:
        list(pool.map(ensure, sorted(files, key=lambda n: -int(files[n]["bytes"]))))
    for key, names in groups.items():
        if python_sources:
            if len(names) != 1:
                raise ValueError(key)
            continue
        descriptors = [n for n in names if n.endswith(".dsc")]
        if len(descriptors) != 1:
            raise ValueError(key)
        dsc = descriptors[0]
        data = (root / dsc).read_text(encoding="utf8")
        if any(
            re.findall(rf"^{field}: (.+)$", data, re.MULTILINE) != [value]
            for field, value in zip(("Source", "Version"), key, strict=True)
        ):
            raise ValueError("Descriptor identity mismatch: " + dsc)
        references = set(
            re.findall(r"^ ([0-9a-f]{64}) +(\d+) +(\S+)$", data, re.MULTILINE)
        )
        expected = {
            (files[n]["sha256"], files[n]["bytes"], n) for n in names if n != dsc
        }
        if not expected or references != expected:
            raise ValueError("Source set mismatch: " + dsc)
    print(
        len(groups),
        "source packages,",
        len(files),
        "files,",
        sum(int(r["bytes"]) for r in files.values()),
        "bytes verified",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["fetch", "verify"])
    parser.add_argument("directory", type=Path)
    parser.add_argument(
        "--python",
        action="store_true",
        help="Use the additional W08 PyPI source manifest",
    )
    args = parser.parse_args()
    prepare(
        args.directory, args.mode == "fetch", PYTHON_INDEX if args.python else INDEX
    )
