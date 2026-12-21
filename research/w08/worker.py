"""Read-only probe for the combined Office and OCR image. Run with python - in /srv."""

import csv
import hashlib
import json
import re
import subprocess
from importlib import metadata
from pathlib import Path

from app.processors import ocr_assets

NOTICES = Path("/usr/share/doc/biztoolbox-oss")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def normalize(name):
    return re.sub(r"[-_.]+", "-", name.lower())


def declared_license(dist):
    info = dist.metadata
    value = info.get("License-Expression") or info.get("License", "")
    if value and "\n" not in value and len(value) <= 128:
        return value
    return [c for c in info.get_all("Classifier", []) if c.startswith("License ::")]


def collect():
    with (NOTICES / "worker-linux-amd64.csv").open() as stream:
        inputs = list(csv.DictReader(stream))
    installed = subprocess.check_output(
        ["dpkg-query", "-W", "-f=${Package}\\t${Version}\\n"], text=True
    )
    versions = dict(line.split("\t") for line in installed.splitlines())
    packages, wheels = {}, {}
    for row in inputs:
        name = row["package"]
        if row["file"].endswith(".deb"):
            if versions.get(name) != row["version"]:
                raise ValueError("Unexpected Debian package: " + name)
            path = Path("/usr/share/doc") / name / "copyright"
            labels = sorted(
                set(
                    re.findall(
                        "^License: (.+)$",
                        path.read_text(errors="replace"),
                        re.MULTILINE,
                    )
                )
            )
            packages[name] = {
                "version": versions[name],
                "copyright": str(path),
                "sha256": digest(path),
                "license_headers": labels,
            }
        else:
            dist = metadata.distribution(name)
            if dist.version != row["version"]:
                raise ValueError("Unexpected wheel: " + name)
            notices = {
                str(f): digest(f.locate())
                for f in dist.files or []
                if any(
                    term in str(f).lower()
                    for term in ["licen", "copying", "notice", "thirdpartynotices"]
                )
            }
            if normalize(name) == "xlwt":
                path = NOTICES / "xlwt-1.3.0/licenses.rst"
                notices[str(path)] = digest(path)
            if not notices:
                raise ValueError("Missing license material: " + name)
            wheels[name] = {
                "version": dist.version,
                "metadata_only": declared_license(dist),
                "notices": notices,
            }
    extra = {normalize(d.name) for d in metadata.distributions()} - {
        normalize(n) for n in wheels
    }
    if extra != {"pip"} or not ocr_assets.ready():
        raise ValueError("Unexpected Python set or unverified OCR assets")
    files = list(Path("/usr/local").rglob("*.onnx"))
    if len(files) != len(ocr_assets.MODELS):
        raise ValueError("Unexpected model count")
    models = {p.name: digest(p) for p in files}
    if models != ocr_assets.MODELS:
        raise ValueError("Unreviewed models")
    libs = Path("/usr/local/lib/python3.12/site-packages")
    return {
        "office": subprocess.check_output(["soffice", "--version"], text=True).strip(),
        "models": models,
        "registry_sha256": ocr_assets.REGISTRY,
        "fonts": {
            str(p): digest(p)
            for p in sorted(Path("/usr/share/fonts").rglob("*"))
            if p.is_file()
        },
        "native_libraries": {
            str(p.relative_to(libs)): digest(p)
            for p in sorted(libs.glob("*.libs/*.so*"))
            if p.is_file()
        },
        "common_licenses": {
            p.name: digest(p)
            for p in Path("/usr/share/common-licenses").iterdir()
            if p.is_file()
        },
        "packages": packages,
        "wheels": wheels,
    }


if __name__ == "__main__":
    print(json.dumps(collect(), indent=2, sort_keys=True))
