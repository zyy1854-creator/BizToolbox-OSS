"""Cross-check reviewed records with locked inputs. No network required."""

import csv
import json
import unittest

from research.w08 import distribution, source_cache, sources


def read(path):
    with path.open(encoding="utf8") as stream:
        return list(csv.DictReader(stream))


class MaterialTest(unittest.TestCase):
    def test_system_review(self):
        root = distribution.AUDIT.parent / "distribution"
        reviewed = {
            (name, r["copyright_sha256"])
            for r in read(root / "system-review.csv")
            for name in r["packages"].split()
            if r["lines"] and r["observations"]
        }
        packages = read(root / "system.csv")
        self.assertEqual(
            reviewed,
            {
                (r["package"], r["copyright_sha256"])
                for r in packages
                if r["initial"] == "NOASSERTION"
            },
        )
        actual = json.loads((root / "evidence.json").read_bytes())
        self.assertEqual(actual["records"], len(packages))
        self.assertEqual(actual["web_empty"], [])
        office = {(r["name"], r["version"]) for r in read(source_cache.INDEX)}
        for row in packages:
            if row["initial"] == "UNMATCHED":
                self.assertIn((row["source"], row["source_version"]), office)

    def test_additional_sources(self):
        expected = {
            row["package"]: row["version"]
            for row in read(sources.LOCK)
            if row["file"].endswith(".whl")
        }
        rows = read(source_cache.PYTHON_INDEX)
        self.assertEqual(
            {r["name"] for r in rows},
            {
                "certifi",
                "numpy",
                "opencv-python-headless",
                "pillow",
                "shapely",
                "tqdm",
                "xlwt",
            },
        )
        for row in rows:
            self.assertEqual(expected[row["name"]], row["version"])
            self.assertRegex(row["sha256"], r"^[0-9a-f]{64}$")
