"""Public converters. IDs, input types and options never select executable paths."""

import re

MIME = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "xls": "application/vnd.ms-excel",
    "zip": "application/zip",
}
SIGNATURE = {
    "png": bytes.fromhex("89504e470d0a1a0a"),
    "jpg": bytes.fromhex("ffd8ff"),
    "pdf": b"%PDF-",
    "docx": b"PK\x03\x04",
    "xlsx": b"PK\x03\x04",
    "xls": bytes.fromhex("d0cf11e0a1b11ae1"),
}
# Allowed extensions, minimum and maximum batch, output, explicit defaults.
TOOLS = {
    "image-to-pdf": (("png", "jpg"), 1, 30, "pdf", {}),
    "pdf-merge": (("pdf",), 2, 30, "pdf", {}),
    "pdf-split": (("pdf",), 1, 1, "pdf", {"pages": "1"}),
    "pdf-compress": (("pdf",), 1, 1, "pdf", {}),
    "pdf-to-image": (("pdf",), 1, 1, "zip", {}),
    "pdf-rotate": (("pdf",), 1, 1, "pdf", {"pages": "", "angle": 90}),
    "pdf-to-word": (("pdf",), 1, 1, "docx", {"ocr": False}),
    "word-to-pdf": (("docx",), 1, 1, "pdf", {}),
    "excel-merge": (("xlsx",), 1, 30, "xlsx", {"sheets": "all"}),
    "excel-split": (("xlsx",), 1, 1, "zip", {}),
    "excel-convert": (("xls", "xlsx"), 1, 1, "xlsx", {}),
}


def options(tool, params, count):
    _, low, high, _, defaults = TOOLS[tool]
    if not low <= count <= high or params.keys() - defaults.keys():
        raise ValueError
    opts = defaults | params
    if any(type(opts[k]) is not type(v) for k, v in defaults.items()):
        raise ValueError
    if opts.get("angle", 90) not in (90, 180, 270) or opts.get("sheets", "all") not in (
        "all",
        "first",
    ):
        raise ValueError
    pages = opts.get("pages", "")
    if (pages or tool == "pdf-split") and (
        len(pages) > 512
        or not all(
            re.fullmatch(r"[1-9][0-9]{0,3}(-[1-9][0-9]{0,3})?", part)
            for part in pages.split(",")
        )
    ):
        raise ValueError
    return opts


def extension(tool, params, source):
    if tool == "pdf-split" and "," in params["pages"]:
        return "zip"
    if tool == "excel-convert" and source == MIME["xlsx"]:
        return "xls"
    return TOOLS[tool][3]
