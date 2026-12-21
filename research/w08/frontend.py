"""Cross-check offline npm archives, the lock and actual Vite license blocks."""

import argparse
import base64
import hashlib
import json
import re
import subprocess
import tarfile
from pathlib import Path

FRONT = Path(__file__).resolve().parents[2] / "frontend"
NOTICE = re.compile(
    r"(licen[cs]e|notice|copying|copyright|third.?party)", re.IGNORECASE
)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def payload(path, spec, cache):
    integrity = spec["integrity"]
    h = base64.b64decode(integrity.removeprefix("sha512-"), validate=True).hex()
    file = cache / "_cacache/content-v2/sha512" / h[:2] / h[2:4] / h[4:]
    if not file.is_file():
        if spec.get("optional") and ("os" in spec or "cpu" in spec):
            return None
        raise FileNotFoundError(path)
    if hashlib.sha512(file.read_bytes()).hexdigest() != h:
        raise ValueError("Integrity mismatch " + path)
    with tarfile.open(file, "r:gz") as archive:
        files = {}
        for item in archive:
            parts = item.name.split("/")
            if not item.isfile() or len(parts) != 2:
                continue
            name = parts[-1]
            if name == "package.json" or NOTICE.match(name):
                if name in files or item.size > 8_000_000:
                    raise ValueError("Unexpected metadata " + name)
                files[name] = archive.extractfile(item).read()
    meta = json.loads(files.pop("package.json"))
    name = spec.get("name", path.rsplit("node_modules/", 1)[-1])
    if any(
        meta[k] != v
        for k, v in {
            "name": name,
            "version": spec["version"],
            "license": spec["license"],
        }.items()
    ):
        raise ValueError("Package metadata mismatch " + path)
    return meta, files


def review(cache, dist):
    subprocess.run(
        ["node", "build/cache.mjs", "verify", cache.resolve()],
        cwd=FRONT,
        stdout=subprocess.DEVNULL,
        check=True,
    )
    lock = json.loads((FRONT / "package-lock.json").read_bytes())
    notices = (dist / "third-party-licenses.txt").read_bytes()
    sections = re.split(
        r"^## (.+)\n", notices.decode().replace("\r\n", "\n"), flags=re.MULTILINE
    )
    blocks = dict(zip(sections[1::2], sections[2::2], strict=True))
    if len(blocks) != len(sections[1::2]) or not blocks:
        raise ValueError("Duplicate or missing Vite notices")
    result = {}
    for path, spec in lock["packages"].items():
        if not path:
            continue
        item = payload(path, spec, cache)
        if item is None:
            continue
        meta, files = item
        name, version, license_id = (meta[k] for k in ("name", "version", "license"))
        heading = f"{name} - {version} ({license_id})"
        block = blocks.pop(heading, None)
        if block is not None:
            if files:
                if not any(
                    data.decode("utf-8-sig").split() == block.split()
                    for key, data in files.items()
                    if key.lower().startswith("licen")
                ):
                    raise ValueError("License text mismatch " + name)
            else:
                terms = (FRONT / "build/mit-permission.txt").read_text(encoding="utf8")
                if (
                    heading != "dingtalk-jsapi - 3.2.9 (MIT)"
                    or meta["author"] != "junlong.hjl"
                    or meta["author"] not in block
                    or not block.strip().endswith(terms.strip().replace("\r\n", "\n"))
                ):
                    raise ValueError("Unverified supplement " + name)
        result[path] = {
            "name": name,
            "version": version,
            "license": license_id,
            "tarball": spec["resolved"],
            "vite_notice": block is not None,
            "root_files_sha256": {f: sha(b) for f, b in files.items()},
        }
    if blocks:
        raise ValueError("Unmatched notices " + str(list(blocks)))
    return {
        "web_notices_sha256": sha(notices),
        "vite_entries": len(sections[1::2]),
        "missing_root_files": [
            p for p, r in result.items() if not r["root_files_sha256"]
        ],
        "packages": result,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("dist", type=Path)
    args = parser.parse_args()
    print(json.dumps(review(args.cache, args.dist), indent=2))
