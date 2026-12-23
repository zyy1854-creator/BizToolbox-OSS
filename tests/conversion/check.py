"""Run against disposable W06 Compose only, after w01.cjs creates manager."""

import json
import os
import time
from http.cookiejar import CookieJar
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.parse import urlparse
from urllib.request import HTTPCookieProcessor, Request, build_opener
from uuid import uuid4
from zipfile import ZipFile

import pypdfium2 as pdfium
import xlrd
from docx import Document
from openpyxl import Workbook, load_workbook
from PIL import Image
from pypdf import PdfReader, PdfWriter

origin = os.environ["BIZ_ORIGIN"]
if (
    os.getenv("BIZ_E2E_TEST") != "disposable"
    or urlparse(origin).hostname != "127.0.0.1"
):
    raise RuntimeError("Disposable loopback deployment required")
samples = Path(os.environ["BIZ_W06_SAMPLES"])
client = build_opener(HTTPCookieProcessor(CookieJar()))
headers = {"Origin": origin, "Content-Type": "application/json"}


def api(path, body=None, method=None):
    request = Request(
        origin + "/api/" + path,
        headers=headers,
        data=json.dumps(body).encode() if body is not None else None,
        method=method,
    )
    with client.open(request, timeout=12) as response:
        return json.load(response)


def run(tool, files, params=None, error=None, ext="pdf"):
    ids = []
    for name in files:
        suffix = Path(name).suffix[1:]
        mime = {
            "jpg": "image/jpeg",
            "png": "image/png",
            "xls": "application/vnd.ms-excel",
            "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "pdf": "application/pdf",
        }[suffix]
        h = {**headers, "Content-Type": mime, "X-File-Ext": suffix, "X-Processor": tool}
        with client.open(
            Request(
                origin + "/api/files", headers=h, data=(samples / name).read_bytes()
            ),
            timeout=12,
        ) as response:
            ids.append(json.load(response)["id"])
    try:
        job = api(
            "jobs",
            {
                "files": ids,
                "request_id": str(uuid4()),
                "processor": tool,
                "params": params or {},
            },
        )
    except HTTPError as exc:
        if exc.code != 409 or error not in {"OFFICE_MISSING", "OCR_MISSING"}:
            raise
        expected = "LibreOffice" if error == "OFFICE_MISSING" else "OCR"
        assert expected in json.load(exc)["detail"]
        for key in ids:
            api("files/" + key, {}, "DELETE")
        print(tool, "rejected at admission", error, flush=True)
        return
    path = "jobs/" + job["id"]
    for _ in range(500):
        row = api(path)
        if row["finished_at"]:
            break
        time.sleep(0.3)
    assert (
        row["state"] == ("failed" if error else "succeeded")
        and row["error_code"] == error
    ), (tool, row["state"], row["error_code"])
    print(tool, [Path(f).name for f in files], error or ext, flush=True)
    if not error:
        with client.open(
            Request(origin + "/api/" + path + "/result"), timeout=12
        ) as response:
            assert response.headers.get_filename().endswith("." + ext)
            assert response.headers.get_content_type() == row["result_type"], (
                response.headers.get_content_type(),
                row["result_type"],
            )
            data = BytesIO(response.read())
    api(path + "/files", {}, "DELETE")
    if not error:
        return data


