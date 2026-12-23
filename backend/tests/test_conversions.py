from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest
import xlrd
from docx import Document
from openpyxl import load_workbook
from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject

from app.processors import pdf, sheets
from app.processors.documents import convert

SAMPLES = Path(__file__).resolve().parents[2] / "research" / "w00" / "samples"


def test_pdf_operations(tmp_path, monkeypatch):
    source = tmp_path / "sample"
    writer = PdfWriter()
    for w in (72, 144, 216):
        page = writer.add_blank_page(w, 144)
        stream = DecodedStreamObject()
        stream.set_data(b"0 0 1 rg 0 0 40 40 re f\n" * 300)
        page[NameObject("/Contents")] = writer._add_object(stream)
    writer.write(source)

    def run(name, params=None, ext="pdf", inputs=None):
        out = tmp_path / name
        convert(name, params or {}, ext, inputs or [source], out)
        return out

    assert len(PdfReader(run("pdf-merge", inputs=[source, source])).pages) == 6
    assert PdfReader(run("pdf-split", {"pages": "3"})).pages[0].mediabox.width == 216
    with pytest.raises(SystemExit, match="7"):
        run("pdf-split", {"pages": "4"})
    compressed = run("pdf-compress")
    assert compressed.stat().st_size < source.stat().st_size
    assert len(PdfReader(compressed).pages) == 3
    assert (
        PdfReader(compressed).pages[0].get_contents().get_data()
        == PdfReader(source).pages[0].get_contents().get_data()
    )
    for n in range(4):
        out = run("pdf-rotate", {"pages": "2", "angle": 90})
        assert [p.rotation % 360 for p in PdfReader(out).pages] == [
            0,
            (n + 1) * 90 % 360,
            0,
        ]
        out.replace(source)
    with ZipFile(run("pdf-to-image", ext="zip")) as archive:
        assert [
            Image.open(BytesIO(archive.read(f))).width for f in archive.namelist()
        ] == pytest.approx([150, 300, 450], abs=1)
    assert len(Document(run("pdf-to-word", {"ocr": False}, "docx")).inline_shapes) == 3
    monkeypatch.setattr(pdf, "MAX_PAGES", 2)
    with pytest.raises(OverflowError):
        run("pdf-to-image", ext="zip")
    writer.encrypt("secret")
    writer.write(source)
    with pytest.raises(SystemExit, match="6"):
        run("pdf-compress")
    source.write_bytes(b"%PDF-broken")
    from pypdf.errors import PdfReadError

    with pytest.raises(PdfReadError):
        run("pdf-compress")


def test_workbooks(tmp_path, monkeypatch):
    def run(tool, files, ext="xlsx", mode="all"):
        output = tmp_path / (tool + "-" + mode + "." + ext)
        convert(
            "excel-" + tool, {"sheets": mode}, ext, [SAMPLES / f for f in files], output
        )
        return output

    for files in [["a.xlsx", "b.xlsx"], ["multi.xlsx"]]:
        tab = load_workbook(run("merge", files)).active
        assert [row[0] for row in list(tab.values)[1:]] == ["A1", "A2", "B1", "B2"]
    assert load_workbook(run("merge", ["multi.xlsx"], mode="first")).active.max_row == 3
    with ZipFile(run("split", ["merged.xlsx"], "zip")) as z:
        assert (
            str(load_workbook(BytesIO(z.read(z.namelist()[0]))).active.merged_cells)
            == "A1:B1"
        )
    old = run("convert", ["multi.xlsx"], "xls")
    assert (
        xlrd.open_workbook(str(old)).sheet_names()
        == load_workbook(SAMPLES / "multi.xlsx").sheetnames
    )
    assert load_workbook(run("convert", [old])).worksheets[1]["A2"].value == "B1"
    monkeypatch.setattr(sheets, "MAX_ROWS", 100)
    with pytest.raises(OverflowError):
        run("split", ["over-rows.xlsx"], "zip", "large")


def test_bad_office(tmp_path):
    src = tmp_path / "source"
    with ZipFile(src, "w") as z:
        z.writestr("word/document.xml", "<doc/>")
        z.writestr(
            "word/_rels/document.xml.rels",
            '<Relationships><Relationship TargetMode="External"/></Relationships>',
        )
    with pytest.raises(SystemExit, match="12"):
        convert("word-to-pdf", {}, "pdf", [src], tmp_path / "out")


def test_duration_roundtrip(tmp_path):
    from datetime import timedelta

    from openpyxl import Workbook

    book = Workbook()
    value = timedelta(hours=49, minutes=25)
    book.active["A1"] = value
    book.active["A1"].number_format = "[h]:mm"
    out = tmp_path / "duration.xls"
    sheets.to_xls(book, out)
    old = xlrd.open_workbook(str(out), formatting_info=True)
    cell = old.sheet_by_index(0).cell(0, 0)
    assert cell.value == pytest.approx(value.total_seconds() / 86400)
    assert old.format_map[old.xf_list[cell.xf_index].format_key].format_str.startswith(
        "[h]"
    )
    sheets.from_xls(out, tmp_path / "again.xlsx")
    assert load_workbook(tmp_path / "again.xlsx").active["A1"].value == value


@pytest.mark.parametrize(
    ("failure", "exit_code"), [("font", 9), ("timeout", 13), ("program", 9)]
)
def test_office_failures(tmp_path, monkeypatch, failure, exit_code):
    import subprocess

    from app.processors import office

    monkeypatch.chdir(tmp_path)
    src = tmp_path / "file.docx"
    with ZipFile(src, "w") as z:
        z.writestr("word/document.xml", "<doc/>")
    monkeypatch.setattr(office.shutil, "which", lambda name: name)

    def fonts(*a, **kw):
        if failure == "font":
            raise subprocess.TimeoutExpired("fc-list", 5)
        return b"font"

    def run(args, **kwargs):
        if failure == "timeout":
            raise subprocess.TimeoutExpired("soffice", 95)
        return subprocess.CompletedProcess(args, 1)

    monkeypatch.setattr(subprocess, "check_output", fonts)
    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(SystemExit) as caught:
        office.word_pdf(src, tmp_path / "out")
    assert caught.value.code == exit_code


@pytest.mark.parametrize("rotation", [0, 90, 180])
def test_rotated_label(tmp_path, rotation):
    from pypdf.generic import DictionaryObject

    writer = PdfWriter()
    page = writer.add_blank_page(200, 400)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
    )
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 0 1 -1 0 80 100 Tm (ORDER) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(stream)
    page.rotate(rotation)
    writer.write(tmp_path / "src")
    convert("pdf-to-word", {"ocr": False}, "docx", [tmp_path / "src"], tmp_path / "out")
    assert "ORDER" in [p.text for p in Document(tmp_path / "out").paragraphs]


def test_empty_scan_ocr(tmp_path, monkeypatch):
    from app.processors import layout

    writer = PdfWriter()
    writer.add_blank_page(100, 100)
    writer.write(tmp_path / "src")

    def empty(image):
        raise SystemExit(11)

    monkeypatch.setattr(layout, "recognizer", lambda: empty)
    with pytest.raises(SystemExit, match="11"):
        layout.to_word(tmp_path / "src", tmp_path / "out", True)
