"""Page numbers are one-based at the API and zero-based in the converters."""

from io import BytesIO
from math import ceil
from shutil import copyfile
from zipfile import ZipFile

from pypdf import PdfReader, PdfWriter

MAX_PAGES = 100


def pages(spec, count):
    if not spec:
        return [range(count)]
    groups = []
    total = 0
    for piece in spec.split(","):
        endpoints = piece.split("-")
        start, end = int(endpoints[0]), int(endpoints[-1])
        if not 1 <= start <= end <= count:
            raise SystemExit(7)
        total += end - start + 1
        if total > MAX_PAGES:
            raise OverflowError
        groups.append(range(start - 1, end))
    return groups


def render(page):
    scale = 150 / 72
    width, height = page.get_size()
    if ceil(width * scale) * ceil(height * scale) > 24000000:
        raise OverflowError
    return page.render(scale=scale).to_pil().copy()


def images(source, output):
    import pypdfium2 as pdfium

    with pdfium.PdfDocument(source) as doc, ZipFile(output, "x") as archive:
        if not 1 <= len(doc) <= MAX_PAGES:
            raise OverflowError
        for i, page in enumerate(doc, 1):
            with archive.open(f"page-{i:03}.png", "w") as dest:
                render(page).save(dest, "PNG")
            page.close()


def process(tool, params, ext, inputs, output):
    readers = []
    total = 0
    for i, path in enumerate(inputs, 1):
        doc = PdfReader(path)
        if doc.is_encrypted:
            raise SystemExit(6)
        if not len(doc.pages):
            raise ValueError
        total += len(doc.pages)
        if total > MAX_PAGES:
            raise OverflowError
        readers.append(doc)
        if i < len(inputs):
            print(i, flush=True)
    if tool == "pdf-to-image":
        return images(inputs[0], output)
    if tool == "pdf-to-word":
        from .layout import to_word

        if total > (10 if params["ocr"] else 50):
            raise OverflowError
        return to_word(inputs[0], output, params["ocr"])
    writer = PdfWriter()
    if tool == "pdf-merge":
        for reader in readers:
            writer.append(reader)
    elif tool == "pdf-split":
        groups = pages(params["pages"], total)
        if ext == "zip":
            with ZipFile(output, "x") as archive:
                for i, group in enumerate(groups, 1):
                    part = PdfWriter()
                    part.append(doc, pages=list(group))
                    buf = BytesIO()
                    part.write(buf)
                    archive.writestr(f"part-{i:03}.pdf", buf.getvalue())
            return
        writer.append(doc, pages=list(groups[0]))
    elif tool in ("pdf-rotate", "pdf-compress"):
        writer.clone_document_from_reader(doc)
        if tool == "pdf-rotate":
            for n in {i for group in pages(params["pages"], total) for i in group}:
                writer.pages[n].rotate(params["angle"])
        else:
            for page in writer.pages:
                page.compress_content_streams()
    else:
        raise ValueError
    with output.open("xb") as dest:
        writer.write(dest)
    if tool == "pdf-compress" and output.stat().st_size >= inputs[0].stat().st_size:
        copyfile(inputs[0], output)
