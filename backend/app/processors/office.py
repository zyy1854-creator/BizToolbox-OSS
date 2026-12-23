"""Only non-macro OOXML is accepted. Never extract client paths."""

import shutil
import subprocess
from pathlib import Path
from zipfile import ZipFile

from lxml import etree


def check_package(source, main):
    with ZipFile(source) as package:
        files = package.infolist()
        if len(files) > 4096 or sum(f.file_size for f in files) > 100 * 1024**2:
            raise OverflowError
        if main not in package.namelist() or len(set(package.namelist())) != len(files):
            raise ValueError
        for f in files:
            name = f.filename.lower()
            if name.endswith(".bin") or "/embeddings/" in name or "activex" in name:
                raise SystemExit(12)
            if not name.endswith((".xml", ".rels")):
                continue
            raw = package.read(f)
            if b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
                raise SystemExit(12)
            if (
                name.endswith(".rels")
                or name == "[content_types].xml"
                or name.startswith("word/")
            ):
                root = etree.fromstring(
                    raw, parser=etree.XMLParser(resolve_entities=False, no_network=True)
                )
                if root.getroottree().docinfo.doctype:
                    raise SystemExit(12)
                for node in root.iter():
                    if (
                        node.get("TargetMode", "").lower() == "external"
                        or "macroenabled" in node.get("ContentType", "").lower()
                    ):
                        raise SystemExit(12)
                    if isinstance(node.tag, str) and node.tag.endswith(
                        ("}instrText", "}fldSimple", "}altChunk")
                    ):
                        raise SystemExit(12)


def word_pdf(source, output):
    check_package(source, "word/document.xml")
    program = shutil.which("soffice")
    if not program or not shutil.which("fc-list"):
        raise SystemExit(9)
    try:
        if not subprocess.check_output(["fc-list", ":lang=zh"], timeout=5).strip():
            raise SystemExit(9)
    except (subprocess.SubprocessError, OSError) as exc:
        raise SystemExit(9) from exc
    work = Path.cwd()
    shutil.copyfile(source, "source.docx")
    args = [
        program,
        "-env:UserInstallation=" + (work / "profile").as_uri(),
        "--headless",
        "--norestore",
        "--convert-to",
        "pdf",
        "--outdir",
        str(work),
        str(work / "source.docx"),
    ]
    for _ in range(2):
        try:
            result = subprocess.run(
                args,
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=95,
            )
        except subprocess.TimeoutExpired as exc:
            raise SystemExit(13) from exc
        except OSError as exc:
            raise SystemExit(9) from exc
        if result.returncode != 81:
            break
    if result.returncode:
        raise SystemExit(9)
    from pypdf import PdfReader

    pdf = work / "source.pdf"
    if not 1 <= len(PdfReader(pdf).pages) <= 100:
        raise OverflowError
    shutil.copyfile(pdf, output)
