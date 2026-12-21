"""Rebuild selected native dependencies and validate replacement on isolated wheel copies."""

import argparse
import csv
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCES = {"geos-3.11.4.tar.bz2", "zstd-v1.5.7.tar.gz", "ffmpeg-5.1.6.tar.xz"}
WHEELS = {"pillow", "opencv-python-headless", "shapely", "numpy"}
FFMPEG = ["avutil", "avcodec", "avformat", "swresample", "swscale"]


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def extract(root, cache):
    for index, folder, names in [
        ("backend/worker-linux-amd64.csv", "worker-cache/wheels", WHEELS),
        (
            "docs/w08/distribution/native-sources.csv",
            "w08-native-licenses/sources",
            SOURCES,
        ),
    ]:
        found = set()
        with (ROOT / index).open(encoding="utf8") as stream:
            for row in csv.DictReader(stream):
                name = row.get("package", row["file"])
                if name not in names:
                    continue
                path = cache / folder / row["file"]
                require(digest(path) == row["sha256"], "Changed input " + name)
                if name in WHEELS:
                    with zipfile.ZipFile(path) as wheel:
                        wheel.extractall(root / "wheels")
                else:
                    with tarfile.open(path) as tar:
                        tar.extractall(root / "src", filter="data")
                found.add(name)
        require(found == names, "Missing source or wheel")


def build(root):
    def run(folder, *cmd):
        subprocess.run(
            cmd, cwd=root / folder, check=True, stdout=sys.stderr, timeout=1200
        )

    ff = "src/ffmpeg-5.1.6"
    run(
        ff,
        "./configure",
        "--disable-static",
        "--enable-shared",
        "--enable-parser=mjpeg",
        "--enable-demuxer=mjpeg",
        "--enable-decoder=rawvideo",
        "--enable-encoder=rawvideo",
        "--disable-autodetect",
        "--disable-network",
        "--disable-programs",
        "--disable-doc",
        "--disable-debug",
        "--disable-everything",
        "--disable-avfilter",
        "--disable-avdevice",
        "--enable-encoder=mjpeg",
        "--enable-decoder=mjpeg",
        "--enable-muxer=avi",
        "--enable-demuxer=avi",
        "--enable-protocol=file",
    )
    run(ff, "make", "-j2")
    run("src/zstd-1.5.7/lib", "make", "-j2", "libzstd")
    run(
        ".",
        "cmake",
        "-S",
        "src/geos-3.11.4",
        "-B",
        "geos",
        "-DCMAKE_BUILD_TYPE=Release",
        "-DCMAKE_CXX_FLAGS_RELEASE=-O1 -DNDEBUG",
        "-DBUILD_TESTING=OFF",
        "-DBUILD_BENCHMARKS=OFF",
    )
    run(".", "cmake", "--build", "geos", "-j", "3", "--target", "geos_c")


def probe():
    import ctypes as ct
    import io

    import cv2
    import numpy as np
    import shapely
    from PIL import Image

    frame = np.full((48, 64, 3), [16, 112, 220], dtype=np.uint8)
    out = cv2.VideoWriter(
        "test.avi", cv2.CAP_FFMPEG, cv2.VideoWriter_fourcc(*"MJPG"), 5, (64, 48)
    )
    require(out.isOpened(), "FFmpeg writer unavailable")
    for _ in range(3):
        out.write(frame)
    out.release()
    reader = cv2.VideoCapture("test.avi", cv2.CAP_FFMPEG)
    require(reader.isOpened(), "FFmpeg reader unavailable")
    for _ in range(3):
        ok, image = reader.read()
        require(
            ok
            and image.shape == frame.shape
            and abs(image.astype(int) - frame).max() <= 5,
            "MJPEG content",
        )
    require(not reader.read()[0], "Extra frame")
    reader.release()
    raw = np.arange(4096, dtype=np.uint8).reshape(64, 64)
    f = io.BytesIO()
    Image.fromarray(raw).save(f, format="TIFF", compression="zstd")
    f.seek(0)
    with Image.open(f) as tiff:
        require(
            tiff.tag_v2[259] == 50000 and np.array_equal(np.asarray(tiff), raw),
            "TIFF contents",
        )
    geom = shapely.box(0, 0, 3, 3).intersection(shapely.box(1, 1, 4, 5))
    require(
        geom.area == 4 and geom.is_valid and shapely.from_wkb(geom.wkb).equals(geom),
        "GEOS geometry",
    )
    # Minimal MJPEG builds may have no audio dependency. Test swresample
    # explicitly with mono signed PCM converted to float at the same rate.
    sw = ct.CDLL(
        str(
            next(
                Path(os.environ["PYTHONPATH"]).glob(
                    "opencv_python_headless.libs/libswresample-*.so.*"
                )
            )
        )
    )
    sw.swr_alloc_set_opts.argtypes = [
        ct.c_void_p,
        ct.c_int64,
        ct.c_int,
        ct.c_int,
        ct.c_int64,
        ct.c_int,
        ct.c_int,
        ct.c_int,
        ct.c_void_p,
    ]
    sw.swr_alloc_set_opts.restype = ct.c_void_p
    ctx = ct.c_void_p(sw.swr_alloc_set_opts(None, 4, 3, 8000, 4, 1, 8000, 0, None))
    require(ctx and sw.swr_init(ctx) == 0, "Audio init")
    try:
        pcm = (ct.c_int16 * 4)(0, 16384, -16384, 8192)
        floats = (ct.c_float * 4)()
        count = sw.swr_convert(
            ctx,
            ct.byref(ct.c_void_p(ct.addressof(floats))),
            4,
            ct.byref(ct.c_void_p(ct.addressof(pcm))),
            4,
        )
        require(
            count == 4 and list(floats) == [0.0, 0.5, -0.5, 0.25], "Audio conversion"
        )
    finally:
        sw.swr_free(ct.byref(ctx))
    mapped = {
        line.split()[-1]
        for line in Path("/proc/self/maps").read_text().splitlines()
        if "/" in line
    }
    print(
        json.dumps(
            {
                "pcm_samples": 4,
                "frames": 3,
                "tiff_pixels": 4096,
                "intersection_area": geom.area,
                "geos": shapely.geos_version_string,
                "mapped": sorted(mapped),
            }
        )
    )


