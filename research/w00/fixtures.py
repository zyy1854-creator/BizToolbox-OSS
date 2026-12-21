"""Generate the W00 test corpus in a new directory. No business data required."""
import argparse
import csv
import hashlib
import json
from io import BytesIO
from pathlib import Path
from random import Random
import re
from shutil import copyfile
from zipfile import BadZipFile, ZipFile

from docx import Document
from openpyxl import load_workbook
from PIL import Image, ImageDraw, ImageFont, ImageOps, UnidentifiedImageError
from pypdf import PdfReader, PdfWriter
from pypdf.errors import PdfReadError
import qrcode
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas
import xlrd
import xlwt

HERE = Path(__file__).resolve().parent
MATRIX = HERE.parents[1] / "docs/14-w00-acceptance.md"


def matrix(root):
    rows = []
    for line in MATRIX.read_text(encoding="utf8").splitlines():
        if line.startswith("| ") and not line.startswith("| ID "):
            row = [s.strip() for s in line.strip("|").split("|")]
            assert len(row) == 8 and all(row), line
            assert re.fullmatch("[a-z0-9]+(-[a-z0-9]+)*", row[0])
            rows.append(row)
    assert len(rows) == len({r[0] for r in rows}) == 30
    assert sum(r[2] == "迁移" for r in rows) == sum(r[2] == "新增" for r in rows) == 15
    assert sum(r[3] == "browser" for r in rows) == 19
    assert sum(r[3] == "server" for r in rows) == 11
    names = set(re.findall(r"[a-z0-9-]+\.(?:xlsx|xls|docx|png|jpg|pdf|txt|bin)\b",
                           MATRIX.read_text(encoding="utf8")))
    assert names == {p.name for p in root.iterdir()}, names ^ {p.name for p in root.iterdir()}
    with (root/"cases.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["用例编号", "工具", "来源", "位置", "能力", "类型", "操作和预期", "状态"])
        for key, title, origin, place, dep, *cases in rows:
            for code, label, case in zip("NBF", ("正常", "边界", "失败"), cases, strict=True):
                writer.writerow([key+"-"+code, title, origin, place, dep, label, case, "待测"])


def pictures(root, font):
    for name in ["red", "blue"]:
        Image.new("RGB", (320, 180), name).save(root/(name+".png"))
    alpha = Image.new("RGBA", (100, 80))
    ImageDraw.Draw(alpha).rectangle((15, 15, 80, 65), fill="green")
    alpha.save(root/"alpha.png")
    Image.new("RGB", (1001, 1000), "blue").save(root/"pixels.png")
    im = Image.new("RGB", (320, 180), "white")
    ImageDraw.Draw(im).polygon([(10, 100), (140, 20), (140, 160)], fill="red")
    exif = Image.Exif()
    exif[274] = 6
    im.save(root/"oriented.jpg", exif=exif)
    noise = Image.frombytes("RGB", (480, 320), Random(42).randbytes(480*320*3))
    noise.save(root/"photo.jpg", quality=95)
    qrcode.make("企业工具箱").save(root/"qr-text.png")
    qrcode.make("https://example.invalid/w00").save(root/"qr-link.png")
    scan = Image.new("RGB", (1000, 1280), "white")
    ImageDraw.Draw(scan).text((70, 130), "合同编号 20261217",
                              font=ImageFont.truetype(str(font), 68), fill="black")
    return scan


def documents(root, scan):
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    for name, count in [("chinese", 1), ("scan", 1), ("mixed", 1), ("pages", 3),
                        ("over-pages", 11), ("tiny", 1), ("streams", 1)]:
        c = Canvas(str(root/(name+".pdf")), pagesize=(595, 842), invariant=1,
                   pageCompression=int(name != "streams"))
        for n in range(1, count+1):
            if name in ("mixed", "chinese"):
                c.setFont("STSong-Light", 16)
                c.drawString(50, 800, "附件一" if name == "mixed" else "设备采购合同 123.45")
            if name in ("scan", "mixed"):
                c.drawImage(ImageReader(scan), 48, 90, 500, 640)
            elif name == "streams":
                for i in range(50):
                    c.drawString(50, 800-15*i, "w00 repeated contents "*3)
            elif name != "chinese":
                c.drawString(50, 760, f"P{n}")
            c.showPage()
        c.save()
    tiny = PdfWriter(clone_from=root/"tiny.pdf")
    tiny.pages[0].compress_content_streams()
    tiny.write(root/"tiny.pdf")
    locked = PdfWriter(clone_from=root/"chinese.pdf")
    locked.encrypt("w00-test", algorithm="AES-256")
    locked.write(root/"locked.pdf")
    for name in ("contract", "pages"):
        d = Document()
        d.add_paragraph("设备采购合同 123.45")
        if name == "pages":
            d.add_page_break()
            d.add_paragraph("第二页 付款说明")
        d.save(root/(name+".docx"))


def spreadsheets(root):
    for path in (HERE/"samples").glob("*.xlsx"):
        copyfile(path, root/path.name)
    book = xlwt.Workbook()
    tab = book.add_sheet("明细")
    tab.write(0, 0, "金额")
    tab.write(1, 0, 123.45)
    book.save(str(root/"legacy.xls"))


def verify(root):
    assert ImageOps.exif_transpose(Image.open(root/"oriented.jpg")).size == (180, 320)
    assert Image.open(root/"alpha.png").getpixel((0, 0))[-1] == 0
    assert Image.open(root/"pixels.png").size == (1001, 1000)
    for color, rgb in [("red", (255,0,0)), ("blue", (0,0,255))]:
        assert Image.open(root/(color+".png")).getpixel((0, 0)) == rgb
    pages = PdfReader(root/"pages.pdf").pages
    assert [p.extract_text().strip() for p in pages] == ["P1","P2","P3"]
    assert len(PdfReader(root/"over-pages.pdf").pages) == 11
    assert "设备采购合同" in PdfReader(root/"chinese.pdf").pages[0].extract_text()
    for name, text in [("scan", ""), ("mixed", "附件一")]:
        page = PdfReader(root/(name+".pdf")).pages[0]
        assert page.extract_text().strip() == text and len(page.images) == 1
    for name in ("streams", "tiny"):
        path = root/(name+".pdf")
        writer = PdfWriter(clone_from=path)
        writer.pages[0].compress_content_streams()
        buf = BytesIO()
        writer.write(buf)
        assert (len(buf.getvalue()) < path.stat().st_size) == (name == "streams")
        assert PdfReader(buf).pages[0].extract_text() == PdfReader(path).pages[0].extract_text()
    encrypted = PdfReader(root/"locked.pdf")
    assert encrypted.is_encrypted and encrypted.decrypt("w00-test")
    assert "123.45" in Document(root/"contract.docx").paragraphs[0].text
    assert Document(root/"pages.docx").element.xpath('//w:br[@w:type="page"]')
    for name, tabs in [("a", "A"), ("b", "B"), ("multi", "AB"), ("merged", "AB"),
                       ("over-rows", "A")]:
        book = load_workbook(root/(name+".xlsx"))
        assert book.sheetnames == ["明细"+letter for letter in tabs]
        for sheet, letter in zip(book, tabs, strict=True):
            if name == "merged":
                assert "A1:B1" in sheet.merged_cells
            start = 3 if name == "merged" else 2
            assert list(sheet.values)[start-1:start+1] == [(letter+"1",1), (letter+"2",2)]
            assert sheet.max_row-start+1 == (101 if name == "over-rows" else 2)
        book.close()
    tab = xlrd.open_workbook(root/"legacy.xls").sheet_by_index(0)
    assert tab.cell_value(0,0) == "金额" and tab.cell_value(1,0) == 123.45
    for suffix, reader, err in [("png",Image.open,UnidentifiedImageError),
                                ("pdf",PdfReader,PdfReadError),
                                ("xlsx",ZipFile,BadZipFile),("docx",ZipFile,BadZipFile)]:
        try:
            reader(root/("broken."+suffix))
        except err:
            continue
        raise AssertionError(suffix)
    for p in root.iterdir():
        assert (p.stat().st_size > 1048576) == (p.name == "oversize.bin")
    assert len((root/"long.txt").read_text(encoding="utf8")) == 10001
    assert len((root/"limit.txt").read_text(encoding="utf8")) == 10000


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O to enable fixture checks.")
    parser = argparse.ArgumentParser()
    parser.add_argument("font", type=Path, help="Local CJK TTF")
    parser.add_argument("output", type=Path, help="New directory")
    args = parser.parse_args()
    root = args.output
    root.mkdir(parents=True, exist_ok=False)
    for name, data in [("abc", b"abc"), ("empty", b""), ("oversize", b"W"*1048577)]:
        (root/(name+".bin")).write_bytes(data)
    for name, size in [("long",10001), ("limit",10000)]:
        (root/(name+".txt")).write_text("甲"*size, encoding="utf8")
    for suffix in ("png", "docx", "xlsx", "pdf"):
        (root/("broken."+suffix)).write_bytes(b"W00-invalid")
    documents(root, pictures(root, args.font))
    spreadsheets(root)
    verify(root)
    matrix(root)
    manifest = {p.name: {"sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
                         "bytes": p.stat().st_size} for p in sorted(root.iterdir())}
    (root/"manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf8")
    print(f"Verified {len(manifest)-1} fixtures and 90 planned cases")
