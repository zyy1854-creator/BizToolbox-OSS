"""Recheck the Linux wheel libraries left open by the previous inventory."""

import argparse
import csv
import gzip
import hashlib
import io
import json
import lzma
import re
import shutil
import struct
import tarfile
import zipfile
from pathlib import Path

if __package__:
    from .native import AUDIT, ROOT
    from .source_cache import check, download
else:
    from native import AUDIT, ROOT
    from source_cache import check, download

REVIEW = AUDIT / "provenance"
ARCHIVES = {
    "libssl-": "openssl-1.1.1w.tar.gz",
    "libcrypto-": "openssl-1.1.1w.tar.gz",
    "libxcb-": "libxcb-1.17.0.tar.xz",
    "libopenblas64_": "openblas-c2f4bdbb.tar.gz",
    "liblcms2-": "littlecms-lcms2.19.1.tar.gz",
}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_csv(path):
    with path.open(encoding="utf8") as f:
        return list(csv.DictReader(f))


def elf(blob):
    """Extract the two sections from the locked little-endian ELF64 objects."""
    require(blob[:6] == b"\x7fELF\x02\x01", "Unexpected ELF format")
    offset = struct.unpack_from("<Q", blob, 40)[0]
    width, count, names = struct.unpack_from("<HHH", blob, 58)
    require(
        width == 64 and names < count and offset + width * count <= len(blob),
        "Invalid sections",
    )

    def section(i):
        name, _, _, _, start, size = struct.unpack_from(
            "<IIQQQQ", blob, offset + i * width
        )
        return name, blob[start : start + size]

    strings = section(names)[1]
    selected = {}
    for i in range(count):
        start, data = section(i)
        label = strings[start : strings.index(b"\0", start)]
        if label in (b".text", b".note.gnu.build-id"):
            selected[label] = data
    note = selected[b".note.gnu.build-id"]
    require(
        note[:16] == struct.pack("<III4s", 4, 20, 3, b"GNU\0")
        and len(note) == 36
        and selected[b".text"],
        "Invalid build note or empty code",
    )
    return note[16:].hex(), sha(selected[b".text"])


def rpm_contents(path):
    """Read the pinned RPM payload as data, without installing it or running scripts."""
    with path.open("rb") as f:
        require(f.read(4) == bytes.fromhex("edabeedb"), "Bad RPM")
        offset = 96
        for signature in (True, False):
            f.seek(offset)
            header = f.read(16)
            require(header[:3] == bytes.fromhex("8eade8"), "Bad RPM header")
            count, size = struct.unpack_from(">II", header, 8)
            offset += 16 + count * 16 + size
            if signature:
                offset = (offset + 7) & ~7
        f.seek(offset)
        compressed = f.read(6)
        f.seek(offset)
        require(
            compressed.startswith((b"\x1f\x8b", b"\xfd7zXZ\x00")),
            "Unexpected RPM compression",
        )
        codec = gzip if compressed.startswith(b"\x1f\x8b") else lzma
        with codec.open(f, "rb") as archive:
            while True:
                record = archive.read(110)
                require(record[:6] == b"070701", "Bad cpio record")
                length = int(record[94:102], 16)
                size = int(record[54:62], 16)
                name = archive.read(length)[:-1].decode()
                archive.read(-(110 + length) % 4)
                if name == "TRAILER!!!":
                    return
                data = archive.read(size)
                require(len(data) == size, "Truncated payload")
                archive.read(-size % 4)
                yield name, data


def source_texts(stream, name, notices):
    with tarfile.open(fileobj=stream, mode="r|*") as archive:
        for item in archive:
            leaf = item.name.partition("/")[2]
            if item.isfile() and leaf in (
                "COPYING",
                "LICENSE",
                "GotoBLAS_00License.txt",
                "COPYING.RUNTIME",
                "COPYING3",
                "COPYING3.LIB",
                "COPYING.LIB",
                "libgfortran/COPYING",
                "libgfortran/COPYING.RUNTIME",
                "libquadmath/COPYING.LIB",
            ):
                (notices / (name + "-" + leaf.replace("/", "-"))).write_bytes(
                    archive.extractfile(item).read()
                )


