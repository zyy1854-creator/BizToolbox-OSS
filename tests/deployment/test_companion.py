"""R7 offline notice, layer and material archive regressions."""

import io
import tarfile
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from research.w08 import companion
from research.w08 import release_notices as notices


class MaterialChecks(unittest.TestCase):
    def test_release_scope_and_cache_coverage(self):
        report = notices.read("round9/report.json")
        self.assertFalse(report["distribution_approved"])
        self.assertEqual(
            report["manifest_sha256"],
            notices.read("candidate/report.json")["manifest_sha256"],
        )
        matrix, counts = companion.coverage()
        self.assertEqual(
            matrix,
            (notices.BASE / "round9/system-coverage.csv")
            .read_bytes()
            .replace(b"\r\n", b"\n"),
        )
        for k, value in counts.items():
            self.assertEqual(report[k], value)
        self.assertEqual(counts["missing_versions"], 204)
        inventory = notices.inventory()
        self.assertEqual(Counter(r["kind"] for r in inventory), report["references"])
        self.assertEqual(
            {r["path"] for r in inventory if r["kind"] == "office"},
            {"usr/lib/libreoffice/NOTICE", "usr/lib/libreoffice/LICENSE.html"},
        )
        self.assertEqual(
            {k: r["sha256"] for k, r in report["models"].items()},
            notices.read("engines/materials.json")["models"],
        )
        self.assertEqual(report["asset_count"], 46)

    def test_whiteout_and_symlink(self):
        fs = {
            "doc/retired": b"old",
            "doc/all/removed": b"old",
            "doc/copy": b"notice",
            "doc/unrelated": b"keep",
        }
        raw = io.BytesIO()
        with tarfile.open(fileobj=raw, mode="w") as archive:
            for name in ("doc/.wh.retired", "doc/all/.wh..wh..opq"):
                archive.addfile(tarfile.TarInfo(name))
            alias = tarfile.TarInfo("doc/all/current")
            alias.type = tarfile.SYMTYPE
            alias.linkname = "../copy"
            archive.addfile(alias)
        raw.seek(0)
        notices.merge(fs, notices.selected(raw, set()))
        self.assertEqual(notices.resolve(fs, "doc/all/current"), b"notice")
        self.assertEqual(notices.resolve(fs, "doc/unrelated"), b"keep")
        for name in ("doc/all/removed", "doc/retired"):
            with self.assertRaisesRegex(ValueError, "Missing"):
                notices.resolve(fs, name)
        with self.assertRaisesRegex(ValueError, "links"):
            notices.resolve({"loop": "loop"}, "loop")

    def test_model_attribution(self):
        h = "1" * 64
        url = "https://example.org/model.onnx"
        registry = f"model_dir: {url}\n SHA256: {h}".encode()
        line = f"| model.onnx | {h} | {url} |".encode()
        models = {"model.onnx": h}
        self.assertEqual(
            notices.check_models(registry, line, models)["model.onnx"]["source"], url
        )
        for bad, notice in [
            (registry, b""),
            (registry, line.replace(b"example", b"other")),
            (registry.replace(b"111", b"222"), line),
            (registry + b"\n" + registry.replace(b"example", b"other"), line),
        ]:
            with self.assertRaises(ValueError):
                notices.check_models(bad, notice, models)

    def test_content_check_even_with_matching_outer_hash(self):
        with tempfile.TemporaryDirectory() as temp:
            archive = Path(temp) / "check.tar"
            data = {"file.txt": b"original notice"}
            sums = companion.write(archive, data)
            original = archive.read_bytes()
            expected = notices.digest(original)
            self.assertEqual(companion.check(archive, expected), sums)
            with self.assertRaises(FileExistsError):
                companion.write(archive, data)
            changed = original.replace(b"original notice", b"tampered notice")
            archive.write_bytes(changed)
            with self.assertRaisesRegex(ValueError, "Digest mismatch"):
                companion.check(archive, expected)
            with self.assertRaisesRegex(ValueError, "Member digest mismatch"):
                companion.check(archive, notices.digest(changed))

    def test_unsafe_and_missing_members(self):
        with tempfile.TemporaryDirectory() as temp:
            archive = Path(temp) / "check.tar"
            for names in (["../outside"], ["entry", "entry"], ["file"]):
                with tarfile.open(archive, "w") as tar:
                    for name in names:
                        tar.addfile(tarfile.TarInfo(name))
                with self.assertRaises(ValueError):
                    companion.check(archive, notices.digest(archive.read_bytes()))
            archive2 = Path(temp) / "missing.tar"
            with self.assertRaisesRegex(ValueError, "Invalid source"):
                companion.write(archive2, {"item": (Path(temp) / "missing", "0" * 64)})
