"""Offline checks for client windows and host alerts."""

import json
import unittest
from pathlib import Path

from monitor import FIELDS, inspect_samples
from soak import Metrics, summary
from soak_report import combine


class StabilityChecks(unittest.TestCase):
    def test_recorded_probe(self):
        root = Path(__file__).resolve().parents[2] / "docs/w08/soak"
        data = combine(root, root / "host.jsonl", 5)
        self.assertEqual(data, json.loads((root / "summary.json").read_bytes()))
        self.assertTrue(data["under_24h"])
        self.assertFalse(data["alerts"])
        self.assertEqual(data["steady_jobs"], data["checked_deleted"])
        self.assertIn("host_coverage", combine(root, root / "host.jsonl", 1)["alerts"])

    def test_alerts(self):
        row = dict.fromkeys(FIELDS, 0)
        row.update(
            utc=1,
            cpu_ticks=100,
            idle_ticks=50,
            bytes=30,
            restarts=0,
            oom=0,
            memory_pct=40,
            free_bytes=300,
        )
        last = dict(
            row,
            utc=2,
            cpu_ticks=200,
            idle_ticks=125,
            bytes=60,
            queued=2,
            oom=1,
            overdue_purge=3,
        )
        data = inspect_samples([row, last])
        self.assertEqual(data["host_cpu_pct"], 25)
        self.assertEqual(data["memory_delta_bytes"], 30)
        self.assertEqual(data["queue_delta"], 2)
        self.assertEqual(data["alerts"], ["oom", "overdue_purge"])
        with self.assertRaises(ValueError):
            inspect_samples([row])

    def test_windows(self):
        m = Metrics()
        m.writerow([0, "auth/me", "", 200, 5])
        m.writerow([0, "renew", "", 200, 800])
        self.assertFalse(summary(m, 0, 0)["anomaly"])
        self.assertTrue(summary(m, 0, 1)["anomaly"])
        m.writerow([0, "submit", "", 202, 7])
        self.assertTrue(summary(m, 0, 0)["anomaly"])
        m.writerow([0, "expired", "", 410, 3])
        self.assertFalse(summary(m, 0, 0)["anomaly"])
        m.writerow([0, "jobs", "", 429, 1])
        self.assertTrue(summary(m, 1, 0)["anomaly"])
        self.assertEqual(summary(m, 1, 0)["job_errors"], 0)
