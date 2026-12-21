"""Isolated representative samples only. Never accept untrusted Office input."""

import argparse
import os
import subprocess
import time
from pathlib import Path


def prepare(root, scan):
    import pypdfium2 as pdf
    from docx import Document

    with pdf.PdfDocument(scan) as src:
        if len(src) != 1 or src[0].get_textpage().get_text_bounded().strip():
            raise ValueError("Expected W00 image-only scan.pdf")
        for count in [1, 10, 50]:
            batch = pdf.PdfDocument.new()
            contract = Document()
            for i in range(1, count + 1):
                batch.import_pages(src, pages=[0])
                if i > 1:
                    contract.add_page_break()
                contract.add_heading(f"设备采购合同 {i:04d}", level=1)
                contract.add_paragraph("第一条 采购设备交付后十日内完成验收。")
                table = contract.add_table(rows=2, cols=2)
                for cell, value in zip(
                    table._cells,
                    ["批次", "人民币", f"ABC-{i:04d}", "12,345.67"],
                    strict=True,
                ):
                    cell.text = value
            batch.save(root / f"scan{count}.pdf")
            batch.close()
            contract.save(root / f"office{count}.docx")


def office(root, count):
    source = root / f"office{count}.docx"
    target = source.with_suffix(".pdf")
    if target.exists():
        raise FileExistsError(target)
    profile = root / f"profile{count}"
    # Fresh LibreOffice profiles can request a single bootstrap restart.
    cmd = [
        os.getenv("LAB_OFFICE", "soffice"),
        f"-env:UserInstallation={profile.as_uri()}",
        "--headless",
        "--convert-to",
        "pdf",
        "--outdir",
        str(root),
        str(source),
    ]
    result = subprocess.run(cmd, check=False)
    if result.returncode == 81:
        result = subprocess.run(cmd, check=False)
    result.check_returncode()
    import pypdfium2 as pdf

    with pdf.PdfDocument(target) as doc:
        if len(doc) != count:
            raise ValueError("Page count")
        for i, page in enumerate(doc, 1):
            text = "".join(page.get_textpage().get_text_bounded().split())
            if not all(
                token in text for token in ["设备采购合同", f"ABC-{i:04d}", "12,345.67"]
            ):
                raise ValueError(f"Office check failed at page {i}")
    return source.stat().st_size, target.stat().st_size


def ocr(root, count):
    import cv2
    import pypdfium2 as pdf
    from rapidocr import RapidOCR

    cv2.setNumThreads(1)
    engine = RapidOCR(
        params={
            "EngineConfig.onnxruntime.intra_op_num_threads": 1,
            "EngineConfig.onnxruntime.inter_op_num_threads": 1,
        }
    )
    source = root / f"scan{count}.pdf"
    result = []
    with pdf.PdfDocument(source) as doc:
        if len(doc) != count:
            raise ValueError("Page count")
        for i, page in enumerate(doc, 1):
            image = page.render(scale=150 / 72).to_pil()
            text = "".join("".join(engine(image).txts or ()).split())
            if text != "合同编号20261217":
                raise ValueError(f"OCR check failed at page {i}")
            result.append(text)
    return source.stat().st_size, len("\n".join(result).encode())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("case", choices=["prepare", "office", "ocr"])
    parser.add_argument("--scan", type=Path)
    parser.add_argument("--pages", type=int, choices=[1, 10, 50], default=1)
    args = parser.parse_args()
    if args.case == "prepare":
        prepare(args.root, args.scan)
    else:
        start = time.perf_counter()
        sizes = (office if args.case == "office" else ocr)(
            args.root.resolve(), args.pages
        )
        print(
            args.case,
            args.pages,
            *sizes,
            round(time.perf_counter() - start, 3),
            sep=",",
        )
