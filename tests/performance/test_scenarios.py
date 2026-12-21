import io
import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path

import scenarios
import sizes
from docx import Document
from pypdf import PdfReader, PdfWriter


class Scenarios(unittest.TestCase):
    def test_workloads(self):
        for name, counts in {
            "normal": (7, 2, 1),
            "no-ocr": (8, 2, 0),
            "ocr-peak": (3, 2, 5),
        }.items():
            mix = Counter(scenarios.MIXES[name])
            self.assertEqual(tuple(mix[k] for k in "ios"), counts)
            self.assertEqual(mix.total(), 10)

    def test_size_generators(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            word = Document()
            word.add_paragraph("sample")
            word.save(root / "contract.docx")
            data = sizes.document(root, 1)
            self.assertEqual(len(data), sizes.MIB)
            self.assertEqual(Document(io.BytesIO(data)).paragraphs[0].text, "sample")
            pdf = PdfWriter()
            pdf.add_blank_page(128, 128)
            pdf.write(root / "scan.pdf")
            self.assertEqual(len(PdfReader(io.BytesIO(sizes.scan(root, 10))).pages), 10)

    def test_results_checked(self):
        doc = Document()
        stream = io.BytesIO()
        doc.add_paragraph("附件一 合同编号20261217")
        doc.save(stream)
        scenarios.validate("s", stream.getvalue())
        with self.assertRaisesRegex(ValueError, "OCR page"):
            sizes.check("s", 2, stream.getvalue())

    def test_short_run_records(self):
        root = Path(__file__).resolve().parents[2] / "docs/w08/acceptance"
        data = json.loads((root / "scenarios.json").read_bytes())
        self.assertEqual(data["cases"], list("ABCDEF"))
        for scale in (1, 2, 4):
            self.assertEqual(
                data["timings_ms"][f"A-{scale}/api"]["n"],
                data["base_rate"] * scale * data["seconds"],
            )
        for mix in scenarios.MIXES:
            self.assertEqual(data["states"][f"D-{mix}/succeeded"], 10 * data["repeat"])
        rows = [
            json.loads(line)
            for line in (root / "sizes.jsonl").read_bytes().splitlines()
        ]
        self.assertEqual(
            Counter(r["result"] for r in rows),
            {"checked": 6, "LIMIT": 3, "HTTP_413": 1},
        )
