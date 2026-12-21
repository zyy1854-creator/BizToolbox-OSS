"""Offline regressions for the R7 system source inventory and isolated ABI tests."""

import gzip
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from research.w08 import base_sources as base
from research.w08 import companion, packaging_review
from research.w08.release_notices import read


class SourceReview(unittest.TestCase):
    def test_complete_locations(self):
        table = companion.rows("round10/system-coverage.csv")
        self.assertEqual(
            base.coverage(),
            base.LOCK.with_name("system-coverage.csv")
            .read_bytes()
            .replace(b"\r\n", b"\n"),
        )
        self.assertEqual(len(table), 300)
        counts = Counter()
        for row in table:
            counts[row["archive"]] += int(row["package_rows"])
        self.assertEqual(counts, {"r7-review.tar": 169, "r7-base-sources.tar": 485})
        self.assertEqual(
            {r["directory"] for r in table if r["archive"] == "r7-base-sources.tar"},
            {f"sources/{i:03d}" for i in range(1, 205)},
        )

    def test_sources_have_descriptor_and_signed_index(self):
        report = read("round10/sources.json")
        groups = base.plan()
        self.assertFalse(report["distribution_approved"])
        self.assertEqual(report["groups"], 204)
        self.assertEqual(set(report["signed_indexes"]), set(groups))
        sizes = {}
        total = 0
        for suite, entries in groups.items():
            proof = report["signed_indexes"][suite]
            self.assertEqual(proof["groups"], len(entries))
            self.assertEqual(
                (proof["keyring_sha256"], proof["primary"]), base.KEYS[suite]
            )
            for items in entries.values():
                self.assertEqual(sum(url.endswith(".dsc") for url in items), 1)
                self.assertGreater(len(items), 1)
                for sha, size in items.values():
                    total += 1
                    self.assertEqual(sizes.setdefault(sha, size), size)
        self.assertEqual(
            (total, len(sizes), sum(sizes.values())),
            (report["references"], report["unique_files"], report["unique_bytes"]),
        )

    def test_packaging_review_covers_all_new_versions(self):
        rows = companion.rows("round10/packaging.csv")
        self.assertEqual(len(rows), 204)
        self.assertEqual(
            {(r["source"], r["version"]) for r in rows},
            set(base.directories(base.plan())),
        )
        self.assertEqual(sum(int(r["matched_rows"]) for r in rows), 485)
        self.assertEqual(
            sum(int(r["matched_rows"]) for r in rows if r["generated_from"]), 5
        )
        self.assertEqual(sum(int(r["patch_series_entries"]) for r in rows), 1751)
        for r in rows:
            self.assertEqual(r["unmatched_rows"], "0")
            self.assertRegex(r["rules_sha256"], "^[0-9a-f]{64}$")

    def test_diff_only_accepts_complete_additions(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "sample.diff.gz"
            data = b"+++ pkg/debian/rules\n@@ -0,0 +1,2 @@\n+one\n+two\n"
            path.write_bytes(gzip.compress(data))
            self.assertEqual(
                packaging_review.metadata(path, path.name), {"rules": b"one\ntwo\n"}
            )
            path.write_bytes(gzip.compress(data[:-5]))
            with self.assertRaisesRegex(ValueError, "Partial diff"):
                packaging_review.metadata(path, path.name)

    def test_reject_incomplete_or_conflicting_descriptor(self):
        h = "a" * 64
        key = ("pkg", "1:2-3")
        header = "Source: pkg\nVersion: 1:2-3\nChecksums-Sha256:\n"
        line = f" {h} 10 pkg.tar.gz\n"
        items = {"pkg.tar.gz": (h, 10)}
        base.check_dsc(header + line, key, items)
        for bad in (
            header,
            header + line + line,
            header + line.replace("10 ", "11 "),
            header + line.replace("pkg.tar.gz", "../pkg.tar.gz"),
            header.replace("1:2-3", "2-3") + line,
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                base.check_dsc(bad, key, items)

    def test_reject_changed_issuer_before_invoking_gpg(self):
        with (
            tempfile.TemporaryDirectory() as temp,
            patch("subprocess.check_output") as gpg,
        ):
            folder = Path(temp)
            (folder / "issuer.gpg").write_bytes(b"other key")
            with self.assertRaisesRegex(ValueError, "keyring"):
                base.signature(folder, "nginx")
            gpg.assert_not_called()

    def test_missing_group_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            reduced = Path(temp) / "incomplete.csv"
            lines = base.LOCK.read_text(encoding="utf8").splitlines()
            reduced.write_text(
                "\n".join(x for x in lines if not x.startswith("abseil,")),
                encoding="utf8",
            )
            with (
                patch.object(base, "LOCK", reduced),
                self.assertRaisesRegex(ValueError, "Coverage"),
            ):
                base.plan()


class NativeReview(unittest.TestCase):
    def test_distinct_replacements_and_rollback(self):
        grouped, trials = read("round10/replacement.json"), read("round10/abi.json")
        original = read("engines/materials.json")["native_libraries"]
        for report in (grouped, trials):
            self.assertTrue(report["restored"])
            self.assertFalse(report["distribution_approved"])
        self.assertTrue(grouped["all_mapping_checks"])
        group, single = grouped["libraries"], trials["libraries"]
        self.assertEqual((len(group), len(single)), (8, 27))
        self.assertEqual((trials["tested"], trials["passed"]), (27, 27))
        self.assertFalse(group.keys() & single.keys())
        self.assertEqual(group.keys() | single.keys(), original.keys())
        for name, info in group.items():
            self.assertEqual(info["original"], original[name])
            self.assertNotEqual(info["rebuilt"], original[name])
        for name, attempts in single.items():
            self.assertIsNone(attempts[-1]["error"], name)
            for attempt in attempts:
                self.assertNotEqual(attempt["sha256"], original[name])
                self.assertRegex(attempt["sha256"], "^[0-9a-f]{64}$")
        self.assertEqual(
            {a["alias"] for v in single.values() for a in v if "alias" in a},
            {"libcrypto.so.1.1", "libjpeg.so.62"},
        )
