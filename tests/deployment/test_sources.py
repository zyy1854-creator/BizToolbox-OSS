"""Source inventory tests with no live network."""

import csv
import hashlib
import json
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from research.w08 import notices, source_cache, sources

URL = "https://deb.debian.org/debian/pool/main/d/demo/"


def response(data, partial=None):
    stream = BytesIO(data)
    stream.status = 206 if partial else 200
    stream.headers = {"Content-Range": partial}
    return stream


def record(name, data):
    return (
        f"demo,1,bookworm,{hashlib.sha256(data).hexdigest()},{len(data)},{URL}{name}\n"
    )


class SourceCacheTest(unittest.TestCase):
    def test_source_coverage(self):
        with sources.LOCK.open(encoding="utf8") as stream:
            expected = {
                (
                    row["source"].split(" ")[0],
                    row["source"].partition(" (")[2].rstrip(")") or row["version"],
                )
                for row in csv.DictReader(stream)
                if row["file"].endswith(".deb")
            }
        with source_cache.INDEX.open(encoding="utf8") as stream:
            records = list(csv.DictReader(stream))
        descriptors = [
            (row["name"], row["version"])
            for row in records
            if row["source"].endswith(".dsc")
        ]
        self.assertEqual(len(descriptors), len(expected))
        self.assertEqual(set(descriptors), expected)
        self.assertEqual({(row["name"], row["version"]) for row in records}, expected)

    def test_review_coverage(self):
        materials = json.loads((notices.AUDIT / "materials.json").read_bytes())
        remaining = {
            name: row["sha256"]
            for name, row in materials["packages"].items()
            if not row["license_headers"]
        }
        with (notices.AUDIT / "copyright-review.csv").open(encoding="utf8") as stream:
            for row in csv.DictReader(stream):
                self.assertTrue(row["lines"] and row["observations"])
                for name in row["packages"].split():
                    self.assertEqual(remaining.pop(name), row["sha256"])
        self.assertFalse(remaining)

    @patch.object(source_cache.time, "sleep")
    def test_resume(self, _sleep):
        for rest in (response(b"cd", "bytes 2-3/4"), response(b"abcd")):
            with patch.object(
                source_cache, "urlopen", side_effect=[response(b"ab"), rest]
            ) as request:
                out = BytesIO()
                source_cache.transfer(out, URL, 4)
                self.assertEqual(
                    request.call_args.args[0].get_header("Range"), "bytes=2-"
                )
                self.assertEqual(out.getvalue(), b"abcd")
        with (
            patch.object(
                source_cache, "urlopen", return_value=response(b"bad", "bytes 1-3/4")
            ),
            self.assertRaisesRegex(ValueError, "Unexpected range"),
        ):
            source_cache.transfer(BytesIO(), URL, 4)

    @patch.object(
        source_cache, "urlopen", side_effect=AssertionError("Unexpected network")
    )
    def test_offline(self, _network):
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            index = work / "index.csv"
            cache = work / "cache"
            cache.mkdir()
            archive = cache / "demo.tar.gz"
            content = b"demo"
            archive.write_bytes(content)
            sha = hashlib.sha256(content).hexdigest()
            dsc = cache / "demo.dsc"

            def inventory(version="1", extra=""):
                data = f"Source: demo\nVersion: {version}\nChecksums-Sha256:\n {sha} 4 demo.tar.gz\n{extra}".encode()
                dsc.write_bytes(data)
                index.write_text(
                    "name,version,suite,sha256,bytes,source\n"
                    + record(archive.name, content)
                    + record(dsc.name, data)
                )

            inventory()
            source_cache.prepare(cache, index=index)
            inventory(version="2")
            with self.assertRaisesRegex(ValueError, "identity"):
                source_cache.prepare(cache, index=index)
            inventory(extra=f" {sha} 4 omitted.tar.gz\n")
            with self.assertRaisesRegex(ValueError, "set mismatch"):
                source_cache.prepare(cache, index=index)
            inventory()
            archive.write_bytes(b"oops")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                source_cache.prepare(cache, index=index)
            archive.unlink()
            with self.assertRaises(FileNotFoundError):
                source_cache.prepare(cache, index=index)
