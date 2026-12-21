"""Offline checks for the pilot, with no Docker or network access."""

import io
import unittest
from pathlib import Path
from unittest.mock import patch

from load import check_pdf, users
from pypdf import PdfWriter
from report import distribution, read, reports

ROOT = Path(__file__).resolve().parents[2]


class PilotChecks(unittest.IsolatedAsyncioTestCase):
    async def test_refuse_external_target(self):
        with (
            patch.dict("os.environ", BIZ_ORIGIN="https://example.invalid"),
            self.assertRaises(ValueError),
        ):
            await users(None, False)

    def test_order(self):
        stream = io.BytesIO()
        writer = PdfWriter()
        for width in (180, 360):
            writer.add_blank_page(width=width, height=120)
        writer.write(stream)
        check_pdf(stream.getvalue(), (360, 720))
        for expected in [(720, 360), (360,)]:
            with self.assertRaisesRegex(ValueError, "PAGE_ORDER"):
                check_pdf(stream.getvalue(), expected)

    def test_nearest_rank(self):
        self.assertEqual(distribution(range(100))["p95"], 94)
        self.assertEqual(distribution([]), {"n": 0})

    def test_heavy_checks(self):
        samples = read(ROOT / "docs/w04/heavy.csv")
        self.assertEqual(len(samples), 10)
        for row in samples:
            self.assertEqual(row["pages"], row["checked_pages"])
            self.assertEqual(row["oom_kills"], "0")
            self.assertLessEqual(int(row["peak_bytes"]), 1280 * 2**20)
            self.assertGreater(int(row["output_bytes"]), 0)

    def test_recorded_runs(self):
        data = reports(ROOT / "docs/w04")
        self.assertEqual(set(data), {"base", "api2", "two", "mixed", "a1", "a2", "a4"})
        for name, run in data.items():
            with self.subTest(name=name):
                for key in (
                    "request_errors",
                    "failures",
                    "incomplete",
                    "anomalous_jobs",
                ):
                    self.assertEqual(run[key], 0)
                self.assertEqual(run["resource"]["oom_kills"], 0)
                if name in {"base", "api2", "two", "mixed"}:
                    for action in ("queue", "service", "download", "delete"):
                        self.assertEqual(run["times_ms"][action]["n"], 100)
                    self.assertEqual(run["times_ms"]["upload"]["n"], 140)
                    self.assertEqual(
                        run["resource"]["running"], 2 if name == "two" else 1
                    )
