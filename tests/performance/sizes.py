"""Scenario C: deterministic payload-size, scan-page and sheet-row boundaries."""

import argparse
import asyncio
import io
import json
import os
import time
from contextlib import AsyncExitStack
from pathlib import Path
from uuid import uuid4
from zipfile import ZIP_STORED, ZipFile

from docx import Document
from load import users
from openpyxl import Workbook, load_workbook
from pypdf import PdfReader, PdfWriter
from scenarios import KINDS, require, validate

MIB = 1024**2
TYPES = KINDS | {
    "x": (
        "excel-merge",
        "xlsx",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
}


def document(samples, mib):
    # A stored, unreferenced text part varies upload size without adding pages.
    stream = io.BytesIO()
    with ZipFile(samples / "contract.docx") as source, ZipFile(stream, "w") as out:
        for entry in source.infolist():
            out.writestr(entry, source.read(entry))
        name = "word/padding.txt"
        count = (
            mib * MIB
            - stream.tell()
            - sum(
                46 + len(f.filename.encode()) + len(f.extra) + len(f.comment)
                for f in out.infolist()
            )
            - 22
            - 76
            - 2 * len(name)
        )
        out.writestr(name, b" " * count, compress_type=ZIP_STORED)
    require(stream.tell() == mib * MIB, "DOCX size")
    return stream.getvalue()


def scan(samples, pages):
    page = PdfReader(samples / "scan.pdf").pages[0]
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_page(page)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def sheet(rows):
    book = Workbook(write_only=True)
    tab = book.create_sheet()
    tab.append(["id"])
    for i in range(rows):
        tab.append([i])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def check(kind, size, data):
    if kind == "o":
        validate(kind, data)
    if kind == "s":
        text = "".join(p.text for p in Document(io.BytesIO(data)).paragraphs).replace(
            " ", ""
        )
        require(text.count("合同编号20261217") == size, "OCR page content")
    if kind == "x":
        book = load_workbook(io.BytesIO(data), read_only=True)
        try:
            values = iter(book.active.values)
            require(next(values) == ("id",), "Header")
            require(
                all(row == (i,) for i, row in enumerate(values))
                and book.active.max_row == size + 1,
                "Row content",
            )
        finally:
            book.close()


async def probe(client, kind, size, payload):
    tool, ext, mime = TYPES[kind]
    response = await client.post(
        "files",
        content=payload,
        headers={"Content-Type": mime, "X-File-Ext": ext, "X-Processor": tool},
        timeout=120,
    )
    if kind == "o" and size > 50:
        require(response.status_code == 413, "Expected upload rejection")
        return "HTTP_413"
    require(response.status_code == 201, f"Upload HTTP {response.status_code}")
    body = {
        "processor": tool,
        "params": {"ocr": True} if kind == "s" else {},
        "request_id": str(uuid4()),
        "files": [response.json()["id"]],
    }
    reply = await client.post("jobs", json=body)
    require(reply.status_code == 202, "Queue rejected")
    path = "jobs/" + reply.json()["id"]
    async with asyncio.timeout(170):
        while True:
            row = (await client.get(path)).raise_for_status().json()
            if row["finished_at"]:
                break
            await asyncio.sleep(0.3)
    if (kind == "s" and size > 10) or (kind == "x" and size > 50000):
        require(
            row["state"] == "failed" and row["error_code"] == "LIMIT",
            "Wrong limit response",
        )
        outcome = "LIMIT"
    else:
        require(row["state"] == "succeeded", str(row["error_code"]))
        data = (await client.get(path + "/result")).raise_for_status().content
        check(kind, size, data)
        outcome = "checked"
    (await client.request("DELETE", path + "/files", json={})).raise_for_status()
    require(
        (await client.get(path + "/result")).status_code == 410,
        "Deleted output available",
    )
    return outcome


async def run(args):
    require(os.getenv("BIZ_E2E_TEST") == "disposable", "Disposable lab required")
    with args.output.open("x", encoding="utf8") as log:
        async with AsyncExitStack() as stack:
            admin, client, *_ = await users(stack, False)
            settings = (await admin.get("settings")).raise_for_status().json()
            require(
                settings["max_upload_mb"] == 50,
                "Expected default lab upload limit of 50 MiB",
            )
            for kind, sizes in (
                ("o", [1, 10, 50, 100]),
                ("s", [1, 10, 50]),
                ("x", [10000, 100000, 500000]),
            ):
                for size in sizes:
                    if kind == "o":
                        payload = document(args.samples, size)
                    elif kind == "s":
                        payload = scan(args.samples, size)
                    else:
                        payload = sheet(size)
                    started = time.perf_counter()
                    result = await probe(client, kind, size, payload)
                    record = {
                        "tool": TYPES[kind][0],
                        "scale": size,
                        "bytes": len(payload),
                        "result": result,
                        "elapsed_s": round(time.perf_counter() - started, 3),
                    }
                    print(record, flush=True)
                    log.write(json.dumps(record) + "\n")
                    log.flush()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("samples", type=Path)
    parser.add_argument("output", type=Path)
    asyncio.run(run(parser.parse_args()))
