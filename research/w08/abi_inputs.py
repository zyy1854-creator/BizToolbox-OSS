"""Read only pinned packages for the offline ABI experiments."""

import json
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

from research.w08.companion import rows
from research.w08.provenance import rpm_contents
from research.w08.replace_libs import digest, require


def unpack(root):
    root = Path(root)
    for r in json.loads(Path("docs/w08/round10/debs.json").read_bytes()):
        p = Path(".local") / r["cache"] / r["file"]
        require(digest(p) == r["sha256"], "Changed deb")
        subprocess.run(["dpkg-deb", "-x", p, root / "deps" / r["package"]], check=True)
    r = next(
        r
        for r in rows("provenance/sources.csv")
        if r["file"].startswith("libgfortran-")
    )
    p = Path(".local/w08-native-supplement/packages") / r["file"]
    require(digest(p) == r["sha256"], "Changed rpm")
    for name, body in rpm_contents(p):
        if "libgfortran.so.3." in name and body.startswith(b"\x7fELF"):
            (root / "deps/libgfortran.so.3").write_bytes(body)

    destination = root
    root = Path.cwd()
    for lock, cache in [
        ("distribution/native-sources.csv", "w08-native-licenses/sources"),
        ("provenance/sources.csv", "w08-native-supplement/packages"),
    ]:
        for r in rows(lock):
            if r["file"] not in [
                "brotli-v1.2.0.tar.gz",
                "libjpeg-turbo-3.2.0.tar.gz",
                "freetype-ver-2-14-3.tar.gz",
                "harfbuzz-14.5.0.tar.gz",
                "libvpx-v1.15.0.tar.gz",
                "libwebp-v1.6.0.tar.gz",
                "openssl-1.1.1w.tar.gz",
                "libavif-v1.4.2.tar.gz",
            ]:
                continue
            p = root / ".local" / cache / r["file"]
            require(digest(p) == r["sha256"], "Source digest mismatch")
            with tarfile.open(p) as t:
                t.extractall(destination / "extra", filter="data")
    p = Path(".local/blas90.whl")
    require(
        digest(p) == "7215847ce88a85ce39baf9e89070cb860c98fdddacbaa6c0da3ffb31b3350bd5",
        "Unexpected donor",
    )
    target = destination / "alternates/numpy.libs/libopenblas64_p"
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(p) as z:
        (k,) = [n for n in z.namelist() if n.startswith("numpy.libs/libopenblas")]
        print(k, file=sys.stderr)
        target.write_bytes(z.read(k))


if __name__ == "__main__":
    unpack(sys.argv[1])
