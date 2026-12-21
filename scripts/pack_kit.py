"""Archive the exact sealed offline payload and verify each compressed member."""

import argparse
import gzip
import hashlib
import json
import os
import tarfile
import tempfile
from pathlib import Path

if __package__:
    from . import ops
else:
    import ops

PREFIX = "biztoolbox-oss/"
MANIFEST = "checksums.json"


def pack(kit, output, expected):
    ops.require(not output.exists(), "Archive already exists")
    allowed = set(ops.BUNDLE) | {MANIFEST}
    for p in kit.rglob("*"):
        name = p.relative_to(kit).as_posix()
        ops.require(
            not p.is_symlink()
            and (
                (name == "scripts" and p.is_dir()) or (name in allowed and p.is_file())
            ),
            "Unexpected file in sealed kit",
        )
    ops.verify(kit, ops.BUNDLE, expected)
    hashes = json.loads((kit / MANIFEST).read_bytes())
    hashes[MANIFEST] = expected
    with tempfile.TemporaryDirectory(dir=output.parent) as folder:
        temp = Path(folder) / "payload"
        with (
            temp.open("xb") as stream,
            gzip.GzipFile(
                filename="", mode="wb", fileobj=stream, compresslevel=1, mtime=0
            ) as compressed,
            tarfile.open(mode="w|", fileobj=compressed) as archive,
        ):
            for name in sorted(allowed):
                with (kit / name).open("rb") as source:
                    info = tarfile.TarInfo(PREFIX + name)
                    info.mode = 0o644
                    info.size = os.fstat(source.fileno()).st_size
                    archive.addfile(info, source)
        with tarfile.open(temp, "r:gz") as archive:
            for entry in archive:
                ops.require(
                    entry.isfile() and entry.name.startswith(PREFIX),
                    "Unexpected tar member",
                )
                with archive.extractfile(entry) as source:
                    actual = hashlib.file_digest(source, "sha256").hexdigest()
                ops.require(
                    actual == hashes.pop(entry.name[len(PREFIX) :], None),
                    "Archive verification failed",
                )
        ops.require(not hashes, "Incomplete archive")
        digest = ops.digest(temp)
        os.link(temp, output)
    return digest


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("kit", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--sha256", required=True)
    args = cli.parse_args()
    print(pack(args.kit, args.output, args.sha256), args.output.name)
