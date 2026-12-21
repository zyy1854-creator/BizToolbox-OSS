"""Validate the RapidOCR wheel's registered models and notice before loading code."""

import hashlib
from importlib import metadata
from pathlib import Path

MODELS = {
    "ch_ppocr_mobile_v2.0_cls_mobile.onnx": "e47acedf663230f8863ff1ab0e64dd2d82b838fceb5957146dab185a89d6215c",
    "PP-OCRv6_det_small.onnx": "090f04abcd9d9a7498bc4ebf677e4cb9bdce1fe4197ddb7e529f1ef44e1ff94f",
    "PP-OCRv6_rec_small.onnx": "6f327246b50388f3c176ae304bd95767ea6dc0c9ae92153ef8cbe210b3c14884",
}
NOTICES = {
    "LICENSE": "3e0af25fdd06aa9586ae97adb00ea927ebe5a3805ac77d2d3a81ce5f55693333",
    "MODEL_LICENSES.md": "7eb62bd5765467f8b6f1b610054b414c0e21cb9e32b1b70fb487b13363e6798a",
}
REGISTRY = "90e0159dead16c21adbf000014a46043c981ae097f041d92d8b19a52c2f2ed9a"


def matches(path, expected):
    if path.is_symlink():
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == expected


def ready():
    try:
        dist = metadata.distribution("rapidocr")
        if dist.version != "3.10.1":
            return False
        root = Path(dist.locate_file("rapidocr"))
        models = root / "models"
        licenses = Path(dist.locate_file("rapidocr-3.10.1.dist-info/licenses"))
        return (
            {p.name for p in models.glob("*.onnx")} == MODELS.keys()
            and matches(root / "default_models.yaml", REGISTRY)
            and all(matches(licenses / file, sha) for file, sha in NOTICES.items())
            and all(matches(models / file, sha) for file, sha in MODELS.items())
        )
    except (OSError, metadata.PackageNotFoundError):
        return False


if __name__ == "__main__" and not ready():
    raise SystemExit("RapidOCR package, registry, notice or models missing or changed")
