"""Single-use image decoder. Invoked in isolated mode, without app imports."""

import errno
import sys
from io import BytesIO
from pathlib import Path


def convert(inputs, output):
    from PIL import Image, ImageOps
    from pypdf import PdfWriter

    writer = PdfWriter()
    total = 0
    for i, source in enumerate(inputs, 1):
        with Image.open(source, formats=["PNG", "JPEG"]) as image:
            pixels = image.width * image.height
            total += pixels
            if (
                pixels > 24_000_000
                or total > 100_000_000
                or getattr(image, "n_frames", 1) != 1
            ):
                raise OverflowError()
            image.load()
            image = ImageOps.exif_transpose(image)
            rgba = image.convert("RGBA")
            page = Image.new("RGB", image.size, "white")
            page.paste(rgba, mask=rgba.getchannel("A"))
            # Do not carry source paths, metadata or EXIF into the result.
            with BytesIO() as buf:
                page.save(buf, format="PDF", resolution=144, quality=95)
                buf.seek(0)
                writer.append(buf)
            del rgba, page, image
        print(i, flush=True)
    with Path(output).open("xb") as stream:
        writer.write(stream)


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
    try:
        convert(sys.argv[2:], sys.argv[1])
    except (OverflowError, MemoryError):
        sys.exit(3)
    except OSError as exc:
        if exc.errno == errno.EFBIG:
            sys.exit(3)
        sys.exit(4 if exc.errno in (errno.ENOSPC, getattr(errno, "EDQUOT", 122)) else 2)
    except (ValueError, SyntaxError, TypeError, EOFError, IndexError):
        sys.exit(2)
