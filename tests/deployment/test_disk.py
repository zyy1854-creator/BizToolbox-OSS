import json
import unittest
from unittest.mock import patch

import disk


class StorageTests(unittest.TestCase):
    def test_reject_wrong_project(self):
        with self.assertRaisesRegex(ValueError, "disposable"):
            disk.guard("bizoss", {})

    def test_reject_non_tmpfs(self):
        with (
            patch.object(
                disk,
                "docker",
                return_value=json.dumps([{"Driver": "local", "Options": None}]),
            ),
            self.assertRaisesRegex(ValueError, "Wrong volume"),
        ):
            disk.guard("bizoss-disk", {})

    def test_release_after_partial_failure(self):
        with (
            patch.object(disk, "docker", side_effect=[RuntimeError(), ""]) as docker,
            self.assertRaises(RuntimeError),
            disk.pressure("id", "/files", "inodes"),
        ):
            self.fail("injection failed")
        first, last = docker.call_args_list
        self.assertEqual(first.args[:-1], last.args[:-1])
        self.assertEqual(last.args[-1], "release")

    def test_recovery_evidence(self):
        root = disk.OVERLAY.resolve().parents[2] / "docs/w08/acceptance"
        result = json.loads((root / "disk-after.json").read_bytes())
        self.assertEqual(result, json.loads((root / "disk-repeat.json").read_bytes()))
        for mode in ("reserve", "inodes"):
            self.assertEqual(
                result["worker_" + mode],
                {"state": "failed", "generation": 1, "code": "STORAGE"},
            )
        self.assertEqual(result["recovered"]["state"], "succeeded")
        self.assertTrue(result["library_recovered"])
        self.assertEqual((result["pending"], result["restarts"]), (0, 0))

    def test_overlay_is_limited(self):
        options = json.loads(disk.OVERLAY.read_bytes())
        self.assertEqual(set(options["volumes"]), set(disk.VOLUMES.values()))
        for v in options["volumes"].values():
            opts = v["driver_opts"]
            self.assertEqual(opts["type"], "tmpfs")
            self.assertIn("nr_inodes=96", opts["o"].split(","))
        for mount in options["services"]["worker"]["volumes"]:
            self.assertTrue(mount["read_only"])
            self.assertFalse(mount["bind"]["create_host_path"])
