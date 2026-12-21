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
