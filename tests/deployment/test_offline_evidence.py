import csv
import json
import unittest
from pathlib import Path

from acceptance import NOTICES
from evidence import compare
from research.w08 import rpm_signatures

ROOT = Path(__file__).resolve().parents[2]
RECORDS = ROOT / "docs/w08/round8"


def record(name):
    return json.loads((RECORDS / name).read_bytes())


class OfflineEvidence(unittest.TestCase):
    def test_deployment_scope(self):
        before, after = record("preflight.json"), record("installed.json")
        report = compare([before, after])
        self.assertTrue(report["wsl"])
        self.assertFalse(report["independent_host_verified"])
        for changed in (
            {"utc": before["utc"]},
            {"images": {}},
            {"kernel": "changed"},
            {"offline": False},
            {"web_notices": "changed"},
        ):
            with self.assertRaises(ValueError):
                compare([before, {**after, **changed}])

    def test_rpm_sources(self):
        data = record("rpm.json")
        with rpm_signatures.LOCK.open(encoding="utf8") as stream:
            locked = {
                row["file"]: row
                for row in csv.DictReader(stream)
                if row["file"].endswith(".rpm")
            }
        self.assertEqual(set(data["files"]), set(locked))
        for file, item in data["files"].items():
            self.assertEqual(locked[file]["sha256"], item["sha256"])
            source = locked[file]["source"].split("/")[2]
            _, primary, subkey = rpm_signatures.KEYS[source]
            self.assertEqual(data["keys"][source]["primary"], primary)
            checks = "\n".join(item["checks"])
            rpm_signatures.signatures(checks, subkey or primary)
            for wrong in (
                checks.splitlines()[0],
                checks.replace(": OK", ": NOKEY"),
                checks.replace("SHA256", "other"),
            ):
                with self.assertRaises(ValueError):
                    rpm_signatures.signatures(wrong, subkey or primary)

    def test_cache_review(self):
        lock = json.loads((ROOT / "frontend/package-lock.json").read_bytes())
        data = record("frontend.json")
        cache = data["packages"]
        self.assertEqual(len(cache), 81)
        self.assertEqual(data["web_notices_sha256"], NOTICES)
        self.assertEqual(
            record("build.json")["common_assets"]["third-party-licenses.txt"], NOTICES
        )
        self.assertEqual(sum(p["vite_notice"] for p in cache.values()), 16)
        self.assertEqual(
            [p for p in data["missing_root_files"] if cache[p]["vite_notice"]],
            ["node_modules/dingtalk-jsapi"],
        )
        for path, entry in cache.items():
            spec = lock["packages"][path]
            self.assertEqual(spec["resolved"], entry["tarball"])
            self.assertEqual(spec["license"], entry["license"])
            self.assertEqual(spec["version"], entry["version"])
