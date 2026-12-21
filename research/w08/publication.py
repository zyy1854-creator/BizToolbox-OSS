"""Build an internal, non-executable R7 notice review kit from verified local evidence."""

import argparse
import csv
import io
import json
import tarfile
from collections import Counter, defaultdict
from pathlib import Path

from research.w08 import companion, release_extras
from research.w08.base_sources import require, sha
from research.w08.release_notices import BASE, digest, read

ROOT = BASE.parents[1]
EXCLUDED = {
    "cv2/data/haarcascade_license_plate_rus_16stages.xml",
    "packaging/licenses/__pycache__/__init__.cpython-312.pyc",
    "packaging/licenses/__pycache__/_spdx.cpython-312.pyc",
}


def csv_data(rows):
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode()


def text_body(name, body):
    require(body and b"\0" not in body, "Unexpected binary or empty file " + name)
    return body


def native_rows():
    extra = {r["library"]: r for r in read("provenance/report.json")["matches"]}
    known = {
        r["file"]: r["sha256"]
        for name in ("distribution/native-sources.csv", "provenance/sources.csv")
        for r in companion.rows(name)
    }
    group = read("round10/replacement.json")
    trials = read("round10/abi.json")
    require(
        group["restored"] and trials["restored"] and trials["passed"] == 27,
        "Failed rollback or replacement",
    )
    originals = read("engines/materials.json")["native_libraries"]
    rows = []
    for r in companion.rows("distribution/libraries.csv"):
        path = r["library"]
        upstream = r["upstream_candidate"]
        name = {
            "FFmpeg 5.1.6": "ffmpeg-5.1.6.tar.xz",
            "GEOS 3.11.4": "geos-3.11.4.tar.bz2",
        }.get(upstream, upstream)
        evidence = "upstream_candidate"
        if path in extra:
            item = extra[path]
            require(
                item["sha256"] == r["sha256"] and item["source_cached"],
                "Invalid provenance",
            )
            name = item["source"]
            if item["binary_rpm"]:
                evidence = "rpm_payload_match"
        require(
            r["sha256"] == originals.pop(path) and name in known,
            "Unknown native library",
        )
        mode = "group" if path in group["libraries"] else "single"
        if mode == "single":
            require(not trials["libraries"][path][-1]["error"], "Failed single trial")
        rows.append(
            {
                "wheel": r["wheel"],
                "version": r["version"],
                "path": path,
                "sha256": r["sha256"],
                "candidate": name,
                "source_sha256": known[name],
                "evidence": evidence,
                "trial": mode,
                "build_equivalence": "unverified",
            }
        )
    require(not originals and len(rows) == 35, "Native coverage mismatch")
    return rows


def gather(review):
    manifest = companion.check(review, read("round9/report.json")["archive_sha256"])
    files = {}
    with tarfile.open(review, "r:") as tar:

        def get(name):
            data = tar.extractfile(name).read()
            require(digest(data) == manifest[name], "Changed archive member")
            return text_body(name, data)

        index = json.loads(get("image-index.json"))
        require(
            index["images"] == read("candidate/images.json")
            and index["manifest_sha256"]
            == read("candidate/report.json")["manifest_sha256"],
            "Wrong R7 archive",
        )
        refs = []
        excluded = set()
        wheels = defaultdict(set)
        metadata = read("engines/materials.json")["wheels"]
        for r in index["references"]:
            rel = r["path"].removeprefix(release_extras.image.SITE)
            if r["kind"] == "wheel" and rel in EXCLUDED:
                excluded.add(rel)
                continue
            if r["kind"] == "wheel":
                wheels[(r["package"], r["version"])].add(r["service"])
            h = r["sha256"]
            name = f"notices/{h}.txt"
            if name not in files:
                files[name] = get(name)
                require(digest(files[name]) == h, "Invalid notice digest")
            refs.append(dict(**r, archived_file=name))
        require(
            excluded == EXCLUDED and len(refs) == 888, "Unexpected filtered references"
        )
        for path in manifest:
            if path.startswith(("ocr/", "office/", "python/")):
                files[path] = get(path)
            if not path.startswith(("native-notices/", "supplement-notices/")):
                continue
            if (
                path.endswith((".spec", "-RELEASE", "-Version.txt"))
                or "/littlecms-lcms2.19-" in path
            ):
                continue
            data = get(path)
            if path.endswith(".inc"):
                data, sep, _ = data.partition(b"\n\n")
                require(
                    sep
                    and all(line.startswith(b";") for line in data.splitlines())
                    and b"notice may not be removed" in data,
                    "Unexpected JPEG header",
                )
                path += ".txt"
                data += b"\n"
            files[path] = data
    wheel_rows = []
    for (package, version), services in sorted(wheels.items()):
        meta = (
            metadata[package]
            if package != "pip"
            else {"version": "25.0.1", "metadata_only": "MIT"}
        )
        require(meta["version"] == version, "Wheel mismatch")
        wheel_rows.append(
            {
                "package": package,
                "version": version,
                "services": " ".join(sorted(services)),
                "declared_only": meta["metadata_only"],
            }
        )
    require(len(wheels) == 59, "Missing package")
    files["indexes/python.csv"] = csv_data(wheel_rows)
    files["indexes/installed.csv"] = csv_data(refs)
    files["indexes/assets.json"] = companion.encoded(index["assets"])
    files["indexes/models.json"] = companion.encoded(index["models"])
    return files, dict(Counter(r["kind"] for r in refs))


