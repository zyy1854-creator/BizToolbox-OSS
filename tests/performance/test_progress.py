import json
import tempfile
import unittest
from pathlib import Path

from progress import committed, progress

ROOT = Path(__file__).resolve().parents[2] / "docs/w08/candidate/soak"


class LiveSnapshot(unittest.TestCase):
    def test_stale_and_incomplete_streams(self):
        with tempfile.TemporaryDirectory() as tmp:
            stream = Path(tmp) / "host.jsonl"
            stream.write_bytes((ROOT / "host.jsonl").read_bytes() + b'{"utc"')
            last = committed(stream)[-1]["utc"]
            result = progress(ROOT, stream, 5, last)
            self.assertEqual(result["scope"], "snapshot_only")
            self.assertEqual(result["steady_seconds"], 100)
            self.assertEqual(result["checked_deleted"], 20)
            self.assertEqual(result["alerts"], [])
            self.assertIn("stale_host", progress(ROOT, stream, 5, last + 12)["alerts"])
            with stream.open("ab") as output:
                output.write(b"\n")
            with self.assertRaises(json.JSONDecodeError):
                committed(stream)

    def test_client_stopped(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / "plan.json").write_bytes((ROOT / "plan.json").read_bytes())
            (directory / "windows.jsonl").touch()
            host = ROOT / "host.jsonl"
            data = progress(directory, host, 5, committed(host)[-1]["utc"])
            self.assertIn("stale_client", data["alerts"])
            self.assertEqual(data["steady_windows"], 0)
