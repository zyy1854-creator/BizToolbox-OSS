"""One-shot process, isolated working directory and an allowlisted dispatch."""

import errno
import json
import sys
from pathlib import Path


def convert(tool, params, ext, inputs, output):
    if tool.startswith("excel-"):
        from app.processors.sheets import spreadsheet

        spreadsheet(tool, params, ext, inputs, output)
    elif tool == "word-to-pdf":
        from app.processors.office import word_pdf

        word_pdf(inputs[0], output)
    else:
        from app.processors.pdf import process

        process(tool, params, ext, inputs, output)


if __name__ == "__main__":
    if sys.platform == "linux":
        import resource

        for name, limit in (
            ("CPU", 90),
            ("AS", 1024**3),
            ("FSIZE", 128 * 1024**2),
            ("NOFILE", 64),
            ("CORE", 0),
        ):
            resource.setrlimit(getattr(resource, "RLIMIT_" + name), (limit, limit))
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from pypdf.errors import LimitReachedError

    try:
        tool, params, ext = json.loads(Path("options.json").read_text("utf-8"))
        convert(tool, params, ext, list(map(Path, sys.argv[2:])), Path(sys.argv[1]))
    except (OverflowError, MemoryError, LimitReachedError):
        sys.exit(3)
    except OSError as exc:
        if exc.errno == errno.EFBIG:
            sys.exit(3)
        sys.exit(4 if exc.errno in (errno.ENOSPC, getattr(errno, "EDQUOT", 122)) else 5)
    except Exception:  # noqa: BLE001 - parser exceptions must not expose document contents
        sys.exit(5)