def main():
    headers["X-CSRF-Token"] = api(
        "auth/login",
        {"username": "manager", "password": os.environ["BIZ_E2E_PASSWORD"]},
    )["csrf"]
    with pdfium.PdfDocument(
        run("image-to-pdf", ["blue.png", "red.png"]).getvalue()
    ) as pdf:
        assert len(pdf) == 2
        for page, dominant in zip(pdf, [2, 0], strict=True):
            bitmap = page.render()
            img = bitmap.to_pil().convert("RGB")
            pixel = img.getpixel((img.width // 2, img.height // 2))
            assert pixel[dominant] > max(
                pixel[(dominant + 1) % 3], pixel[(dominant + 2) % 3]
            )
    portrait = PdfReader(run("image-to-pdf", ["oriented.jpg"])).pages[0].mediabox
    assert portrait.height > portrait.width
    duplicate = PdfReader(run("pdf-merge", ["chinese.pdf", "chinese.pdf"]))
    assert len(duplicate.pages) == 2
    assert all("设备采购合同" in page.extract_text() for page in duplicate.pages)
    assert len(PdfReader(run("pdf-merge", ["pages.pdf", "chinese.pdf"])).pages) == 4
    assert (
        PdfReader(run("pdf-split", ["pages.pdf"], {"pages": "3"}))
        .pages[0]
        .extract_text()
        .strip()
        == "P3"
    )
    with ZipFile(run("pdf-split", ["pages.pdf"], {"pages": "1,2-3"}, ext="zip")) as z:
        assert [len(PdfReader(BytesIO(z.read(f))).pages) for f in z.namelist()] == [
            1,
            2,
        ]
    run("pdf-split", ["pages.pdf"], {"pages": "4"}, "PAGE_RANGE")
    assert [
        p.rotation
        for p in PdfReader(
            run("pdf-rotate", ["pages.pdf"], {"pages": "2", "angle": 90})
        ).pages
    ] == [0, 90, 0]
    for name in ["tiny.pdf", "streams.pdf"]:
        output = run("pdf-compress", [name])
        source = samples / name
        assert [p.extract_text() for p in PdfReader(source).pages] == [
            p.extract_text() for p in PdfReader(output).pages
        ]
        if name == "tiny.pdf":
            assert output.getvalue() == source.read_bytes()
        else:
            assert len(output.getvalue()) < source.stat().st_size
    with ZipFile(run("pdf-to-image", ["pages.pdf"], ext="zip")) as z:
        assert z.namelist() == [f"page-{i:03}.png" for i in range(1, 4)]
        for f in z.namelist():
            Image.open(BytesIO(z.read(f))).verify()
    with ZipFile(run("pdf-to-image", ["scan.pdf"], ext="zip")) as z:
        assert z.namelist() == ["page-001.png"]
        image = Image.open(BytesIO(z.read(z.namelist()[0]))).convert("L")
        assert image.width > 1000 and image.getextrema()[0] < 80
    doc = Document(run("pdf-to-word", ["chinese.pdf"], ext="docx"))
    assert "设备采购合同" in "".join(p.text for p in doc.paragraphs)
    run("pdf-to-word", ["locked.pdf"], error="ENCRYPTED")
    if os.getenv("BIZ_WITH_OCR") == "1":
        doc = Document(run("pdf-to-word", ["mixed.pdf"], {"ocr": True}, ext="docx"))
        content = "".join(p.text for p in doc.paragraphs)
        assert "附件一" in content and "合同编号20261217" in content.replace(" ", "")
    else:
        run("pdf-to-word", ["mixed.pdf"], {"ocr": True}, "OCR_MISSING")
    if os.getenv("BIZ_WITH_OFFICE") == "1":
        assert len(PdfReader(run("word-to-pdf", ["pages.docx"])).pages) == 2
        with pdfium.PdfDocument(
            run("word-to-pdf", ["contract.docx"]).getvalue()
        ) as pdf:
            text = pdf[0].get_textpage().get_text_bounded().replace(" ", "")
            assert "设备采购合同" in text and "123.45" in text
    else:
        run("word-to-pdf", ["contract.docx"], error="OFFICE_MISSING")
    for files in [["a.xlsx", "b.xlsx"], ["multi.xlsx"]]:
        book = load_workbook(run("excel-merge", files, ext="xlsx"))
        assert [s[0] for s in list(book.active.values)[1:]] == ["A1", "A2", "B1", "B2"]
    with ZipFile(run("excel-split", ["multi.xlsx"], ext="zip")) as z:
        assert len(z.namelist()) == 2
        assert [
            [
                row[0]
                for row in list(load_workbook(BytesIO(z.read(name))).active.values)[1:]
            ]
            for name in z.namelist()
        ] == [["A1", "A2"], ["B1", "B2"]]
    with ZipFile(run("excel-split", ["merged.xlsx"], ext="zip")) as z:
        assert (
            str(load_workbook(BytesIO(z.read(z.namelist()[0]))).active.merged_cells)
            == "A1:B1"
        )
    assert (
        xlrd.open_workbook(
            file_contents=run("excel-convert", ["multi.xlsx"], ext="xls").getvalue()
        ).nsheets
        == 2
    )
    sheet = load_workbook(run("excel-convert", ["legacy.xls"], ext="xlsx")).active
    assert sheet["A1"].value == "金额" and sheet["A2"].value == 123.45
    with TemporaryDirectory() as tmp:
        # Exercise production caps, not the smaller research fixtures.
        writer = PdfWriter()
        for _ in range(101):
            writer.add_blank_page(72, 72)
        excess = Path(tmp) / "101-pages.pdf"
        writer.write(excess)
        run("pdf-to-image", [excess], error="LIMIT")
        for rows in (50000, 50001):
            data = Workbook(write_only=True)
            tab = data.create_sheet()
            tab.append(["id", "amount"])
            for n in range(rows):
                tab.append([n, 123.45])
            source = Path(tmp) / "large.xlsx"
            data.save(source)
            result = run(
                "excel-merge",
                [source],
                ext="xlsx",
                error="LIMIT" if rows > 50000 else None,
            )
            if rows == 50001:
                run("excel-split", [source], error="LIMIT")
            if result:
                table = load_workbook(result, read_only=True).active
                assert table.max_row == 50001 and list(table.values)[-1] == (
                    49999,
                    123.45,
                )
        for tool, ext, prefix in [
            ("pdf-merge", "pdf", b"%PDF-"),
            ("pdf-compress", "pdf", b"%PDF-"),
            ("image-to-pdf", "png", b"\x89PNG\r\n\x1a\n"),
            ("excel-merge", "xlsx", b"PK\x03\x04"),
            ("excel-convert", "xlsx", b"PK\x03\x04"),
            ("word-to-pdf", "docx", b"PK\x03\x04"),
            ("excel-split", "xlsx", b"PK\x03\x04"),
        ]:
            bad = Path(tmp) / ("broken." + ext)
            bad.write_bytes(prefix + b"truncated")
            run(
                tool,
                {"pdf-merge": ["pages.pdf", bad], "image-to-pdf": ["red.png", bad]}.get(
                    tool, [bad]
                ),
                error="INVALID_IMAGE" if tool == "image-to-pdf" else "INVALID_DOCUMENT",
            )


if __name__ == "__main__":
    main()
