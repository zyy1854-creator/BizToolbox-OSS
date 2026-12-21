import hashlib
from types import SimpleNamespace

import pytest

from app.processors import layout, ocr_assets


def test_ocr_fails_closed_for_changed_assets(tmp_path, monkeypatch):
    root = tmp_path / "rapidocr"
    models = root / "models"
    licenses = tmp_path / "rapidocr-3.10.1.dist-info/licenses"
    for d in models, licenses:
        d.mkdir(parents=True)
    sha = hashlib.sha256(b"fixture").hexdigest()
    monkeypatch.setattr(
        ocr_assets.metadata,
        "distribution",
        lambda _: SimpleNamespace(version="3.10.1", locate_file=lambda n: tmp_path / n),
    )
    monkeypatch.setattr(ocr_assets, "REGISTRY", sha)
    monkeypatch.setattr(ocr_assets, "MODELS", {"test.onnx": sha})
    monkeypatch.setattr(ocr_assets, "NOTICES", {"MODEL_LICENSES.md": sha})
    assets = [
        models / "test.onnx",
        licenses / "MODEL_LICENSES.md",
        root / "default_models.yaml",
    ]
    for path in assets:
        path.write_bytes(b"fixture")
    assert ocr_assets.ready()
    for path in assets:
        path.unlink()
        assert not ocr_assets.ready()
        path.write_bytes(b"different")
        with pytest.raises(SystemExit) as exc:
            layout.recognizer()
        assert exc.value.code == 8
        path.write_bytes(b"fixture")
    (models / "extra.onnx").touch()
    assert not ocr_assets.ready()
