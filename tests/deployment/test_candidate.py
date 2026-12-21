import json
import tarfile
import tempfile
import unittest
from pathlib import Path

import acceptance
import disk
from scripts import ops, pack_kit


class CandidateTests(unittest.TestCase):
    def test_archive_whitelist(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "kit"
            (folder / "scripts").mkdir(parents=True)
            for key in ops.BUNDLE:
                (folder / key).write_bytes(key.encode())
            ops.write_json(folder / "checksums.json", ops.checksums(folder, ops.BUNDLE))
            digest = ops.digest(folder / "checksums.json")
            out = root / "offline.tar.gz"
            with self.assertRaises(SystemExit):
                pack_kit.pack(folder, out, "0" * 64)
            self.assertFalse(out.exists())
            self.assertEqual(pack_kit.pack(folder, out, digest), ops.digest(out))
            with tarfile.open(out) as tar:
                self.assertEqual(
                    set(tar.getnames()),
                    {pack_kit.PREFIX + n for n in [*ops.BUNDLE, "checksums.json"]},
                )
                for info in tar:
                    self.assertTrue(info.isfile())
                    self.assertEqual(info.mode, 0o644)
                    self.assertEqual(
                        tar.extractfile(info).read(),
                        (folder / info.name.split("/", 1)[1]).read_bytes(),
                    )
            with self.assertRaises(SystemExit):
                pack_kit.pack(folder, out, digest)
            (folder / ".env").write_text("test")
            with self.assertRaisesRegex(SystemExit, "Unexpected file"):
                pack_kit.pack(folder, root / "unsafe.tar.gz", digest)

    def test_disk_no_patch(self):
        old = json.loads(disk.OVERLAY.read_bytes())
        new = json.loads(disk.OVERLAY.with_name("disk.sealed.json").read_bytes())
        self.assertEqual(new, {"volumes": old["volumes"]})
        with self.assertRaisesRegex(ValueError, "bind"):
            disk.verify_worker({"Mounts": [{"Type": "bind"}]})
        root = Path(__file__).resolve().parents[2] / "docs/w08"

        def read(name):
            return json.loads((root / "candidate" / name).read_bytes())

        result = read("disk.json")
        self.assertEqual(result, read("disk-repeat.json"))
        patch = json.loads((root / "acceptance/disk-after.json").read_bytes())
        self.assertEqual(result["worker_image_sha256"], patch["worker_overlay_sha256"])
        self.assertEqual(result["worker_bind_mounts"], 0)
        for name in ("worker_reserve", "worker_inodes", "recovered"):
            self.assertEqual(result[name], patch[name])
        self.assertEqual((result["pending"], result["restarts"]), (0, 0))
        self.assertEqual(read("restored.json")["manifest"], acceptance.MANIFEST)
        self.assertEqual(read("faults.json")["worker_restarts"], 0)