def build(cache, pip, dist, trace, out):
    require(not out.exists(), "Choose a new output directory")
    files, refs = gather(cache / "w08-r7-materials/r7-review.tar")
    docs, checks = release_extras.compare(cache / "w08-offline-rc", pip, dist, trace)
    files.update(docs)
    native = native_rows()
    files["indexes/native.csv"] = csv_data(native)
    for rel in (
        "round10/system-coverage.csv",
        "distribution/system.csv",
        "distribution/native-sources.csv",
        "provenance/sources.csv",
        "round11/modules.json",
    ):
        files["indexes/" + rel] = (BASE / rel).read_bytes().replace(b"\r\n", b"\n")
    for rel in (
        "THIRD_PARTY_NOTICES.md",
        "docs/release/ACKNOWLEDGMENTS.txt",
        "docs/release/Apache-2.0.txt",
    ):
        files[Path(rel).name] = (ROOT / rel).read_bytes().replace(b"\r\n", b"\n")
    require(
        files["Apache-2.0.txt"] == files["ocr/Apache-2.0"], "Unverified Apache text"
    )
    files["README.txt"] = (
        b"Internal review only. No publication authorized. See THIRD_PARTY_NOTICES.md and ACKNOWLEDGMENTS.txt. Original R7 paths and hashes are in indexes/installed.csv. web/ contains the corrected client notice. This archive does not contain corresponding sources.\n"
    )
    for name, data in files.items():
        text_body(name, data)
    report = {
        "distribution_approved": False,
        "release": "W08-R7",
        "manifest_sha256": read("candidate/report.json")["manifest_sha256"],
        "references": refs,
        "excluded_non_notices": sorted(EXCLUDED),
        "unique_installed_texts": sum(k.startswith("notices/") for k in files),
        "comparison": checks,
        "native_paths": len(native),
        "python_packages": 59,
    }
    files["review.json"] = companion.encoded(report)
    out.mkdir(mode=0o700)
    archive = out / "r7-notices-review.tar"
    sums = companion.write(archive, files)
    stamp = sha(archive)
    require(companion.check(archive, stamp) == sums, "Notice archive mismatch")
    for name in (
        "indexes/native.csv",
        "indexes/python.csv",
        "web/third-party-licenses.txt",
    ):
        (out / Path(name).name).write_bytes(files[name])
    report.update(
        sha256=stamp, bytes=archive.stat().st_size, files_excluding_manifest=len(sums)
    )
    (out / "report.json").write_bytes(companion.encoded(report))
    print("Verified", len(sums), "files", stamp)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for arg in ("cache", "pip", "dist", "trace", "out"):
        cli.add_argument(arg, type=Path)
    args = cli.parse_args()
    build(args.cache, args.pip, args.dist, args.trace, args.out)
