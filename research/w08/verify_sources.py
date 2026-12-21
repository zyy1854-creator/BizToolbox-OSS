"""Verify both R7 review archives offline using the trusted checkout and gpgv."""

import argparse
import hashlib
import json
import shutil
import tarfile
import tempfile
from pathlib import Path

from research.w08 import base_sources as base
from research.w08 import companion, packaging_review
from research.w08.base_sources import require


def verify(review, supplement):
    previous = json.loads((companion.BASE / "round9/report.json").read_bytes())
    current = json.loads((companion.BASE / "round10/sources.json").read_bytes())
    index = companion.check(review, previous["archive_sha256"])
    for row in companion.rows("distribution/system.csv"):
        sha = row["copyright_sha256"]
        require(index.get(f"notices/{sha}.txt") == sha, "Missing installed copyright")
    for row in companion.rows("engines/sources.csv"):
        name = "sources/debian/" + companion.safe(row["source"].split("/")[-1])
        require(index.get(name) == row["sha256"], "Missing or altered source " + name)
    require(
        base.coverage()
        == (companion.BASE / "round10/system-coverage.csv")
        .read_bytes()
        .replace(b"\r\n", b"\n"),
        "Location mismatch",
    )
    manifest = companion.check(supplement, current.pop("archive_sha256"))
    require(supplement.stat().st_size == current.pop("archive_bytes"), "Size mismatch")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        # Never unpack a nested source archive or use archive paths as destinations.
        with tarfile.open(supplement, "r:") as tar:
            for suite in base.KEYS:
                folder = root / "proof" / suite
                folder.mkdir(parents=True)
                suffix = "gz" if suite in {"pg", "nginx"} else "xz"
                for name in ("issuer.gpg", "InRelease", "Sources." + suffix):
                    with tar.extractfile(f"proof/{suite}/{name}") as f:
                        (folder / name).write_bytes(f.read())
            for path, sha in manifest.items():
                if not path.startswith("sources/") or (root / sha).exists():
                    continue
                with tar.extractfile(path) as f, (root / sha).open("xb") as dest:
                    shutil.copyfileobj(f, dest)
        files, report = base.inspect(root / "proof", root)
        require(report == current, "Review metadata mismatch")
        require(
            packaging_review.inventory(root)
            == (companion.BASE / "round10/packaging.csv")
            .read_bytes()
            .replace(b"\r\n", b"\n"),
            "Copyright or packaging metadata mismatch",
        )
        for name, entry in files.items():
            expected = (
                hashlib.sha256(entry).hexdigest()
                if isinstance(entry, bytes)
                else entry[1]
            )
            require(manifest.get(name) == expected, "Incorrect archive path " + name)
    print(
        "Verified",
        previous["cached_versions"] + report["groups"],
        "system source versions",
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("review", type=Path)
    cli.add_argument("supplement", type=Path)
    args = cli.parse_args()
    verify(args.review, args.supplement)