def packages(paths, notices):
    result = {}
    for name, path in paths.items():
        if name.endswith(".src.rpm"):
            for member, blob in rpm_contents(path):
                if member.lower().startswith(
                    ("gcc-", "libxau-", "openblas-")
                ) and member.endswith((".tar.gz", ".tar.xz", ".tar.bz2")):
                    source_texts(io.BytesIO(blob), name, notices)
                if member.endswith(".spec"):
                    (notices / (name + ".spec")).write_bytes(blob)
            require((notices / (name + ".spec")).exists(), "Missing spec")
        elif name.endswith(".rpm"):
            srpms = set(re.findall(rb"[A-Za-z0-9.-]+\.src\.rpm", path.read_bytes()))
            require(len(srpms) == 1, "Missing or ambiguous source RPM")
            source = srpms.pop().decode()
            for member, blob in rpm_contents(path):
                if blob.startswith(b"\x7fELF"):
                    key = elf(blob)
                    require(key not in result, "Ambiguous code sections")
                    result[key] = (name, source, sha(blob))
                elif re.match(r"^(COPYING|LICENSE)", Path(member).name, re.IGNORECASE):
                    (notices / (name + "-" + Path(member).name)).write_bytes(blob)
        elif name.endswith((".tar.gz", ".tar.xz")):
            with path.open("rb") as stream:
                source_texts(stream, name, notices)
    return result


def match(paths, cache, records):
    wheels = {
        r["package"]: r for r in read_csv(ROOT / "backend/worker-linux-amd64.csv")
    }
    versions = json.loads(paths["pillow-versions.json"].read_bytes())
    require(
        versions["libxcb"] == "1.17.0" and versions["lcms2"] == "2.19.1",
        "Pillow source drift",
    )
    done = set()
    rows = []
    for old in read_csv(AUDIT / "distribution/libraries.csv"):
        lib = old["library"]
        base = Path(lib).name
        if old["upstream_candidate"] != "unresolved" and not base.startswith(
            "liblcms2-"
        ):
            continue
        wheel = wheels[old["wheel"]]
        file = cache / "wheels" / wheel["file"]
        if file not in done:
            require(sha(file.read_bytes()) == wheel["sha256"], "Wrong wheel")
            done.add(file)
        with zipfile.ZipFile(file) as z:
            blob = z.read(lib)
        require(sha(blob) == old["sha256"], "Library changed")
        key = elf(blob)
        binary = original = ""
        if key in records:
            binary, source, original = records[key]
            require("-" + original[:8] + "." in base, "auditwheel prefix mismatch")
        else:
            source = next((v for k, v in ARCHIVES.items() if base.startswith(k)), None)
            require(source in paths, "Missing source for " + base)
            if source.startswith("openssl"):
                require(b"OpenSSL 1.1.1w  11 Sep 2023" in blob, "OpenSSL version")
            if source.startswith("openblas"):
                require(b"OpenBLAS 0.3.23.dev" in blob, "BLAS version")
        rows.append(
            {
                "library": lib,
                "sha256": sha(blob),
                "build_id": key[0],
                "text_sha256": key[1],
                "binary_rpm": binary,
                "pre_repair_sha256": original,
                "source": source,
                "source_cached": source in paths,
            }
        )
    require(
        len(rows) == 11
        and len(records) == 5
        and sum(bool(r["binary_rpm"]) for r in rows) == 6,
        "Unexpected mapping",
    )
    return rows


def assemble(output, cache, local):
    output.mkdir(mode=0o700)
    notices = output / "notices"
    notices.mkdir()
    dest = output / "packages"
    dest.mkdir()
    paths = {}
    for row in read_csv(REVIEW / "sources.csv"):
        name = row["file"]
        require(
            re.fullmatch(r"[a-zA-Z0-9][A-Za-z0-9_.-]+", name)
            and name not in paths
            and row["source"].startswith("https://"),
            "Bad archive index",
        )
        path = dest / name
        if local:
            check(local / name, row)
            shutil.copyfile(local / name, path)
        else:
            download(path, row)
        check(path, row)
        paths[name] = path
    rows = match(paths, cache, packages(paths, notices))
    report = {
        "distribution_approved": False,
        "matches": rows,
        "missing_sources": sorted(
            {r["source"] for r in rows if not r["source_cached"]}
        ),
    }
    for name, content in (
        ("report.json", report),
        ("notices.json", {f.name: sha(f.read_bytes()) for f in notices.iterdir()}),
    ):
        (output / name).write_bytes(
            (json.dumps(content, sort_keys=True, indent=2) + "\n").encode()
        )
    print(
        len(rows),
        "library paths,",
        len(paths),
        "locked downloads,",
        len(list(notices.iterdir())),
        "notices and specs,",
        len(report["missing_sources"]),
        "pending source packages",
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("worker_cache", type=Path)
    p.add_argument("--from-cache", type=Path)
    args = p.parse_args()
    assemble(args.output, args.worker_cache, args.from_cache)
