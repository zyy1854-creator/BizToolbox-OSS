"""Offline installer guard checks. No Docker calls."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import ops


class InstallChecks(unittest.TestCase):
    def test_existing_files_and_resources(self):
        with (
            tempfile.TemporaryDirectory() as work,
            patch.object(ops, "output") as output,
        ):
            root = Path(work)
            output.side_effect = ["linux/amd64", "2", "", "", "", "trial_pgdata"]
            with self.assertRaisesRegex(SystemExit, "volume"):
                ops.fresh_project("trial", root, True)
            output.side_effect = ["linux/amd64", "2", "some-container"]
            with self.assertRaisesRegex(SystemExit, "already exists"):
                ops.fresh_project("trial", root, True)
            output.side_effect = ["linux/amd64", "2", "", "", "", "", "", "image"]
            with self.assertRaisesRegex(SystemExit, "build tag"):
                ops.fresh_project("trial", root, False)
            (root / ".env").write_text("preserve")
            with self.assertRaisesRegex(SystemExit, "Existing"):
                ops.fresh_project("trial", root, True)
            self.assertEqual((root / ".env").read_text(), "preserve")

    @patch("http.client.HTTPConnection")
    def test_readiness(self, connection):
        with self.assertRaisesRegex(SystemExit, "local"):
            ops.readiness("http://example.org", False)
        connection.assert_not_called()
        response = connection.return_value.getresponse.return_value
        response.status = 200
        health = b'{"api":"ok","database":"ok","worker":"ok","maintenance":"ok"}'
        response.read.side_effect = [health, b'{"initialized":false,"offline":true}']
        ops.readiness("http://127.0.0.1:9999", True)
        response.read.side_effect = [health, b'{"initialized":true,"offline":true}']
        with self.assertRaisesRegex(SystemExit, "initialization"):
            ops.readiness("http://127.0.0.1:9999", True)
