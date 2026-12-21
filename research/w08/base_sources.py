"""Verify the R7 base source supplement offline against signed historical indexes."""

import argparse
import csv
import gzip
import hashlib
import io
import json
import lzma
import re
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path

from research.w08 import companion

LOCK = companion.BASE / "round10/base-sources.csv"
DEB = "506b815cbb32d9b6066b4a2aa524071e071761e7e7f68c3ac74f3061ba852017"
KEYS = {
    "bookworm": (DEB, "4D64FEC119C2029067D6E791F8D2585B8783D481"),
    "bookworm-security": (DEB, "05AB90340C0C5E797F44A8C8254CF3B5AEC0A8F0"),
    "trixie": (DEB, "41587F7DB8C774BCCF131416762F67A0B2C39DE4"),
    "trixie-security": (DEB, "5E04A1E3223A19A20706E20F9904613D4CCE68C6"),
    "nginx": (
        "051325206ec7acfb7563a991b4baf4a50045a8c4142dfe583cef58d957c6cfd1",
        "8540A6F18833A80E9C1653A42FD21310B49F6B46",
    ),
    "pg": (
        "8ca1b2fb3a2533cc44b87ee146a03858f6e8ea31c1f165dfd38dc270c04ada0f",
        "B97B0AFCAA1A47F044F244A07FCC7D46ACCC4CF8",
    ),
}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def signature(folder, suite):
    key = folder / "issuer.gpg"
    release = folder / "InRelease"
    key_digest, primary = KEYS[suite]
    require(sha(key) == key_digest, "Unexpected R7 keyring")
    with tempfile.TemporaryDirectory() as home:
        out = subprocess.check_output(
            [
                "gpgv",
                "--homedir",
                home,
                "--keyring",
                key.resolve(),
                "--status-fd",
                "1",
                release,
            ],
            stderr=subprocess.PIPE,
            text=True,
            timeout=30,
        )
    valid = [
        line.split()
        for line in out.splitlines()
        if line.startswith("[GNUPG:] VALIDSIG ")
    ]
    require(any(line[-1] == primary for line in valid), "Wrong issuer")
    return {
        "primary": primary,
        "signers": [line[2] for line in valid],
        "release_sha256": sha(release),
        "keyring_sha256": key_digest,
    }


def field(text, name):
    values = re.findall("^" + re.escape(name) + r": (.+)$", text, re.MULTILINE)
    require(len(values) == 1, "Missing or duplicated " + name)
    return values[0]


def members(text):
    section = re.findall(
        r"^Checksums-Sha256:\s*\n((?: [^\n]+(?:\n|$))+)",
        text,
        re.MULTILINE | re.IGNORECASE,
    )
    require(len(section) == 1, "Missing SHA256 section")
    result = {}
    for line in section[0].splitlines():
        h, size, file = line.split()
        require(
            file not in result and re.fullmatch("[0-9a-f]{64}", h) and int(size) > 0,
            "Invalid member",
        )
        result[companion.safe(file)] = (h, int(size))
    return result


def check_dsc(data, key, items):
    require(
        (field(data, "Source"), field(data, "Version")) == key,
        "Wrong descriptor identity",
    )
    require(members(data) == items, "Incomplete source set " + key[0])


def match_index(folder, suite, wanted):
    info = signature(folder, suite)
    text = (folder / "InRelease").read_text(encoding="utf8")
    gz = suite in {"nginx", "pg"}
    name = "Sources.gz" if gz else "Sources.xz"
    path = folder / name
    rel = ("nginx" if suite == "nginx" else "main") + "/source/" + name
    values = re.findall(
        r"^ ([0-9a-f]{64})\s+(\d+) " + re.escape(rel) + "$", text, re.MULTILINE
    )
    info.update(date=field(text, "Date"), index_sha256=sha(path), groups=len(wanted))
    require(
        values == [(info["index_sha256"], str(path.stat().st_size))],
        "Changed source index",
    )
    prefix = {
        "nginx": "https://nginx.org/packages/debian",
        "pg": "https://apt.postgresql.org/pub/repos/apt",
    }.get(
        suite,
        "https://deb.debian.org/debian"
        + ("-security" if suite.endswith("-security") else ""),
    )
    entries = (gzip if gz else lzma).decompress(path.read_bytes()).decode()
    found = set()
    names = {k[0] for k in wanted}
    for block in entries.split("\n\n"):
        package = block.partition("Package: ")[2].partition("\n")[0]
        if package not in names:
            continue
        k = (package, field(block, "Version"))
        if k not in wanted:
            continue
        base = prefix + "/" + field(block, "Directory") + "/"
        actual = {base + file: record for file, record in members(block).items()}
        require(actual == wanted[k] and k not in found, "Source mismatch " + package)
        found.add(k)
    require(found == wanted.keys(), "Missing source version " + suite)
    return info, ["issuer.gpg", "InRelease", name]


