"""Recover omitted pip vendor licenses and compare R7 to a local client rebuild."""

import json
import re
import tarfile

from research.w08 import release_notices as image
from research.w08.base_sources import require

PIP_URL = "https://files.pythonhosted.org/packages/70/53/b309b4a497b09655cb7e07088966881a57d082f48ac3cb54ea729fd2c6cf/pip-25.0.1.tar.gz"
PIP_SHA = "88f96547ea48b940a3a385494e181e29fb8637898f88d88737c5049780f196ea"
VENDOR = image.SITE + "pip/_vendor/"
AUTHORS = [
    image.SITE + name + ".dist-info/AUTHORS.txt"
    for name in ("pip-25.0.1", "et_xmlfile-2.0.0")
]
WEB = "usr/share/nginx/html/"
CREDIT = "Copyright (c) 2017 钉钉开放平台团队"
WEB_SHA = "5ca7cd69c824f1df33678bede11ff33383c93b01d7a7681fa83832db4bd8ef7a"


def pip_source(archive):
    image.verify(archive, PIP_SHA)
    prefix = "pip-25.0.1/src/pip/_vendor/"
    files = {}
    notices = {}
    with tarfile.open(archive) as src:
        for member in src:
            if not member.name.startswith(prefix) or not member.isfile():
                continue
            name = member.name.removeprefix(prefix)
            data = src.extractfile(member).read()
            if re.fullmatch(
                r"(?:[^/]+/(?:LICENSE|COPYING)(?:[.-][^/]+)?|typing_extensions\.LICENSE)",
                name,
            ):
                notices[name] = data
            else:
                files[name] = image.digest(data)
    require(len(notices) == 21, "Changed vendored licenses")
    return files, notices


def check_pip(fs, expected, notices):
    versions = dict(
        line.strip().split("==")
        for line in image.resolve(fs, VENDOR + "vendor.txt").decode().splitlines()
        if line.strip()
    )
    packages = {name.split("/")[0].split(".")[0] for name in notices}
    require(
        len(versions) == 18
        and {
            {"setuptools": "pkg_resources"}.get(pkg, pkg.lower().replace("-", "_"))
            for pkg in versions
        }
        == packages,
        "Missing vendored attribution",
    )
    installed = {
        path.removeprefix(VENDOR): image.digest(
            fs[path] if isinstance(fs[path], bytes) else image.resolve(fs, path)
        )
        for path in fs
        if path.startswith(VENDOR) and not path.endswith(".pyc")
    }
    require(
        all(expected.get(name) == h for name, h in installed.items()),
        "pip vendor file mismatch",
    )
    require(
        set(expected) - installed.keys() <= {"README.rst"}, "Missing pip vendor payload"
    )
    return {
        "pins": versions,
        "files_compared": len(installed),
        "notices": len(notices),
        "source": PIP_URL,
        "sha256": PIP_SHA,
    }


def check_web(fs, dist):
    base = {p.removeprefix(WEB): image.resolve(fs, p) for p in fs if p.startswith(WEB)}
    actual = {
        p.relative_to(dist).as_posix(): p.read_bytes()
        for p in dist.rglob("*")
        if p.is_file()
    }
    name = "third-party-licenses.txt"
    require(
        image.digest(base.pop(name))
        == image.read("round8/frontend.json")["web_notices_sha256"],
        "Unexpected R7 web notices",
    )
    base.pop("50x.html")  # nginx stock error page, not supplied by the frontend
    revised = actual.pop(name)
    require(base == actual and len(base) == 41, "Client payload changed")
    require(
        image.digest(revised) == WEB_SHA and revised.decode().count(CREDIT) == 1,
        "Missing environment credit",
    )
    modules = image.read("round11/modules.json")
    roots = {
        re.match(r"^(?:worker|client)/((?:@[^/]+/)?[^/]+)/", m)[1] for m in modules
    }
    headings = set(re.findall(r"^## (\S+) - ", revised.decode(), re.MULTILINE))
    require(
        roots | {"vue"} == headings and len(headings) == 16,
        "Unattributed client package",
    )
    return revised, {
        "matching_files": len(base),
        "rendered_modules": len(modules),
        "module_packages": sorted(roots),
        "notices": sorted(headings),
        "notices_sha256": WEB_SHA,
    }


def compare(kit, pip, dist, trace):
    require(
        json.loads(trace.read_bytes()) == image.read("round11/modules.json"),
        "Web module inventory changed",
    )
    image.verify(
        kit / "images.tar", image.read("candidate/checksums.json")["images.tar"]
    )
    ids = image.read("candidate/images.json")
    expected, notices = pip_source(pip)
    docs = {"pip-vendor/" + name: data for name, data in notices.items()}
    keep = {VENDOR + name for name in expected} | set(AUTHORS)
    keep.update(
        WEB + p.relative_to(dist).as_posix() for p in dist.rglob("*") if p.is_file()
    )
    keep.add(WEB + "50x.html")
    checks = {}
    layers = {}
    with tarfile.open(kit / "images.tar") as archive:
        images = {
            "sha256:" + image.digest(archive.extractfile(m["Config"]).read()): m[
                "Layers"
            ]
            for m in json.load(archive.extractfile("manifest.json"))
        }
        for svc in ("api", "worker", "web"):
            fs = {}
            for layer in images[ids[svc]]:
                if layer not in layers:
                    layers[layer] = image.selected(archive.extractfile(layer), keep)
                image.merge(fs, layers[layer])
            if svc == "web":
                docs["web/third-party-licenses.txt"], checks[svc] = check_web(fs, dist)
            else:
                checks[svc] = check_pip(fs, expected, notices)
                for path in AUTHORS + [VENDOR + "vendor.txt"]:
                    name = "python/" + path.removeprefix(image.SITE)
                    data = image.resolve(fs, path)
                    require(
                        docs.setdefault(name, data) == data,
                        "Vendor or author discrepancy",
                    )
    return docs, checks
