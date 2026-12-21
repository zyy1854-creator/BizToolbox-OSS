"""Check notice recovery without a Docker daemon."""

import hashlib
import json
import tarfile
import tempfile
import unittest
from io import BytesIO
from pathlib import Path

from research.w08 import notices


def add(tar, name, data):
    entry = tarfile.TarInfo(name)
    entry.size = len(data)
    tar.addfile(entry, BytesIO(data))


class NoticeTest(unittest.TestCase):
    def test_only_expected_bytes_from_expected_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "images.tar"
            content = b"sample"
            sha = hashlib.sha256(content).hexdigest()
            config = b"{}"
            image = "sha256:" + hashlib.sha256(config).hexdigest()
            layer = BytesIO()
            with tarfile.open(fileobj=layer, mode="w") as files:
                add(files, "usr/share/doc/example/copyright", content)
                add(files, "usr/share/doc/example/LICENSE", content)
            with tarfile.open(archive, "w") as tar:
                add(
                    tar,
                    "manifest.json",
                    json.dumps([{"Config": "config", "Layers": ["layer"]}]).encode(),
                )
                add(tar, "config", config)
                add(tar, "layer", layer.getvalue())
            self.assertEqual(
                list(notices.texts(archive, image, {sha})), [(sha, content)]
            )
            with self.assertRaisesRegex(ValueError, "Worker image missing"):
                list(notices.texts(archive, "wrong", {sha}))
            with self.assertRaisesRegex(ValueError, "Missing text"):
                list(notices.texts(archive, image, {sha, "missing"}))
