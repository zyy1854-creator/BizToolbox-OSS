"""Pack and verify the internal R7 source and attribution review archive offline."""

import argparse
import csv
import hashlib
import io
import json
import re
import tarfile
from collections import Counter, defaultdict
from pathlib import Path

from research.w08 import release_notices as notices
from research.w08 import source_cache

BASE = notices.BASE
INDEXES = (
    "candidate/checksums.json",
    "candidate/images.json",
    "candidate/report.json",
    "engines/sources.csv",
    "engines/materials.json",
    "distribution/system.csv",
    "distribution/python-sources.csv",
    "distribution/libraries.csv",
    "distribution/native-sources.csv",
    "distribution/native.json",
    "distribution/runtime-versions.json",
    "provenance/sources.csv",
    "provenance/report.json",
    "provenance/notices.json",
    "round8/frontend.json",
    "round8/rpm.json",
)
README = """R7 INTERNAL REVIEW ONLY - distribution not approved.

Check the archive SHA-256 against the separately supplied report before use.
image-index.json maps container paths and services to notices/<sha256>.txt.
The API image is also used for migration and maintenance. Assets and model
weights are indexed by digest only. See ocr/ for the registry and notices.
See office/ for the LibreOffice LICENSE.html and NOTICE, web/ for frontend
notices and python/ for the CPython license.
See system-coverage.csv and audit/distribution/system.csv for Debian coverage.
A cached source version is not proof that the binary was built from it.
Only a subset of base sources and Python sources is included. Native sources
are candidates. Some include historical RPMs, keys and build scripts. Do not
execute or install review materials. Keep each upstream license and notice.
Review all applicable terms before any distribution.
"""


def encoded(data):
    return (json.dumps(data, sort_keys=True, indent=2) + "\n").encode()


def rows(name):
    with (BASE / name).open(encoding="utf8") as f:
        return list(csv.DictReader(f))


def coverage():
    sources = {(r["name"], r["version"]) for r in rows("engines/sources.csv")}
    services = defaultdict(set)
    counts = Counter()
    for row in rows("distribution/system.csv"):
        key = row["source"], row["source_version"]
        services[key].add(row["service"])
        counts[key] += 1
    if not sources <= services.keys():
        raise ValueError("Unexpected source set")
    data = io.StringIO()
    out = csv.writer(data, lineterminator="\n")
    out.writerow(["source", "version", "services", "package_rows", "cache"])
    for key in sorted(services):
        out.writerow(
            [
                *key,
                " ".join(sorted(services[key])),
                counts[key],
                "present" if key in sources else "missing",
            ]
        )
    return data.getvalue().encode(), {
        "system_versions": len(services),
        "cached_versions": len(sources),
        "missing_versions": len(services) - len(sources),
        "cached_package_rows": sum(counts[k] for k in sources),
        "all_package_rows": sum(counts.values()),
    }


def safe(name):
    if not re.fullmatch(r"[a-zA-Z0-9._+@~-]+", name) or name in (".", ".."):
        raise ValueError("Unsafe material name " + name)
    return name