def targets(root):
    libs = {
        k: root / "src/ffmpeg-5.1.6" / ("lib" + k) / ("lib" + k + ".so") for k in FFMPEG
    }
    libs.update(
        zstd=root / "src/zstd-1.5.7/lib/libzstd.so",
        geos=root / "geos/lib/libgeos.so",
        geos_c=root / "geos/lib/libgeos_c.so",
    )
    return libs


def compare(root):
    wheels = root / "wheels"
    expected = json.loads((ROOT / "docs/w08/engines/materials.json").read_bytes())[
        "native_libraries"
    ]
    originals = {}
    for key, lib in targets(root).items():
        matches = [
            path for path in expected if Path(path).name.startswith("lib" + key + "-")
        ]
        require(len(matches) == 1, "Unexpected library count")
        path = matches[0]
        require(digest(wheels / path) == expected[path], "Changed original " + key)
        originals[key] = path

    def execute(stage, site):
        env = dict(
            os.environ,
            PYTHONNOUSERSITE="1",
            PYTHONDONTWRITEBYTECODE="1",
            OPENBLAS_NUM_THREADS="1",
            PYTHONPATH=str(site),
            LD_LIBRARY_PATH=":".join(
                str(site / folder)
                for folder in (
                    "shapely.libs",
                    "opencv_python_headless.libs",
                    "pillow.libs",
                )
            ),
        )
        env.pop("LD_PRELOAD", None)
        proc = subprocess.check_output(
            [sys.executable, "-S", __file__, "probe"],
            cwd=stage,
            env=env,
            text=True,
            timeout=45,
        )
        row = json.loads(proc)
        loaded = {Path(p) for p in row.pop("mapped")}
        for key, name in originals.items():
            candidates = {
                p
                for p in loaded
                if p.name.startswith(("lib" + key + "-", "lib" + key + ".so"))
            }
            require(
                candidates == {site / name},
                "Wrong loaded file " + key + " " + str(candidates),
            )
        return row

    with tempfile.TemporaryDirectory(dir=root) as temp:
        stage = Path(temp)
        base = execute(stage, wheels)
        site = stage / "copy"
        shutil.copytree(wheels, site)
        items = {}
        for key, lib in targets(root).items():
            name = originals[key]
            dest = site / name
            shutil.copyfile(lib, dest)
            sha = digest(dest)
            require(sha != expected[name], "Unchanged " + key)
            items[name] = {"original": expected[name], "rebuilt": sha}
        # The rebuilt libgeos_c links the upstream SONAME, not the wheel alias.
        alias = site / "shapely.libs/libgeos.so.3.11.4"
        alias.symlink_to(Path(originals["geos"]).name)
        value = execute(stage, site)
        alias.unlink()
        require(value == base, "Different results")
        for name in originals.values():
            shutil.copyfile(wheels / name, site / name)
            require(digest(site / name) == expected[name], "Rollback mismatch")
        require(execute(stage, site) == base, "Rollback test failed")
    return {
        "scope": "isolated_wheel_copies",
        "libraries": items,
        "checks": base,
        "all_mapping_checks": True,
        "restored": True,
        "distribution_approved": False,
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["probe"]:
        probe()
    else:
        cli = argparse.ArgumentParser(description=__doc__)
        cli.add_argument("folder", type=Path)
        cli.add_argument("--cache", type=Path)
        args = cli.parse_args()
        folder = args.folder.resolve()
        if args.cache:
            folder.mkdir(mode=0o700)
            extract(folder, args.cache)
            build(folder)
        print(json.dumps(compare(folder), indent=2))
