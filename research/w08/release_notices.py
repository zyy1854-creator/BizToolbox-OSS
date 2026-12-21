"""Read selected R7 image layers offline and match the tracked notice inventories."""

import argparse
import csv
import hashlib
import json
import posixpath
import re
import tarfile
from pathlib import Path

BASE = Path(__file__).resolve().parents[2] / "docs/w08"
SITE = "usr/local/lib/python3.12/site-packages/"
WEB = "usr/share/nginx/html/third-party-licenses.txt"
REGISTRY = SITE + "rapidocr/default_models.yaml"
NOTICE = SITE + "rapidocr-3.10.1.dist-info/licenses/MODEL_LICENSES.md"


def read(file):
    return json.loads((BASE / file).read_bytes())


def digest(data):
    return hashlib.sha256(data).hexdigest()


def verify(path, expected):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected regular file " + str(path))
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError("Digest mismatch " + str(path))


def selected(layer, keep):
    # Read only matching file bodies. Links stay in the virtual filesystem.
    entries = {}
    removed = []
    with tarfile.open(fileobj=layer, mode="r|*") as tar:
        for item in tar:
            path = posixpath.normpath("/" + item.name).lstrip("/")
            parent, _, name = path.rpartition("/")
            if name.startswith(".wh."):
                removed.append(
                    posixpath.join(parent, "" if name == ".wh..wh..opq" else name[4:])
                )
            elif item.issym() or item.islnk():
                target = posixpath.join(parent if item.issym() else "", item.linkname)
                entries[path] = posixpath.normpath("/" + target).lstrip("/")
            elif item.isfile():
                if (
                    path in keep
                    or path.startswith("usr/share/common-licenses/")
                    or (path.startswith("usr/share/doc/") and name == "copyright")
                    or path.endswith(".onnx")
                ):
                    entries[path] = tar.extractfile(item).read()
                else:
                    entries[path] = None
    return removed, entries


def merge(fs, layer):
    removed, entries = layer
    for target in removed:
        prefix = target.rstrip("/") + "/" if target else ""
        for path in list(fs):
            if path == target or path.startswith(prefix):
                del fs[path]
    fs.update(entries)


def resolve(fs, path):
    for _ in range(40):
        current = ""
        for part in path.split("/"):
            current = posixpath.join(current, part)
            value = fs.get(current)
            if isinstance(value, str):
                path = value + path[len(current) :]
                break
        else:
            if not isinstance(value, bytes) or not value:
                raise ValueError("Missing R7 content " + path)
            return value
    raise ValueError("Too many links " + path)


def inventory():
    evidence = read("distribution/evidence.json")
    materials = read("engines/materials.json")
    records = []

    def add(service, kind, package, version, path, sha):
        records.append(
            {
                "service": service,
                "kind": kind,
                "package": package,
                "version": version,
                "path": path,
                "sha256": sha,
            }
        )

    with (BASE / "distribution/system.csv").open(encoding="utf8") as stream:
        for row in csv.DictReader(stream):
            name = row["package"]
            add(
                row["service"],
                "deb",
                name,
                row["version"],
                "usr/share/doc/" + name + "/copyright",
                row["copyright_sha256"],
            )
    for key, sha in evidence["common"].items():
        service, path = key.split("/", 1)
        add(service, "common", path.split("/")[-1], "", "usr/share/" + path, sha)
    add(
        "web",
        "web",
        "Vite",
        "",
        WEB,
        read("round8/frontend.json")["web_notices_sha256"],
    )
    for service in ("api", "worker"):
        for name, version, paths in read("engines/" + service + ".json"):
            info = materials["wheels"].get(name)
            if name != "pip" and (
                not info
                or version != info["version"]
                or set(paths) != set(info["notices"])
            ):
                raise ValueError("Wheel mismatch " + name)
            for path in paths:
                if path.endswith(".py"):
                    continue
                sha = None if name == "pip" else info["notices"][path]
                add(
                    service,
                    "wheel",
                    name,
                    version,
                    path.lstrip("/") if path.startswith("/") else SITE + path,
                    sha,
                )
    add(
        "worker",
        "registry",
        "rapidocr",
        "3.10.1",
        REGISTRY,
        materials["registry_sha256"],
    )
    # Additional texts outside the Debian copyright and wheel metadata paths.
    for service in ("api", "worker"):
        add(
            service,
            "runtime",
            "CPython",
            "3.12",
            "usr/local/lib/python3.12/LICENSE.txt",
            "3b2f81fe21d181c499c59a256c8e1968455d6689d269aa85373bfb6af41da3bf",
        )
    for service in ("api", "worker", "web"):
        add(
            service,
            "example",
            "ca-certificates",
            "",
            "usr/share/doc/ca-certificates/examples/ca-certificates-local/debian/copyright",
            "ccfe62f0f73541f1c76a6d33aed26290391685c43f914a5e24c6b1f72cddcdff",
        )
    for file, sha in {
        "LICENSE.html": "c5e5a7df628bc9d2ddd512c4092afda797f33d2956d21352fb1fc4b4f10a0c73",
        "NOTICE": "f1ec8ebe1f17c8b58d04ffe5715b88e196f9fd26867cf567ec6a9d27f4b4b0a7",
    }.items():
        add(
            "worker",
            "office",
            "LibreOffice",
            materials["office"],
            "usr/lib/libreoffice/" + file,
            sha,
        )
    return records


