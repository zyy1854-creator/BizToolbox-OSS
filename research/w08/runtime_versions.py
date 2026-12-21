"""Probe the audited Worker only, without mounts or networking."""

import ctypes
import json
from pathlib import Path

import cv2
import numpy
from PIL import features


def version(path, symbol, *args):
    query = getattr(ctypes.CDLL(str(path)), symbol)
    query.restype = ctypes.c_char_p
    return query(*args).decode()


root = Path(numpy.__file__).resolve().parents[1]
output = {
    "pillow": {name: features.version(name) for name in features.get_supported()},
    "opencv": cv2.__version__,
    "numpy": numpy.__version__,
    "linked": {},
}
for pattern, symbol in (
    ("liblzma-", "lzma_version_string"),
    ("libavif-", "avifVersion"),
    ("libzstd-", "ZSTD_versionString"),
    ("libharfbuzz-", "hb_version_string"),
    ("libvpx-", "vpx_codec_version_str"),
    ("libopenjp2-", "opj_version"),
    ("libopenblas64_", "openblas_get_config64_"),
    ("libopenblas-", "openblas_get_config"),
):
    for item in root.glob("*.libs/" + pattern + "*.so*"):
        output["linked"][str(item.relative_to(root))] = version(item, symbol)
for item in root.glob("*.libs/libpng16-*.so*"):
    output["linked"][str(item.relative_to(root))] = version(
        item, "png_get_libpng_ver", None
    )
for item in root.glob("*.libs/libbrotlidec-*.so*"):
    number = ctypes.CDLL(str(item)).BrotliDecoderVersion()
    output["linked"][str(item.relative_to(root))] = (
        f"{number >> 24}.{number >> 12 & 4095}.{number & 4095}"
    )
print(json.dumps(output, indent=2, sort_keys=True))
