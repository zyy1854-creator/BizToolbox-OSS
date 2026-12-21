import csv
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import acceptance
from research.w08 import native


class DeploymentChecks(unittest.TestCase):
    def test_kit_tampering(self):
        with tempfile.TemporaryDirectory() as path:
            kit = Path(path)
            (kit / "scripts").mkdir()
            entries = {}
            for name in acceptance.FILES:
                (kit / name).write_bytes(b"{}")
                entries[name] = acceptance.sha(kit / name)
            manifest = kit / "checksums.json"
            manifest.write_text(json.dumps(entries))
            with patch.object(acceptance, "MANIFEST", acceptance.sha(manifest)):
                self.assertEqual(acceptance.check_kit(kit), {})
                (kit / "images.tar").write_bytes(b"changed")
                with self.assertRaisesRegex(ValueError, "images.tar"):
                    acceptance.check_kit(kit)
                manifest.write_bytes(b"{}")
                with self.assertRaisesRegex(ValueError, "manifest"):
                    acceptance.check_kit(kit)

    def test_remote_context_blocked(self):
        with (
            patch("platform.system", return_value="Linux"),
            patch.dict(
                os.environ, DOCKER_HOST="unix:///tmp/test", DOCKER_CONTEXT="remote"
            ),
            self.assertRaisesRegex(ValueError, "context"),
        ):
            acceptance.local_engine()

    def test_restarts_rejected(self):
        with self.assertRaisesRegex(ValueError, "Restart"):
            acceptance.verify_service(
                "worker", {"Image": "id", "RestartCount": 1}, {"worker": "id"}, "lab"
            )

    def test_kit_consistency(self):
        self.check_bundle("acceptance", acceptance.PREVIOUS)
        self.check_bundle("candidate", acceptance.MANIFEST)

    def check_bundle(self, folder, manifest):
        root = native.AUDIT / folder
        audit = json.loads((root / "report.json").read_bytes())
        self.assertEqual(audit["manifest_sha256"], manifest)
        for phase in ("before", "after", "complete"):
            record = json.loads((root / (phase + ".json")).read_bytes())
            self.assertTrue(record["ok"])
            self.assertEqual(record["manifest"], manifest)
            if phase == "before":
                self.assertTrue(record["empty_engine"])
            else:
                self.assertEqual(record["web_notices"], acceptance.NOTICES)
                for name, image in record["images"].items():
                    self.assertEqual(audit["services"][name]["image"], image)

    def test_native_mapping(self):
        root = native.AUDIT / "distribution"
        checks = json.loads((root / "native-checksums.json").read_bytes())
        report = json.loads((root / "native.json").read_bytes())
        for name in (
            "libraries.csv",
            "native-sources.csv",
            "runtime-versions.json",
            "native.json",
        ):
            self.assertEqual(acceptance.sha(root / name), checks[name])
        self.assertFalse(report["distribution_approved"])
        self.assertEqual(report["ffmpeg_signer"], native.SIGNER)
        with (root / "native-sources.csv").open(encoding="utf8") as f:
            archives = list(csv.DictReader(f))
        self.assertEqual(
            {r["file"] for r in archives},
            {n[8:] for n in checks if n.startswith("sources/")},
        )
        for row in archives:
            self.assertEqual(row["sha256"], checks["sources/" + row["file"]])
        self.assertTrue(
            set(native.CANDIDATES.values()) <= {r["file"] for r in archives}
        )
        with (root / "libraries.csv").open(encoding="utf8") as f:
            libraries = list(csv.DictReader(f))
        expected = json.loads((native.AUDIT / "engines/materials.json").read_bytes())[
            "native_libraries"
        ]
        self.assertEqual({r["library"]: r["sha256"] for r in libraries}, expected)
        self.assertEqual(len(libraries), report["libraries"])
        self.assertEqual(
            sum(r["upstream_candidate"] == "unresolved" for r in libraries),
            report["unresolved"],
        )
        for row in libraries:
            self.assertEqual(row["upstream_candidate"], native.group(row["library"]))
            for notice in row["wheel_notice_sha256"].split():
                self.assertEqual(checks["notices/" + notice + ".txt"], notice)

    def test_missing_or_modified_geos_files_rejected(self):
        original = dict.fromkeys(
            ["COPYING", "Version.txt", "CMakeLists.txt", "src/a"], "abc"
        )
        for new in ({"src/a": "def"}, {"include/b": "abc"}):
            with self.assertRaisesRegex(ValueError, "mismatch"):
                native.match_geos(original, original | new)
