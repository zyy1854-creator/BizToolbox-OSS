"""Check public scope selection and R8 build gates without an engine or network."""

import io
import json
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from research.w08 import build_offline as build
from research.w08 import prepare_offline as prep
from research.w08 import release_scan as scanner
from research.w08 import release_scope as scope
from research.w08.release_notices import digest


class ScopeTests(unittest.TestCase):
    def test_document_destinations_stay_in_review_copy(self):
        source = {"docs/index.md": b"[tool](../client/README.md)"}
        with self.assertRaisesRegex(ValueError, "Unresolved"):
            scope.verify_links(source)
        scope.verify_links({**source, "client/README.md": b"# client"})

    def test_path_rules_and_no_implicit_additions(self):
        for name in ("../x", "/x", "a//x", "a/./x", "a\\b", "c:/x", "a/\n"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                scope.validate(name)
        self.assertEqual(scope.decision("backend/app/new.py", set())[0], "review")
        self.assertEqual(scope.decision("docs/w03/sample.png", set())[0], "internal")
        self.assertEqual(scope.decision(".env", set())[0], "blocked")
        for entry in (
            ".env",
            "backend/x.pem",
            "frontend/dist/app.js",
            "docs/x.png",
            "docs/w08/round12/scan.json",
        ):
            with self.assertRaisesRegex(ValueError, "restricted"):
                scope.select({scope.LIST: entry.encode(), entry: b""})

    def test_reviewed_contact_hash_is_required(self):
        fake = b"https://user:" + b"example-abcdefgh" + b"@" + b"example.invalid"
        self.assertIn("credential_url", scanner.inspect_text("file", fake))
        with (
            patch.object(
                scope.scan, "scan", return_value={"history": [], "worktree": []}
            ),
            patch.object(scope.subprocess, "check_output", return_value=b"1"),
        ):
            result = scope.inspect({"backend/tests/test_library.py": fake}, set(), None)
        self.assertEqual(result["unresolved"], 1)
        self.assertNotIn("example-abcdefgh", json.dumps(result))

    def test_reject_active_or_external_spreadsheet(self):
        for name, content in [
            ("xl/table.xml", b"<row><f>1</f></row>"),
            ("_rels/.rels", b'<Relationship TargetMode="External"/>'),
            ("xl/vbaProject.bin", b"code"),
            ("docProps/core.xml", b"metadata"),
        ]:
            data = io.BytesIO()
            with zipfile.ZipFile(data, "w") as book:
                book.writestr(name, content)
            with self.assertRaises(ValueError):
                scanner.inspect_text("file.xlsx", data.getvalue())

    def test_deterministic_export(self):
        with tempfile.TemporaryDirectory() as temp:
            folders = [Path(temp) / name for name in ("a", "b")]
            for parent in folders:
                parent.mkdir()
                scope.write_tree(
                    parent / "source", {"one.txt": b"one", "dir/two.txt": b"two"}
                )
                self.assertEqual((parent / "source/dir/two.txt").read_bytes(), b"two")
            self.assertEqual(
                *(p.joinpath("source-review.tar").read_bytes() for p in folders)
            )


def tar_bytes(items):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w") as tar:
        for name, body in items.items():
            member = tarfile.TarInfo(name)
            member.size = len(body)
            tar.addfile(member, io.BytesIO(body))
    return stream.getvalue()


class BuildChecks(unittest.TestCase):
    def test_current_credits_preserve_all_attributions(self):
        current = (scope.ROOT / prep.CREDITS).read_bytes().replace(b"\r\n", b"\n")
        old = b"Old heading\n" + current.partition(b"\n")[2]
        self.assertEqual(prep.verified_credits(current, old), current)
        for bad in (old, current[:-10], current + b"new text"):
            with self.assertRaisesRegex(ValueError, "acknowledgments"):
                prep.verified_credits(bad, old)

    def test_disallow_floating_tags(self):
        files = {
            name: (scope.ROOT / name).read_bytes()
            for name in ("backend/Dockerfile", "frontend/Dockerfile", "compose.yaml")
        }
        self.assertEqual(len(prep.pins(files)), 4)
        files["frontend/Dockerfile"] = b"FROM node:latest AS build"
        with self.assertRaisesRegex(ValueError, "Unpinned"):
            prep.pins(files)

    def test_reject_mismatches_before_cache_commands(self):
        with (
            tempfile.TemporaryDirectory() as temp,
            patch.object(prep, "verify_caches") as verify,
        ):
            root = Path(temp)
            context = root / "context"
            context.mkdir()
            (context / "Dockerfile").write_text("data", encoding="ascii")
            plan = {
                "platform": "linux/amd64",
                "distribution_approved": False,
                "files": prep.hash_tree(context),
            }
            (root / "plan.json").write_text(json.dumps(plan), encoding="ascii")
            stamp = prep.sha(root / "plan.json")
            with self.assertRaisesRegex(ValueError, "Digest"):
                prep.verify_stage(root, root, "0" * 64)
            (context / ".env").write_bytes(b"")
            with self.assertRaisesRegex(ValueError, "context"):
                prep.verify_stage(root, root, stamp)
            verify.assert_not_called()

    def test_dry_run_never_calls_docker(self):
        with (
            patch.object(
                build,
                "verify_stage",
                return_value={"base_images": {}, "target": "W08-R8.1"},
            ),
            patch.object(build.subprocess, "check_output") as call,
            patch("builtins.print"),
        ):
            build.build(Path("."), Path("."), "a" * 64, None, None, None)
            call.assert_not_called()
        steps = build.commands(Path("."), "test")
        for cmd in steps[:3]:
            self.assertTrue(
                {
                    "--network=none",
                    "--pull=false",
                    "OFFLINE_BUILD=1",
                    "--platform=linux/amd64",
                }
                <= set(cmd)
            )
        self.assertIn("WITH_OFFICE=1", steps[1])
        self.assertIn("WITH_OCR=1", steps[1])

    def test_exported_image_verification(self):
        files = {
            "checks/web.txt": digest(b"correct"),
            "backend/notices/a.txt": digest(b"credit"),
            "backend/app/main.py": digest(b""),
        }
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            members = {}
            ids = {}
            records = []
            for svc in ("api", "worker", "web", "postgres"):
                raw = json.dumps(
                    {"architecture": "amd64", "os": "linux", "name": svc}
                ).encode()
                ids[svc] = "sha256:" + digest(raw)
                members[svc + ".json"] = raw
                layer = (
                    {build.NOTICE_ROOT + "a.txt": b"credit", "srv/app/main.py": b""}
                    if svc in ("api", "worker")
                    else {}
                )
                if svc == "web":
                    layer[build.image.WEB] = b"correct"
                members[svc + ".tar"] = tar_bytes(layer)
                records.append({"Config": svc + ".json", "Layers": [svc + ".tar"]})
            members["manifest.json"] = json.dumps(records).encode()
            (root / "images.tar").write_bytes(tar_bytes(members))
            ids.update(migrate=ids["api"], maintenance=ids["api"])
            (root / "images.json").write_text(json.dumps(ids), encoding="ascii")
            build.check_layers(root, {"files": files})
            for key in files:
                with self.assertRaisesRegex(ValueError, "Image input mismatch"):
                    build.check_layers(
                        root, {"files": {**files, key: digest(b"unexpected")}}
                    )
