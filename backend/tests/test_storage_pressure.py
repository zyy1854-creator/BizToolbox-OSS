import asyncio
import errno
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app import worker
from app.core import storage


@pytest.mark.parametrize(
    ("issue", "code"),
    [
        (errno.ENOSPC, "STORAGE"),
        (errno.EFBIG, "STORAGE"),
        (getattr(errno, "EDQUOT", 122), "STORAGE"),
        (errno.EIO, "IO"),
    ],
)
def test_worker_storage_classification(monkeypatch, issue, code):
    def reject(_):
        raise OSError(issue, "simulated fault")

    job = {"output": uuid4(), "files": [uuid4()]}
    finish = AsyncMock()
    monkeypatch.setattr(storage, "check_space", reject)
    monkeypatch.setattr(worker, "finish", finish)
    asyncio.run(worker.execute(job, asyncio.Event()))
    finish.assert_awaited_once_with(job, code)


def test_disk_margin(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "ROOT", tmp_path)
    monkeypatch.setattr(
        storage.shutil, "disk_usage", lambda _: SimpleNamespace(free=257 * storage.MIB)
    )
    storage.check_space(storage.MIB)
    with pytest.raises(OSError) as error:
        storage.check_space(storage.MIB + 1)
    assert error.value.errno == errno.ENOSPC
