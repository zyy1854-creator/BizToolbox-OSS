import asyncio
from unittest.mock import AsyncMock

import pytest
from sqlalchemy.exc import DBAPIError

from app import worker


def test_transient_database_errors_only():
    for state in ("08001", "08006", "57P03", "57P01", "53300", "23505", "42P01"):
        original = Exception()
        original.sqlstate = state
        assert worker.connection_lost(DBAPIError(None, None, original)) == (
            state not in ("23505", "42P01")
        )
    assert worker.connection_lost(
        DBAPIError(None, None, Exception(), connection_invalidated=True)
    )
    assert worker.connection_lost(worker.PoolTimeout())


def test_worker_reclaims_instead_of_replaying(monkeypatch):
    stop = asyncio.Event()
    job = object()

    async def claim():
        if execute.await_count:
            stop.set()
            return None
        return job

    execute = AsyncMock(side_effect=ConnectionResetError())
    monkeypatch.setattr(worker, "execute", execute)
    monkeypatch.setattr(worker, "claim", claim)
    asyncio.run(asyncio.wait_for(worker.work(stop), 4))
    execute.assert_awaited_once_with(job, stop)


def test_worker_propagates_permanent_errors(monkeypatch):
    failure = DBAPIError(None, None, ValueError("bad statement"))
    monkeypatch.setattr(worker, "claim", AsyncMock(side_effect=failure))
    with pytest.raises(DBAPIError):
        asyncio.run(asyncio.wait_for(worker.work(asyncio.Event()), 2))


def test_progress_noise():
    async def check():
        stream = asyncio.StreamReader()
        stream.feed_data(b"warning\n\xff\n-1\n999\n1\n" + b"x" * 90000 + b"\n2\n")
        stream.feed_eof()
        seen = []
        await worker.read_progress(stream, 2, seen.append)
        assert seen == [47, 95]

    asyncio.run(check())


@pytest.mark.parametrize(
    ("script", "expected"),
    [
        ("print('warning')", None),
        ("raise SystemExit(88)", "PROCESSOR_ERROR"),
        ("import time; time.sleep(20)", "TIMEOUT"),
    ],
)
def test_execute_child(tmp_path, monkeypatch, script, expected):
    from uuid import uuid4

    path = tmp_path / "stub.py"
    path.write_text(script)
    monkeypatch.setattr(worker, "PROCESSOR", path)
    monkeypatch.setattr(worker.storage, "ROOT", tmp_path)
    monkeypatch.setattr(worker.storage, "check_space", lambda n: None)
    monkeypatch.setattr(worker, "pulse", AsyncMock(return_value=True))
    finish = AsyncMock()
    monkeypatch.setattr(worker, "finish", finish)
    if expected == "TIMEOUT":
        original = asyncio.timeout
        monkeypatch.setattr(worker.asyncio, "timeout", lambda n: original(0.1))
    job = {"processor": "image-to-pdf", "output": uuid4(), "files": [uuid4()]}
    asyncio.run(worker.execute(job, asyncio.Event()))
    finish.assert_awaited_once_with(job, expected)