def gather(cache, kit):
    source_cache.prepare(cache / "office-sources")
    source_cache.prepare(cache / "python-sources84", index=source_cache.PYTHON_INDEX)
    index, bodies = notices.collect(kit)
    matrix, summary = coverage()
    files = {
        "README.txt": README.encode(),
        "image-index.json": encoded(index),
        "system-coverage.csv": matrix,
    }
    for name in INDEXES:
        # Normalize checkout line endings only for project audit indexes.
        files["audit/" + name] = (BASE / name).read_bytes().replace(b"\r\n", b"\n")
    for sha, body in bodies.items():
        files["notices/" + sha + ".txt"] = body
    for row in index["references"]:
        if row["kind"] in {"office", "web", "runtime"}:
            folder = "python" if row["kind"] == "runtime" else row["kind"]
            key = folder + "/" + safe(row["path"].split("/")[-1])
            files[key] = bodies[row["sha256"]]
        if row["service"] == "worker" and (
            row["package"] == "rapidocr" or row["package"] == "Apache-2.0"
        ):
            files["ocr/" + safe(row["path"].split("/")[-1])] = bodies[row["sha256"]]
    if not all(
        "ocr/" + n in files
        for n in ("MODEL_LICENSES.md", "LICENSE", "Apache-2.0", "default_models.yaml")
    ):
        raise ValueError("Missing model materials")
    targets = [
        ("debian", "engines/sources.csv", "office-sources"),
        ("python", "distribution/python-sources.csv", "python-sources84"),
        ("native", "distribution/native-sources.csv", "w08-native-licenses/sources"),
        ("supplement", "provenance/sources.csv", "w08-native-supplement/packages"),
    ]
    for group, lock, location in targets:
        entries = rows(lock)
        summary[group + "_files"] = len(entries)
        for item in entries:
            name = safe(item.get("file") or item["source"].split("/")[-1])
            target = "sources/" + group + "/" + name
            file = cache / location / name
            if target in files or file.stat().st_size != int(item["bytes"]):
                raise ValueError("Repeated or incorrect source " + name)
            files[target] = (file, item["sha256"])
    for name, sha in notices.read("distribution/native-checksums.json").items():
        if name.startswith("notices/"):
            key = safe(name.split("/", 1)[1])
            files["native-notices/" + key] = (
                cache / "w08-native-licenses/notices" / key,
                sha,
            )
    for name, sha in notices.read("provenance/notices.json").items():
        files["supplement-notices/" + safe(name)] = (
            cache / "w08-native-supplement/notices" / name,
            sha,
        )
    summary.update(
        manifest_sha256=index["manifest_sha256"],
        distribution_approved=False,
        references=dict(Counter(row["kind"] for row in index["references"])),
        unique_texts=len(bodies),
        models=index["models"],
        asset_count=len(index["assets"]),
        native_notices=sum(k.startswith("native-notices/") for k in files),
        supplement_notices=sum(k.startswith("supplement-notices/") for k in files),
    )
    return files, summary


def write(archive, files):
    sums = {}
    with tarfile.open(archive, "x", format=tarfile.GNU_FORMAT) as tar:
        for name, source in sorted(files.items()):
            info = tarfile.TarInfo(name)
            if isinstance(source, bytes):
                sums[name] = notices.digest(source)
                info.size = len(source)
                tar.addfile(info, io.BytesIO(source))
            else:
                file, sha = source
                if file.is_symlink() or not file.is_file():
                    raise ValueError("Invalid source " + name)
                sums[name] = sha
                info.size = file.stat().st_size
                with file.open("rb") as f:
                    tar.addfile(info, f)
        manifest = encoded(sums)
        info = tarfile.TarInfo("SHA256.json")
        info.size = len(manifest)
        tar.addfile(info, io.BytesIO(manifest))
    return sums


def check(archive, expected):
    notices.verify(archive, expected)
    seen = {}
    with tarfile.open(archive, "r:") as tar:
        for item in tar:
            if not item.isfile() or item.name in seen:
                raise ValueError("Duplicate or invalid member")
            for part in item.name.split("/"):
                safe(part)
            if item.name == "SHA256.json":
                if (
                    not seen
                    or item.size > 2_000_000
                    or tar.extractfile(item).read() != encoded(seen)
                ):
                    raise ValueError("Member digest mismatch")
                if tar.next() is not None:
                    raise ValueError("Trailing member")
                return seen
            with tar.extractfile(item) as f:
                seen[item.name] = hashlib.file_digest(f, "sha256").hexdigest()
    raise ValueError("No manifest")


def build(cache, kit, output):
    if output.exists():
        raise FileExistsError(output)
    files, summary = gather(cache, kit)
    output.mkdir(mode=0o700)
    archive = output / "r7-review.tar"
    sums = write(archive, files)
    with archive.open("rb") as f:
        sha = hashlib.file_digest(f, "sha256").hexdigest()
    if check(archive, sha) != sums:
        raise ValueError("Unexpected archive contents")
    summary.update(
        archive_sha256=sha,
        bytes=archive.stat().st_size,
        files_excluding_manifest=len(sums),
    )
    (output / "system-coverage.csv").write_bytes(files["system-coverage.csv"])
    (output / "report.json").write_bytes(encoded(summary))
    print("Verified", len(sums), "files", sha)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="mode", required=True)
    pack = commands.add_parser("build")
    pack.add_argument("cache", type=Path)
    pack.add_argument("kit", type=Path)
    pack.add_argument("output", type=Path)
    verify = commands.add_parser("verify")
    verify.add_argument("archive", type=Path)
    verify.add_argument("--sha256", required=True)
    args = cli.parse_args()
    if args.mode == "build":
        build(args.cache, args.kit, args.output)
    else:
        print("Verified", len(check(args.archive, args.sha256)), "files")
