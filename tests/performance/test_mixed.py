import json
import shutil
import tempfile
import unittest
from pathlib import Path

from soak_report import combine, long_run_blockers, mixed_counts

ROOT = Path(__file__).resolve().parents[2] / "docs/w08/candidate/soak"


class MixedStability(unittest.TestCase):
    def test_mixed_rehearsal(self):
        data = combine(ROOT, ROOT / "host.jsonl", 5)
        self.assertEqual(data, json.loads((ROOT / "summary.json").read_bytes()))
        self.assertFalse(data["alerts"])
        self.assertEqual(
            data["checked_tools"],
            {"image-to-pdf": 14, "word-to-pdf": 4, "pdf-to-word": 2},
        )
        self.assertIn("under_24h", long_run_blockers(data))
        self.assertEqual(
            mixed_counts(1200),
            {"image-to-pdf": 840, "word-to-pdf": 240, "pdf-to-word": 120},
        )

    def test_missing_work_and_renewals(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "test"
            shutil.copytree(ROOT, folder)
            log = folder / "windows.jsonl"
            records = [json.loads(line) for line in log.read_bytes().splitlines()]
            for record in records:
                record["renew_ms"] = {"n": 0}
                record["checked_tools"].pop("pdf-to-word", None)
            log.write_text("".join(json.dumps(r) + "\n" for r in records))
            alerts = combine(folder, folder / "host.jsonl", 5)["alerts"]
            for alert in ("steady_mix", "checked_tool_count", "session_renewal"):
                self.assertIn(alert, alerts)