def check_models(registry, notice, models):
    matches = re.findall(
        r"model_dir:\s*(\S+\.onnx)\s+SHA256:\s*([a-f0-9]{64})", registry.decode()
    )
    sources = {}
    for name, sha in models.items():
        urls = {url for url, h in matches if h == sha and url.endswith("/" + name)}
        if len(urls) != 1:
            raise ValueError("Model registry mismatch " + name)
        url = urls.pop()
        if not any(
            all(v in line for v in (name, sha, url))
            for line in notice.decode().splitlines()
        ):
            raise ValueError("Model attribution mismatch " + name)
        sources[name] = {"sha256": sha, "source": url}
    return sources


def collect(kit):
    release = read("candidate/report.json")
    verify(kit / "checksums.json", release["manifest_sha256"])
    checks = json.loads((kit / "checksums.json").read_bytes())
    for name in ("images.tar", "images.json"):
        verify(kit / name, checks[name])
    ids = json.loads((kit / "images.json").read_bytes())
    if ids != read("candidate/images.json"):
        raise ValueError("Unexpected R7 images")
    records = inventory()
    m = read("engines/materials.json")
    assets = {SITE + k: v for k, v in m["native_libraries"].items()}
    assets.update({k.lstrip("/"): v for k, v in m["fonts"].items()})
    models = {SITE + "rapidocr/models/" + k: v for k, v in m["models"].items()}
    assets.update(models)
    keep = {item["path"] for item in records} | set(assets)
    bodies = {}
    layers = {}
    with tarfile.open(kit / "images.tar") as archive:
        images = {
            "sha256:" + digest(archive.extractfile(item["Config"]).read()): item[
                "Layers"
            ]
            for item in json.load(archive.extractfile("manifest.json"))
        }
        for service in ("web", "postgres", "api", "worker"):
            fs = {}
            for key in images[ids[service]]:
                if key not in layers:
                    layers[key] = selected(archive.extractfile(key), keep)
                merge(fs, layers[key])
            for item in records:
                if item["service"] != service:
                    continue
                content = resolve(fs, item["path"])
                sha = digest(content)
                if item["sha256"] not in (None, sha):
                    raise ValueError("Notice mismatch " + item["path"])
                item["sha256"] = sha
                bodies[sha] = content
            actual = {p for p in fs if p.endswith(".onnx")}
            if actual != (set(models) if service == "worker" else set()):
                raise ValueError("Unexpected models " + service + str(actual))
            if service == "worker":
                for path, sha in assets.items():
                    if digest(resolve(fs, path)) != sha:
                        raise ValueError("Asset mismatch " + path)
                sources = check_models(
                    resolve(fs, REGISTRY), resolve(fs, NOTICE), m["models"]
                )
    return {
        "manifest_sha256": release["manifest_sha256"],
        "images": ids,
        "models": sources,
        "assets": assets,
        "references": records,
    }, bodies


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kit", type=Path)
    args = parser.parse_args()
    index, texts = collect(args.kit)
    print(len(index["references"]), len(texts))
