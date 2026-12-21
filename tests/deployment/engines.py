"""Run inside the built Worker with a read-only root and no network."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pypdfium2 as pdfium
from docx import Document
from pypdf import PdfReader


def convert(tool, source, kind, expected):
    with tempfile.TemporaryDirectory() as root:
        work = Path(root)
        params = {"ocr": True} if tool == "pdf-to-word" else {}
        (work / "options.json").write_text(json.dumps([tool, params, kind]))
        dest = work / ("out." + kind)
        result = subprocess.run(
            [
                sys.executable,
                "-I",
                "-B",
                "/srv/app/processors/documents.py",
                str(dest),
                "/samples/" + source,
            ],
            cwd=work,
            env={
                "TEMP": root,
                "TMP": root,
                "TMPDIR": root,
                "HOME": root,
                "PATH": "/usr/bin:/bin",
                "LANG": "C.UTF-8",
                "OPENBLAS_NUM_THREADS": "1",
                "OMP_NUM_THREADS": "1",
            },
            timeout=120,
            check=False,
        )
        assert result.returncode == expected, (source, result.returncode, expected)
        if expected:
            assert not dest.exists()
            return "unavailable"
        if kind == "docx":
            text = "".join(p.text for p in Document(dest).paragraphs).replace(" ", "")
            assert "附件一" in text and "合同编号20261217" in text
            return "mixed OCR OK"
        pages = len(PdfReader(dest).pages)
        assert pages == (2 if source == "pages.docx" else 1)
        with pdfium.PdfDocument(dest) as doc:
            page = doc[0]
            text = page.get_textpage().get_text_bounded().replace(" ", "")
            assert "设备采购合同" in text and "123.45" in text, repr(text)
        return f"Chinese PDF, {pages} page(s)"


def main():
    office, ocr = sys.argv[1]
    assert os.getuid() == 10001
    assert set(os.listdir("/sys/class/net")) == {"lo"}
    outcomes = {
        "contract": convert(
            "word-to-pdf", "contract.docx", "pdf", 0 if office == "1" else 9
        )
    }
    if office == "1":
        outcomes["pagination"] = convert("word-to-pdf", "pages.docx", "pdf", 0)
    outcomes["scan"] = convert(
        "pdf-to-word", "mixed.pdf", "docx", 0 if ocr == "1" else 8
    )
    print(json.dumps(outcomes))


if __name__ == "__main__":
    main()
