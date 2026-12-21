"""Exercise one additional native library per fresh interpreter and wheel copy."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve()
BASE = HERE.parents[2] / "docs/w08"


def check(ok, label):
    if not ok:
        raise ValueError(label)


def digest(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def exercise(name):
    import ctypes as ct
    import io

    folder, key = name.split("/")
    lib = key.split("-")[0]
    if folder.startswith("opencv") and lib == "libquadmath":
        # Both wheels carry the same SONAME. Load the OpenCV dependency
        # chain before the NumPy import can claim that name.
        ct.CDLL(
            str(
                next(
                    (Path(os.environ["PYTHONPATH"]) / folder).glob("libgfortran-*.so.*")
                )
            )
        )
    if folder.startswith("pillow"):
        from PIL import Image, ImageCms, ImageFont

        image = Image.new("RGB", (64, 64), (120, 60, 30))

        def image_test(fmt, **options):
            stream = io.BytesIO()
            image.save(stream, format=fmt, **options)
            stream.seek(0)
            with Image.open(stream) as decoded:
                check(
                    decoded.size == image.size
                    and max(
                        abs(v - w)
                        for v, w in zip(
                            decoded.convert("RGB").getpixel((32, 32)),
                            (120, 60, 30),
                            strict=True,
                        )
                    )
                    <= 6,
                    "image mismatch",
                )

        if lib in (
            "libfreetype",
            "libharfbuzz",
            "libbrotlicommon",
            "libbrotlidec",
            "libpng16",
        ):
            font = ImageFont.truetype(
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 16
            )
            check(font.getmask("Test").getbbox(), "font rendering")
        elif lib == "liblcms2":
            p = ImageCms.createProfile("sRGB")
            check(
                ImageCms.profileToProfile(image, p, p).tobytes() == image.tobytes(),
                "ICC",
            )
        elif lib == "libavif":
            image_test("AVIF", quality=90, max_threads=1)
        elif lib == "libjpeg":
            image_test("JPEG", quality=95)
        elif lib == "libopenjp2":
            image_test("JPEG2000")
        elif lib in ("libtiff", "liblzma"):
            image_test("TIFF", compression="lzma")
        elif lib in ("libxcb", "libXau"):
            check(Image.core.HAVE_XCB, "XCB availability")
        else:
            image_test("WEBP", lossless=True)
    else:
        import numpy as np

        if folder == "numpy.libs":
            a = np.array([[2.0, 1.0], [1.0, 2.0]])
            check(
                np.allclose(np.linalg.solve(a, [3.0, 3.0]), [1.0, 1.0]), "linear solve"
            )
        else:
            import cv2

            a = np.arange(4096, dtype=np.uint8).reshape(64, 64)
            ok, data = cv2.imencode(".png", a)
            check(ok and np.array_equal(cv2.imdecode(data, 0), a), "PNG")
            check(cv2.gemm(a.astype(float), np.eye(64), 1, None, 0)[0, 1] == 1, "GEMM")
    path = Path(os.environ["PYTHONPATH"]) / name
    loaded = {
        line.split()[-1] for line in Path("/proc/self/maps").read_text().splitlines()
    }
    check(str(path) in loaded, "not mapped")
    if lib == "libvpx":
        check(ct.CDLL(str(path)).vpx_codec_version() > 0, "vpx version")
    if lib == "libcrypto":
        check(ct.CDLL(str(path)).OpenSSL_version_num() > 0, "OpenSSL version")
    if lib == "libssl":
        ssl = ct.CDLL(str(path))
        ssl.TLS_method.restype = ct.c_void_p
        check(ssl.TLS_method(), "OpenSSL method")


def choices(root, name):
    group, filename = name.split("/")
    lib = filename.split("-")[0]
    extra = root / "extra"
    if lib in ("libssl", "libcrypto"):
        return [extra / "openssl-OpenSSL_1_1_1w" / (lib + ".so")]
    if lib == "libvpx":
        return [extra / "libvpx-1.15.0/libvpx.so", root / "alternates" / group / lib]
    if lib == "libavif":
        return [extra / "libavif-1.4.2/out/libavif.so"]
    if lib in ("libwebp", "libwebpmux", "libwebpdemux", "libsharpyuv"):
        return [extra / "libwebp-1.6.0/out" / (lib + ".so")]
    if lib == "libopenblas64_p":
        pattern = "libopenblas64p-*.so"
    elif lib == "libopenblas":
        pattern = "libopenblasp-*.so"
    else:
        pattern = lib + ".so." + filename.split(".so.")[1].split(".")[0] + "*"
    files = [
        f for f in (root / "deps").rglob(pattern) if f.is_file() and not f.is_symlink()
    ]
    check(len(files) == 1, "No unique replacement " + lib)
    fallback = root / "alternates" / group / lib
    if fallback.is_file():
        files.append(fallback)
    if lib == "libharfbuzz":
        files.append(fallback.with_name("libharfbuzz-rebuilt"))
    return files


def probe(copy, name):
    env = {
        "PYTHONPATH": str(copy),
        "PYTHONDONTWRITEBYTECODE": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "LD_LIBRARY_PATH": str(copy / name.split("/")[0])
        + ":"
        + str(copy.parent / "support"),
        "PATH": "/usr/bin:/bin",
        "LC_ALL": "C.UTF-8",
    }
    proc = subprocess.run(
        [sys.executable, "-S", HERE, "--test", name],
        cwd=copy.parent,
        env=env,
        capture_output=True,
        check=False,
        text=True,
        timeout=30,
    )
    if proc.returncode:
        lines = proc.stderr.replace(str(copy), "<wheel>").splitlines()
        return next(
            (s for s in lines if "undefined symbol" in s),
            lines[-1] if lines else str(proc.returncode),
        )[:260]
    return None


def run(root):
    prior = json.loads((BASE / "round10/replacement.json").read_bytes())["libraries"]
    locks = json.loads((BASE / "engines/materials.json").read_bytes())[
        "native_libraries"
    ]
    check(
        len(locks) == 35
        and len(prior) == 8
        and prior.keys() <= locks.keys()
        and all(row["original"] == locks[name] for name, row in prior.items()),
        "Unexpected group trial inventory",
    )
    results = {}
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        copy = Path(tmp) / "wheels"
        shutil.copytree(root / "wheels", copy)
        support = copy.parent / "support"
        support.mkdir()
        (support / "libgfortran.so.5").symlink_to(
            next((root / "deps").rglob("libgfortran.so.5.0.0"))
        )
        for name, h in locks.items():
            if name in prior:
                continue
            target = copy / name
            check(digest(target) == h, "unexpected initial digest")
            original = probe(copy, name)
            check(not original, f"baseline failure {name}: {original}")
            tests = []
            for candidate in choices(root, name):
                shutil.copyfile(candidate, target)
                sha = digest(target)
                check(sha != h, "unchanged replacement " + name)
                error = probe(copy, name)
                tests.append(
                    {
                        "source": candidate.relative_to(root).as_posix(),
                        "sha256": sha,
                        "error": error,
                    }
                )
                if error and name.split("/")[-1].startswith(("libssl-", "libtiff-")):
                    pattern, alias = (
                        ("libcrypto-*", "libcrypto.so.1.1")
                        if "/libssl-" in name
                        else ("libjpeg-*", "libjpeg.so.62")
                    )
                    link = support / alias
                    link.symlink_to(next(target.parent.glob(pattern)))
                    error = probe(copy, name)
                    link.unlink()
                    tests.append(
                        {
                            "source": candidate.relative_to(root).as_posix(),
                            "alias": alias,
                            "sha256": sha,
                            "error": error,
                        }
                    )
                print(name, error, file=sys.stderr, flush=True)
                shutil.copyfile(root / "wheels" / name, target)
                check(digest(target) == h and not probe(copy, name), "rollback failure")
                if not error:
                    break
            results[name] = tests
    return {
        "scope": "isolated_single_library",
        "distribution_approved": False,
        "restored": True,
        "tested": len(results),
        "passed": sum(not tests[-1]["error"] for tests in results.values()),
        "libraries": results,
    }


if __name__ == "__main__":
    if sys.argv[1:2] == ["--test"]:
        exercise(sys.argv[2])
    else:
        cli = argparse.ArgumentParser(description=__doc__)
        cli.add_argument("root", type=Path)
        report = run(cli.parse_args().root.resolve())
        print(json.dumps(report, indent=2))
        raise SystemExit(report["passed"] != report["tested"])