def plan():
    expected = {
        (r["source"], r["version"])
        for r in companion.rows("round9/system-coverage.csv")
        if r["cache"] == "missing"
    }
    groups = {suite: defaultdict(dict) for suite in KEYS}
    with LOCK.open(encoding="utf8") as f:
        for r in csv.DictReader(f):
            key = (r["name"], r["version"])
            target = groups[r["suite"]][key]
            require(
                r["source"] not in target and re.fullmatch("[a-f0-9]{64}", r["sha256"]),
                "Invalid source record",
            )
            target[r["source"]] = (r["sha256"], int(r["bytes"]))
    keys = [key for records in groups.values() for key in records]
    require(
        set(keys) == expected and len(keys) == len(expected) == 204, "Coverage mismatch"
    )
    return groups


def directories(groups):
    return {
        key: f"sources/{i:03d}"
        for i, key in enumerate(
            (key for records in groups.values() for key in sorted(records)), 1
        )
    }


def coverage():
    locations = directories(plan())
    original, _ = companion.coverage()
    require(
        original
        == (companion.BASE / "round9/system-coverage.csv")
        .read_bytes()
        .replace(b"\r\n", b"\n"),
        "System inventory changed",
    )
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(
        ["source", "version", "services", "package_rows", "archive", "directory"]
    )
    for r in csv.DictReader(io.StringIO(original.decode())):
        key = r["source"], r["version"]
        if r["cache"] == "present":
            location = "r7-review.tar", "sources/debian"
        else:
            location = "r7-base-sources.tar", locations[key]
        writer.writerow([*key, r["services"], r["package_rows"], *location])
    return out.getvalue().encode()


def inspect(proof, blobs):
    groups = plan()
    locations = directories(groups)
    files = {"base-sources.csv": LOCK.read_bytes().replace(b"\r\n", b"\n")}
    indexes = {}
    unique = {}
    count = 0
    for suite, records in groups.items():
        folder = proof / suite
        info, names = match_index(folder, suite, records)
        indexes[suite] = info
        for n in names:
            files["proof/" + suite + "/" + n] = (folder / n, sha(folder / n))
        for key, items in sorted(records.items()):
            count += 1
            descriptor = None
            other = {}
            for url, (h, size) in items.items():
                name = companion.safe(url.split("/")[-1])
                path = blobs / h
                if name.endswith(".dsc"):
                    require(descriptor is None, "Repeated descriptor")
                    descriptor = path
                else:
                    require(name not in other, "Duplicate filename")
                    other[name] = (h, size)
                if h not in unique:
                    require(
                        not path.is_symlink()
                        and path.is_file()
                        and path.stat().st_size == size
                        and sha(path) == h,
                        "Bad or missing blob " + name,
                    )
                    unique[h] = size
                require(unique[h] == size, "Conflicting sizes")
                files[locations[key] + "/" + name] = (path, h)
            require(descriptor and other, "Missing descriptor or files")
            check_dsc(descriptor.read_text(encoding="utf8"), key, other)
    return files, {
        "signed_indexes": indexes,
        "groups": count,
        "references": sum(len(s) for r in groups.values() for s in r.values()),
        "unique_files": len(unique),
        "unique_bytes": sum(unique.values()),
        "distribution_approved": False,
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("proof", type=Path)
    cli.add_argument("blobs", type=Path)
    cli.add_argument(
        "--out", type=Path, help="New output directory for the review archive"
    )
    args = cli.parse_args()
    files, report = inspect(args.proof, args.blobs)
    if args.out:
        args.out.mkdir(mode=0o700)
        archive = args.out / "r7-base-sources.tar"
        files["report.json"] = companion.encoded(report)
        files["README.txt"] = (
            b"Internal review only. Matches source versions, not binary builds. Do not execute archives. See base-sources.csv and proof/.\n"
        )
        sums = companion.write(archive, files)
        stamp = sha(archive)
        require(companion.check(archive, stamp) == sums, "Archive mismatch")
        report.update(archive_sha256=stamp, archive_bytes=archive.stat().st_size)
        (args.out / "system-coverage.csv").write_bytes(coverage())
        (args.out / "report.json").write_bytes(companion.encoded(report))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
