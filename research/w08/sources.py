"""Map locked Office binaries to source archive hashes from verified Debian indices."""

import argparse
import csv
import hashlib
import lzma
import re
import time
from concurrent.futures import ThreadPoolExecutor
from http.client import IncompleteRead
from pathlib import Path
from urllib.request import urlopen

LOCK = Path(__file__).resolve().parents[2] / "backend/worker-linux-amd64.csv"


def sources(indices):
    with LOCK.open(encoding="utf8") as stream:
        needed = {
            (
                row["source"].split(" ")[0],
                row["source"].partition(" (")[2].rstrip(")") or row["version"],
            )
            for row in csv.DictReader(stream)
            if row["file"].endswith(".deb")
        }
    rows = []
    for index in sorted(indices.glob("*/Sources.xz")):
        release = (index.parent / "InRelease").read_text()
        checksum = re.search(
            r"^ ([a-f0-9]{64})\s+\d+ main/source/Sources.xz$", release, re.MULTILINE
        )
        if (
            not checksum
            or hashlib.sha256(index.read_bytes()).hexdigest() != checksum[1]
        ):
            raise ValueError(index)
        root = "https://deb.debian.org/debian"
        if index.parent.name.endswith("-security"):
            root += "-security"
        for entry in lzma.decompress(index.read_bytes()).decode().split("\n\n"):
            name = entry.partition("Package: ")[2].partition("\n")[0]
            version = entry.partition("\nVersion: ")[2].partition("\n")[0]
            if (name, version) not in needed:
                continue
            directory = entry.split("\nDirectory: ")[1].splitlines()[0]
            files = re.findall(
                r"^ ([a-f0-9]{64}) (\d+) (\S+)$",
                entry.partition("\nChecksums-Sha256:")[2],
                re.MULTILINE,
            )
            if not files:
                raise ValueError(name)
            for sha, size, file in files:
                rows.append(
                    [
                        name,
                        version,
                        index.parent.name,
                        sha,
                        size,
                        f"{root}/{directory}/{file}",
                    ]
                )
            needed.remove((name, version))
    if needed:
        raise ValueError(sorted(needed))
    return sorted(rows)


def verify_descriptors(rows):
    def verify(row):
        for attempt in range(3):
            try:
                with urlopen(row[5], timeout=30) as stream:
                    data = stream.read()
                break
            except (OSError, IncompleteRead) as error:
                if attempt == 2:
                    raise RuntimeError(f"Cannot read {row[5]}") from error
                time.sleep(2**attempt)
        if len(data) != int(row[4]) or hashlib.sha256(data).hexdigest() != row[3]:
            raise ValueError(row[5])
        references = set(
            re.findall(r"^ ([0-9a-f]{64}) +(\d+) +(\S+)$", data.decode(), re.MULTILINE)
        )
        for linked in rows:
            if (
                linked[:2] == row[:2]
                and linked != row
                and (linked[3], linked[4], linked[5].rsplit("/", 1)[1])
                not in references
            ):
                raise ValueError(linked[5])

    descriptors = [r for r in rows if r[5].endswith(".dsc")]
    if {tuple(r[:2]) for r in rows} != {tuple(r[:2]) for r in descriptors}:
        raise ValueError("Missing source descriptor")
    with ThreadPoolExecutor(5) as pool:
        list(pool.map(verify, descriptors))
    print(len(descriptors), "Debian source descriptors verified")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--verify-descriptors",
        action="store_true",
        help="Download .dsc files and check their source references",
    )
    parser.add_argument(
        "indices",
        type=Path,
        help="One folder per suite containing the APT-authenticated InRelease and matching Sources.xz",
    )
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    data = sources(args.indices)
    if args.verify_descriptors:
        verify_descriptors(data)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", newline="", encoding="utf8") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["name", "version", "suite", "sha256", "bytes", "source"])
        writer.writerows(data)
    print(len({tuple(r[:2]) for r in data}), "source packages,", len(data), "files")
