"""Recover byte-identical notice texts from the audited offline Worker archive."""

import argparse
import csv
import hashlib
import json
import re
import tarfile
from pathlib import Path

AUDIT = Path(__file__).resolve().parents[2] / "docs/w08/engines"


def references(materials):
    for name, info in materials["packages"].items():
        yield ("deb", name, info["version"], info["copyright"], info["sha256"])
    for name, info in materials["wheels"].items():
        for path, sha in info["notices"].items():
            yield ("wheel", name, info["version"], path, sha)
    for name, sha in materials["common_licenses"].items():
        yield ("common", name, "", "/usr/share/common-licenses/" + name, sha)


def texts(archive, image, required):
    # Reassemble the previously observed bytes by digest. No archive paths or
    # links are extracted. This is not a substitute for probing a running image.
    with tarfile.open(archive) as tar:
        for item in json.load(tar.extractfile("manifest.json")):
            config = tar.extractfile(item["Config"]).read()
            if "sha256:" + hashlib.sha256(config).hexdigest() == image:
                break
        else:
            raise ValueError("Audited Worker image missing")
        for layer in item["Layers"]:
            with tarfile.open(fileobj=tar.extractfile(layer), mode="r|*") as files:
                for member in files:
                    if not member.isfile() or member.size > 16 * 1024**2:
                        continue
                    if not re.search(
                        "licen|copying|copyright|notice", member.name, re.IGNORECASE
                    ):
                        continue
                    content = files.extractfile(member).read()
                    sha = hashlib.sha256(content).hexdigest()
                    if sha in required:
                        required.remove(sha)
                        yield sha, content
                        if not required:
                            return
    if required:
        raise ValueError("Missing text digests: " + str(sorted(required)))


def collect(archive, output):
    image = json.loads((AUDIT / "variants.json").read_bytes())["11"]["image"]
    entries = sorted(references(json.loads((AUDIT / "materials.json").read_bytes())))
    required = {row[-1] for row in entries}
    count = len(required)
    if not count:
        raise ValueError("Empty notice inventory")
    output.mkdir(mode=0o700)
    for sha, content in texts(archive, image, required):
        with (output / (sha + ".txt")).open("xb") as stream:
            stream.write(content)
    with (output / "index.csv").open("x", newline="", encoding="utf8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["type", "package", "version", "path", "sha256"])
        writer.writerows(entries)
    print(image, len(entries), "references,", count, "unique files verified")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "archive", type=Path, help="Verified images.tar from the combined W08 kit"
    )
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    collect(args.archive, args.output)
