import json
import unittest

from research.w08 import provenance as evidence


class ProvenanceTests(unittest.TestCase):
    def test_coverage(self):
        initial = evidence.read_csv(evidence.AUDIT / "distribution/libraries.csv")
        downloads = {
            row["file"] for row in evidence.read_csv(evidence.REVIEW / "sources.csv")
        }
        report = json.loads((evidence.REVIEW / "report.json").read_bytes())
        self.assertFalse(report["distribution_approved"])
        rows = report["matches"]
        by_name = {row["library"]: row for row in rows}
        self.assertEqual(len(rows), len(by_name))
        expected = {
            old["library"]: old["sha256"]
            for old in initial
            if old["upstream_candidate"] == "unresolved"
            or "/liblcms2-" in old["library"]
        }
        self.assertEqual(expected, {r["library"]: r["sha256"] for r in rows})
        missing = {r["source"] for r in rows} - downloads
        self.assertFalse(missing)
        self.assertEqual(sorted(missing), report["missing_sources"])
        for r in rows:
            self.assertEqual(r["source_cached"], r["source"] in downloads)
            self.assertRegex(r["build_id"], "^[a-f0-9]{40}$")
            self.assertRegex(r["text_sha256"], "^[a-f0-9]{64}$")
            if r["binary_rpm"]:
                self.assertIn(r["binary_rpm"], downloads)
                self.assertIn("-" + r["pre_repair_sha256"][:8] + ".", r["library"])
        self.assertEqual(sum(bool(r["binary_rpm"]) for r in rows), 6)
        self.assertEqual(len({r["binary_rpm"] for r in rows if r["binary_rpm"]}), 5)

    def test_reject_non_elf(self):
        with self.assertRaisesRegex(ValueError, "ELF"):
            evidence.elf(b"not-an-elf")
