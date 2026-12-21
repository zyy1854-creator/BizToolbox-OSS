"""Assemble review materials for the locked Linux wheels, FFmpeg and GEOS."""

import argparse
import csv
import hashlib
import json
import re
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path

if __package__:
    from .source_cache import check, download
else:
    from source_cache import check, download

ROOT = Path(__file__).resolve().parents[2]
AUDIT = ROOT / "docs/w08"
SIGNER = "FCF986EA15E6E293A5644F10B4322F04D67658D8"
CANDIDATES = {
    "libharfbuzz-": "harfbuzz-14.5.0.tar.gz",
    "libopenjp2-": "openjpeg-v2.5.4.tar.gz",
    "liblcms2-": "littlecms-lcms2.19.tar.gz",
    "liblzma-": "xz-v5.8.4.tar.gz",
    "libtiff-": "tiff-v4.7.2.tar.gz",
    "libavif-": "libavif-v1.4.2.tar.gz",
    "libfreetype-": "freetype-ver-2-14-3.tar.gz",
    "libjpeg-": "libjpeg-turbo-3.2.0.tar.gz",
    "libvpx-": "libvpx-v1.15.0.tar.gz",
    "libzstd-": "zstd-v1.5.7.tar.gz",
    "libbrotli": "brotli-v1.2.0.tar.gz",
    "libwebp": "libwebp-v1.6.0.tar.gz",
    "libsharpyuv-": "libwebp-v1.6.0.tar.gz",
    "libpng16-ef62451c": "libpng16a-v1.6.44.tar.gz",
    "libpng16-1d1ba958": "libpng16b-v1.6.58.tar.gz",
}


def verify_signature(folder):
    with tempfile.TemporaryDirectory() as home:
        key = Path(home) / "ffmpeg.gpg"
        subprocess.run(
            [
                "gpg",
                "--no-options",
                "--homedir",
                home,
                "--batch",
                "--dearmor",
                "--output",
                key,
                folder / "ffmpeg-devel.asc",
            ],
            check=True,
        )
        status = subprocess.check_output(
            [
                "gpgv",
                "--homedir",
                home,
                "--keyring",
                key,
                "--status-fd",
                "1",
                folder / "ffmpeg-5.1.6.tar.xz.asc",
                folder / "ffmpeg-5.1.6.tar.xz",
            ],
            text=True,
        )
        if not re.search(r"^\[GNUPG:\] VALIDSIG " + SIGNER + " ", status, re.MULTILINE):
            raise ValueError("Unexpected release signer")


def inventory(archive, licenses, label):
    files = {}
    with tarfile.open(archive, "r|*") as tar:
        for item in tar:
            if not item.isfile():
                continue
            name = item.name.partition("/")[2]
            if name in files:
                raise ValueError("Duplicate archive entry")
            content = tar.extractfile(item).read()
            files[name] = hashlib.sha256(content).hexdigest()
            if name in {
                "COPYING",
                "COPYING.LGPLv2.1",
                "COPYING.0BSD",
                "COPYING.GPLv2",
                "COPYING.GPLv3",
                "LICENSE.md",
                "RELEASE",
                "Version.txt",
                "AUTHORS",
                "LICENSE",
                "LICENSE.TXT",
                "PATENTS",
                "README.ijg",
                "docs/FTL.TXT",
                "docs/GPLv2.TXT",
                "simd/nasm/jsimdext.inc",
            }:
                (licenses / (label + "-" + name.replace("/", "-"))).write_bytes(content)
    return files


def match_geos(a, b):
    common = a.keys() & b.keys()
    for name in a.keys() | b.keys():
        if (name in common or name.startswith(("src/", "include/", "capi/"))) and a.get(
            name
        ) != b.get(name):
            raise ValueError("GEOS mismatch: " + name)
    if not {"COPYING", "Version.txt", "CMakeLists.txt"} <= common:
        raise ValueError("Missing GEOS project files")
    return {
        "shared": len(common),
        "release_only": sorted(a.keys() - b.keys()),
        "tag_only": sorted(b.keys() - a.keys()),
    }


def group(name):
    if name.startswith("shapely.libs/libgeos"):
        return "GEOS 3.11.4"
    if re.match(
        r"opencv_python_headless\.libs/lib(avcodec|avformat|avutil|swresample|swscale)-",
        name,
    ):
        return "FFmpeg 5.1.6"
    for prefix, archive in CANDIDATES.items():
        if Path(name).name.startswith(prefix):
            return archive
    return "unresolved"


