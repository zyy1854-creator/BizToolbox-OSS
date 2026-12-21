"""Compare Debian packaging metadata with actual R7 copyright files without executing it."""

import csv
import gzip
import hashlib
import io
import re
import tarfile
from collections import defaultdict
from pathlib import Path

from research.w08 import base_sources as base
from research.w08 import companion


def digest(data):
    return hashlib.sha256(data).hexdigest()


def metadata(path, filename):
    files = {}
    if filename.endswith(".diff.gz"):
        # Only whole-file additions can be read without applying an upstream diff.
        lines = gzip.decompress(path.read_bytes()).splitlines(keepends=True)
        for i, line in enumerate(lines[:-1]):
            name = re.fullmatch(rb"\+\+\+ [^/]+/debian/(\S+)\s*", line)
            if not name:
                continue
            hunk = re.fullmatch(rb"@@ -0,0 \+1,(\d+) @@\s*", lines[i + 1])
            if not hunk:
                continue
            n = int(hunk[1])
            body = lines[i + 2 : i + 2 + n]
            base.require(
                len(body) == n and all(s.startswith(b"+") for s in body), "Partial diff"
            )
            files[name[1].decode()] = b"".join(s[1:] for s in body)
    else:
        with tarfile.open(path) as tar:
            for member in tar:
                name = re.fullmatch(r"(?:[^/]+/)?debian/(.+)", member.name)
                if not name or not member.isfile():
                    continue
                key = name[1]
                if key.startswith("patches/") and key != "patches/series":
                    files[key] = b""
                elif key in ("rules", "patches/series") or "copyright" in key:
                    base.require(
                        member.size < 16 * 1024 * 1024 and key not in files,
                        "Unexpected metadata",
                    )
                    files[key] = tar.extractfile(member).read()
    return files


def generated_notice(files, items, blobs):
    # Reproduce only the two observed concatenations. Never execute debian/rules.
    rules = files["rules"]
    if b"cat debian/copyright.in LICENSING > debian/copyright" in rules:
        template, upstream = "copyright.in", "LICENSING"
    elif (
        b"override_dh_installdocs: debian/copyright.debian COPYING" in rules
        and b"cat $+ > debian/copyright" in rules
    ):
        template, upstream = "copyright.debian", "COPYING"
    else:
        return "", None
    (h,) = [h for url, (h, _) in items.items() if ".orig.tar." in url]
    path = blobs / h
    base.require(base.sha(path) == h, "Unexpected upstream archive")
    with tarfile.open(path) as tar:
        (entry,) = [
            m for m in tar if m.isfile() and re.fullmatch("[^/]+/" + upstream, m.name)
        ]
        base.require(entry.size < 1024 * 1024, "Unexpected notice size")
        full = files[template] + tar.extractfile(entry).read()
    return template + "+" + upstream, digest(full)


def inventory(blobs):
    data = io.StringIO()
    out = csv.writer(data, lineterminator="\n")
    out.writerow(
        [
            "source",
            "version",
            "packaging",
            "rules_sha256",
            "patch_series_entries",
            "copyright_files",
            "generated_from",
            "matched_rows",
            "unmatched_rows",
            "review_packages",
        ]
    )
    installed = defaultdict(list)
    for row in companion.rows("distribution/system.csv"):
        installed[row["source"], row["source_version"]].append(row)
    for suite in base.plan().values():
        for key, items in sorted(suite.items()):
            (record,) = [
                (u.split("/")[-1], h)
                for u, (h, _) in items.items()
                if ".orig" not in u.split("/")[-1] and not u.endswith(".dsc")
            ]
            filename, h = record
            path = blobs / h
            base.require(base.sha(path) == h, "Bad packaging hash")
            files = metadata(path, filename)
            series = [
                line
                for line in files.get("patches/series", b"").splitlines()
                if line.strip() and not line.lstrip().startswith(b"#")
            ]
            copyrights = {k: digest(v) for k, v in files.items() if "copyright" in k}
            for line in series:
                patch = line.split()[0].decode().removeprefix("./")
                base.require(
                    "patches/" + patch in files,
                    "Missing patch " + filename + " " + patch,
                )
            recipe, result = generated_notice(files, items, blobs)
            matches = set(copyrights.values())
            if result:
                matches.add(result)
            review = [
                r["package"]
                for r in installed[key]
                if r["copyright_sha256"] not in matches
            ]
            out.writerow(
                [
                    *key,
                    filename,
                    digest(files["rules"]) if "rules" in files else "",
                    len(series),
                    " ".join(sorted(copyrights)),
                    recipe,
                    len(installed[key]) - len(review),
                    len(review),
                    " ".join(sorted(set(review))),
                ]
            )
    return data.getvalue().encode()


if __name__ == "__main__":
    import argparse
    import sys

    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("blobs", type=Path)
    sys.stdout.buffer.write(inventory(cli.parse_args().blobs))
