"""R7 publication review tests use committed evidence and synthetic file tables."""

import unittest
from collections import Counter
from pathlib import Path

from research.w08 import companion, publication
from research.w08 import release_extras as extras
from research.w08 import source_preflight as tree
from research.w08.release_notices import BASE, digest, read

ROOT = BASE.parents[1]


class NoticeEvidence(unittest.TestCase):
    def test_report_matches_inputs_and_exclusions(self):
        report = read("round11/report.json")
        self.assertFalse(report["distribution_approved"])
        self.assertEqual(
            report["manifest_sha256"], read("candidate/report.json")["manifest_sha256"]
        )
        self.assertEqual(set(report["excluded_non_notices"]), publication.EXCLUDED)
        self.assertEqual(sum(report["references"].values()), 888)
        self.assertEqual(report["unique_installed_texts"], 382)
        self.assertEqual(report["comparison"]["api"], report["comparison"]["worker"])
        self.assertEqual(report["comparison"]["api"]["sha256"], extras.PIP_SHA)
        self.assertEqual(len(report["comparison"]["api"]["pins"]), 18)
        self.assertEqual(report["comparison"]["api"]["notices"], 21)
        self.assertEqual(len(companion.rows("round11/python.csv")), 59)
        self.assertEqual(
            digest((ROOT / "docs/release/Apache-2.0.txt").read_bytes()),
            read("engines/materials.json")["common_licenses"]["Apache-2.0"],
        )

    def test_merged_native_provenance(self):
        rows = publication.native_rows()
        self.assertEqual(rows, companion.rows("round11/native.csv"))
        self.assertEqual(Counter(r["trial"] for r in rows), {"group": 8, "single": 27})
        self.assertEqual(sum(r["evidence"] == "rpm_payload_match" for r in rows), 6)
        self.assertTrue(all(r["build_equivalence"] == "unverified" for r in rows))
        self.assertIn("littlecms-lcms2.19.1.tar.gz", {r["candidate"] for r in rows})

    def test_client_trace_and_credits(self):
        web = read("round11/report.json")["comparison"]["web"]
        data = (BASE / "round11/third-party-licenses.txt").read_bytes()
        self.assertEqual(digest(data), extras.WEB_SHA)
        self.assertEqual(web["notices_sha256"], extras.WEB_SHA)
        self.assertEqual(data.decode().count(extras.CREDIT), 1)
        self.assertIn(b"You and Vue contributors", data)
        self.assertIn(b"2025 Eduardo San Martin Morote", data)
        modules = read("round11/modules.json")
        self.assertEqual(len(set(modules)), web["rendered_modules"])
        self.assertEqual(sum("/dingtalk-javascript-env/" in m for m in modules), 4)
        self.assertTrue(
            all(
                s.startswith(("client/", "worker/")) and ".." not in Path(s).parts
                for s in modules
            )
        )
        self.assertNotIn("lodash-unified", web["module_packages"])
        self.assertEqual(set(web["module_packages"]) | {"vue"}, set(web["notices"]))

    def test_vendor_changes_and_missing_attributions_fail(self):
        pins = read("round11/report.json")["comparison"]["api"]["pins"]
        versions = "".join(f"{k}=={v}\n" for k, v in pins.items()).encode()
        body = {"vendor.txt": versions, "empty": b"", "a.py": b"ok"}
        fs = {extras.VENDOR + k: v for k, v in body.items()}
        expected = {k: digest(v) for k, v in body.items()}
        credits = {
            ("pkg_resources" if k == "setuptools" else k.lower().replace("-", "_"))
            + "/LICENSE": b"terms"
            for k in pins
        }
        extras.check_pip(fs, expected, credits)
        with self.assertRaisesRegex(ValueError, "attribution"):
            extras.check_pip(fs, expected, {})
        fs[extras.VENDOR + "a.py"] = b"wrong"
        with self.assertRaisesRegex(ValueError, "mismatch"):
            extras.check_pip(fs, expected, credits)

    def test_binary_and_empty_notices_rejected(self):
        for data in (b"", b"header\0data"):
            with self.assertRaises(ValueError):
                publication.text_body("LICENSE", data)


class SourceRelease(unittest.TestCase):
    def test_preflight_is_never_approval(self):
        paths = tree.REQUIRED | {"docs/guide.md"}
        result = tree.check(paths, paths, set())
        self.assertTrue(result["tree_ready"])
        self.assertFalse(result["distribution_approved"])
        self.assertFalse(tree.check(paths, paths, {"README.md"})["tree_ready"])
        self.assertFalse(
            tree.check(paths, paths | {"frontend/src/new.js"}, set())["tree_ready"]
        )
        self.assertFalse(
            tree.check(paths - {"LICENSE"}, paths - {"LICENSE"}, set())["tree_ready"]
        )

    def test_restricted_paths(self):
        for name in (
            "backend/.env",
            "sub/.env.live",
            "x/DB.DUMP",
            "ops/images.tar",
            "x/.local/cache",
            "backend/a.pem",
            "frontend/node_modules/pkg/LICENSE",
        ):
            with self.subTest(name=name):
                names = tree.REQUIRED | {name}
                report = tree.check(names, names, set())
                self.assertEqual(report["restricted_paths"], [name])
                self.assertFalse(report["tree_ready"])
        self.assertFalse(tree.restricted(".env.example"))