def wheel_evidence(cache, licenses):
    data = json.loads((AUDIT / "engines/materials.json").read_bytes())
    remaining = data["native_libraries"].copy()
    rows = []
    with (ROOT / "backend/worker-linux-amd64.csv").open(encoding="utf8") as stream:
        for row in csv.DictReader(stream):
            pkg = row["package"]
            if pkg not in {"opencv-python-headless", "shapely", "numpy", "pillow"}:
                continue
            file = cache / "wheels" / row["file"]
            with file.open("rb") as src:
                if hashlib.file_digest(src, "sha256").hexdigest() != row["sha256"]:
                    raise ValueError(file)
            with zipfile.ZipFile(file) as wheel:
                paths = []
                for n, sha in data["wheels"][pkg]["notices"].items():
                    if n.endswith(".xml"):
                        continue
                    content = wheel.read(n)
                    if hashlib.sha256(content).hexdigest() != sha:
                        raise ValueError(n)
                    (licenses / (sha + ".txt")).write_bytes(content)
                    paths.append(sha)
                for name in wheel.namelist():
                    if ".libs/" not in name or ".so" not in Path(name).name:
                        continue
                    actual = hashlib.sha256(wheel.read(name)).hexdigest()
                    if remaining.pop(name) != actual:
                        raise ValueError(name)
                    rows.append(
                        [
                            pkg,
                            row["version"],
                            name,
                            actual,
                            group(name),
                            " ".join(sorted(set(paths))),
                        ]
                    )
    if remaining:
        raise ValueError("Unmatched shared libraries")
    return sorted(rows)


def assemble(folder, cache, fetch):
    folder.mkdir(mode=0o700)
    source = folder / "sources"
    source.mkdir()
    licenses = folder / "notices"
    licenses.mkdir()
    manifest = AUDIT / "distribution/native-sources.csv"
    (folder / manifest.name).write_bytes(manifest.read_bytes().replace(b"\r\n", b"\n"))
    with manifest.open(encoding="utf8") as f:
        for row in csv.DictReader(f):
            name = row["file"]
            if (
                not re.fullmatch("[a-z0-9.-]+", name)
                or name.startswith(".")
                or not row["source"].startswith(
                    (
                        "https://ffmpeg.org/",
                        "https://download.osgeo.org/geos/",
                        "https://codeload.github.com/",
                    )
                )
            ):
                raise ValueError(name)
            path = fetch / name if fetch else source / name
            if path.is_symlink():
                raise ValueError(name)
            if fetch:
                (source / name).write_bytes(path.read_bytes())
            else:
                download(path, row)
            check(source / name, row)
    verify_signature(source)
    for archive in sorted(set(CANDIDATES.values())):
        files = inventory(source / archive, licenses, archive.removesuffix(".tar.gz"))
        if not files.keys() & {"COPYING", "LICENSE", "LICENSE.md", "LICENSE.TXT"}:
            raise ValueError("Missing upstream notices for " + archive)
    a = inventory(source / "geos-3.11.4.tar.bz2", licenses, "geos")
    b = inventory(source / "geos-tag-3.11.4.tar.gz", licenses, "geos-tag")
    ff = inventory(source / "ffmpeg-5.1.6.tar.xz", licenses, "ffmpeg")
    if (
        licenses / "ffmpeg-RELEASE"
    ).read_text().strip() != "5.1.6" or "COPYING.LGPLv2.1" not in ff:
        raise ValueError("Unexpected FFmpeg release")
    runtime = AUDIT / "distribution/runtime-versions.json"
    probes = json.loads(runtime.read_bytes())
    (folder / runtime.name).write_bytes(runtime.read_bytes().replace(b"\r\n", b"\n"))
    rows = wheel_evidence(cache, licenses)
    for _, _, name, _, upstream, _ in rows:
        version = probes["linked"].get(name)
        if (
            version
            and upstream.endswith(".tar.gz")
            and not upstream.endswith(version + ".tar.gz")
        ):
            raise ValueError("Unexpected runtime version: " + name)
    for key, prefix in {
        "libjpeg_turbo": "libjpeg-",
        "freetype2": "libfreetype-",
        "libtiff": "libtiff-",
        "webp": "libwebp",
        "littlecms2": "liblcms2-",
    }.items():
        if probes["pillow"][key] not in CANDIDATES[prefix].replace("-", "."):
            raise ValueError("Unexpected Pillow codec: " + key)
    if not set(CANDIDATES.values()) <= {r[4] for r in rows}:
        raise ValueError("Source archive without matching library")
    with (folder / "libraries.csv").open("x", encoding="utf8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            [
                "wheel",
                "version",
                "library",
                "sha256",
                "upstream_candidate",
                "wheel_notice_sha256",
            ]
        )
        writer.writerows(rows)
    evidence = json.loads((AUDIT / "distribution/evidence.json").read_bytes())["native"]
    if (evidence["ffmpeg"], evidence["geos"]) != ("5.1.6", "3.11.4"):
        raise ValueError("Runtime versions changed")
    report = {
        "ffmpeg_signer": SIGNER,
        "geos": match_geos(a, b),
        "runtime": evidence,
        "libraries": len(rows),
        "unresolved": sum(row[4] == "unresolved" for row in rows),
        "distribution_approved": False,
    }
    (folder / "native.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n"
    )
    checks = {
        p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }
    file = folder / "checksums.json"
    file.write_text(json.dumps(checks, indent=2, sort_keys=True) + "\n")
    print("Review manifest SHA-256", hashlib.sha256(file.read_bytes()).hexdigest())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    cli.add_argument("worker_cache", type=Path)
    cli.add_argument("--from-cache", type=Path, help="Use only local source archives")
    args = cli.parse_args()
    assemble(args.output, args.worker_cache, args.from_cache)
