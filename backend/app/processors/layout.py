"""Reconstruct editable content using the W00 layout probe."""

from contextlib import closing
from io import BytesIO

import pdfplumber
import pypdfium2 as pdfium
from docx import Document
from docx.oxml.ns import qn
from docx.shared import Inches, Pt

from .ocr_assets import ready
from .pdf import render


def recognizer():
    if not ready():
        raise SystemExit(8)
    try:
        import cv2
        import rapidocr

        cv2.setNumThreads(1)
        engine = rapidocr.RapidOCR(
            params={
                "EngineConfig.onnxruntime.intra_op_num_threads": 1,
                "EngineConfig.onnxruntime.inter_op_num_threads": 1,
            }
        )
    except Exception as exc:
        raise SystemExit(8) from exc

    def recognize(image):
        lines = engine(image).txts
        if not lines:
            raise SystemExit(11)
        return "\n".join(lines)

    return recognize


def add_grid(doc, table):
    xs = sorted({x for a, _, b, _ in table.cells for x in (a, b)})
    ys = sorted({y for _, a, _, b in table.cells for y in (a, b)})
    if (len(xs) - 1) * (len(ys) - 1) > 2000:
        raise OverflowError
    output = doc.add_table(rows=len(ys) - 1, cols=len(xs) - 1)
    output.style = "Table Grid"
    for i, row in enumerate(output.rows):
        row.height = Pt(ys[i + 1] - ys[i])
    for x, y, right, bottom in table.cells:
        i, j = ys.index(y), xs.index(x)
        end = (ys.index(bottom) - 1, xs.index(right) - 1)
        cell = output.cell(i, j)
        if end != (i, j):
            cell = cell.merge(output.cell(*end))
        cell.text = table.page.crop((x, y, right, bottom)).extract_text() or ""


def page_words(page):
    # The sign of the text matrix describes the baseline after page rotation.
    # Separate opposing directions so one vertical label cannot reverse another.
    normal, bottom_up = [], []
    for char in page.chars:
        target = bottom_up if not char["upright"] and char["matrix"][1] > 0 else normal
        target.append(char)
    if not bottom_up:
        return page.extract_words(keep_blank_chars=True)
    words = pdfplumber.utils.extract_words(normal, keep_blank_chars=True)
    words.extend(
        pdfplumber.utils.extract_words(
            bottom_up,
            keep_blank_chars=True,
            line_dir_rotated="ltr",
            char_dir_rotated="btt",
        )
    )
    return sorted(words, key=lambda word: (word["top"], word["x0"]))


def to_word(src, dest, ocr):
    recognize = recognizer() if ocr else None
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Arial"
    section = doc.sections[0]
    section.page_width, section.page_height = Pt(595), Pt(842)
    section.left_margin = section.right_margin = Pt(60)
    section.top_margin = section.bottom_margin = Pt(60)
    style.font.size = Pt(15)
    style.paragraph_format.space_after = Pt(12)
    style.element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    with pdfplumber.open(src) as pdf, pdfium.PdfDocument(src) as raster:
        for idx, page in enumerate(pdf.pages):
            with closing(page):
                if idx:
                    doc.add_page_break()
                if len(page.images) > 100:
                    raise OverflowError
                bitmap = None
                tables = page.find_tables()
                blocks = [(t.bbox[1], "grid", t) for t in tables]
                blocks.extend((im["top"], "image", im) for im in page.images)
                words = [
                    w
                    for w in page_words(page)
                    if not any(
                        t.bbox[1] <= w["top"] < t.bbox[3]
                        and t.bbox[0] <= w["x0"] < t.bbox[2]
                        for t in tables
                    )
                ]
                # Two non-overlapping groups of lines across a wide, empty central gutter.
                left = [w for w in words if w["x1"] < 0.47 * page.width]
                right = [w for w in words if w["x0"] > 0.53 * page.width]
                if (
                    not blocks
                    and len(left) + len(right) == len(words)
                    and min(len(left), len(right)) >= 2
                ):
                    columns = doc.add_table(rows=1, cols=2)
                    for j, group in enumerate((left, right)):
                        cell = columns.cell(0, j)
                        for i, w in enumerate(group):
                            paragraph = (
                                cell.add_paragraph() if i else cell.paragraphs[0]
                            )
                            paragraph.add_run(w["text"])
                    continue
                if not blocks and not words and not page.chars:
                    img = render(raster[idx])
                    stream = BytesIO()
                    img.save(stream, format="PNG")
                    doc.add_picture(stream, width=Inches(5.4))
                    if recognize:
                        doc.add_paragraph(recognize(img))
                blocks.extend((w["top"], "text", w) for w in words)
                for _, kind, obj in sorted(blocks, key=lambda item: item[0]):
                    if kind == "grid":
                        add_grid(doc, obj)
                    elif kind == "text":
                        doc.add_paragraph(obj["text"])
                    else:
                        scale = 150 / 72
                        bounds = tuple(
                            round(obj[k] * scale) for k in ("x0", "top", "x1", "bottom")
                        )
                        if bitmap is None:
                            bitmap = render(raster[idx])
                        x, y, r, b = bounds
                        if r <= x or b <= y or (r - x) * (b - y) > 24000000:
                            raise OverflowError
                        img = bitmap.crop(bounds)
                        stream = BytesIO()
                        img.save(stream, format="PNG")
                        doc.add_picture(
                            stream, width=Inches(min(obj["width"] / 72, 5.4))
                        )
                        if (
                            recognize
                            and obj["width"] * obj["height"]
                            > page.width * page.height * 0.45
                        ):
                            doc.add_paragraph(recognize(img))
    doc.save(dest)
