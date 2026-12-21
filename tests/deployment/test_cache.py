import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import worker_cache


class InputLockTest(unittest.TestCase):
    def test_offline_verification(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "cache"
            lock = Path(tmp) / "test.csv"
            data = b"test"
            sha = hashlib.sha256(data).hexdigest()
            head = "package,version,source,sha256,file,url\n"
            row = f"sample,1,sample,{sha},sample.whl,https://files.pythonhosted.org/test/sample.whl\n"
            lock.write_text(head + row)
            with patch.object(
                worker_cache, "urlopen", side_effect=AssertionError("Network in verify")
            ):
                (root / "wheels").mkdir(parents=True)
                file = root / "wheels/sample.whl"
                with self.assertRaises(FileNotFoundError):
                    worker_cache.prepare(root, lock)
                file.write_bytes(data)
                worker_cache.prepare(root, lock)
                file.write_bytes(b"wrong")
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    worker_cache.prepare(root, lock)
                file.write_bytes(data)
                extra = root / "extra"
                extra.touch()
                with self.assertRaisesRegex(ValueError, "Unexpected entry"):
                    worker_cache.prepare(root, lock)
                extra.unlink()
                lock.write_text(head + row + row)
                with self.assertRaisesRegex(ValueError, "Duplicate package"):
                    worker_cache.prepare(root, lock)

    def test_linux_inputs(self):
        entries = worker_cache.entries(worker_cache.LOCK)
        self.assertEqual(
            len({row["package"] for row in entries.values()}), len(entries)
        )
        for row in entries.values():
            self.assertRegex(row["sha256"], "^[a-f0-9]{64}$")
