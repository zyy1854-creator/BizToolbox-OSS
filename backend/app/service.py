"""Independent heartbeat, worker and maintenance loops."""

import argparse
import asyncio
import logging
import shutil
import signal

from asyncpg import PostgresError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from .core import library
from .core.database import engine
from .core.storage import collect
from .processors import ocr_assets
from .worker import recover, work

logger = logging.getLogger(__name__)


def engines():
    result = []
    if shutil.which("soffice") and shutil.which("fc-list"):
        result.append("worker-office")
    if ocr_assets.ready():
        result.append("worker-ocr")
    return result


async def tick(service, extras=()):
    async with engine.begin() as db:
        await db.execute(
            text("""
            INSERT INTO heartbeats(service,seen_at) VALUES (:service,now())
            ON CONFLICT (service) DO UPDATE SET seen_at=now()
        """),
            [{"service": item} for item in (service, *extras)],
        )
        if service == "maintenance":
            await db.execute(
                text(
                    "DELETE FROM usage_receipts WHERE day < (now() at time zone 'UTC')::date - 1"
                )
            )
            await db.execute(text("DELETE FROM auth_flows WHERE expires_at <= now()"))
            await db.execute(text("DELETE FROM sessions WHERE expires_at <= now()"))
            for table in ("audit_logs", "download_logs"):
                await db.execute(
                    text(f"""DELETE FROM {table} WHERE created_at < now() -
                (SELECT audit_days FROM settings WHERE id=1) * interval '1 day'""")
                )


async def run(service):
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    # Linux containers run the Python process as PID 1.
    try:
        loop.add_signal_handler(signal.SIGTERM, stop.set)
    except NotImplementedError:
        pass  # Windows event loops have no Unix signal watcher.
    extras = engines() if service == "worker" else ()
    runner = asyncio.create_task(work(stop, extras)) if service == "worker" else None
    try:
        while not stop.is_set():
            if runner and runner.done():
                await runner
            try:
                await tick(service, extras)
                if service == "maintenance":
                    await recover()
                    await collect()
                    await library.collect()
            except (OSError, SQLAlchemyError, PostgresError, TimeoutError):
                logger.warning("%s: database unavailable", service)
            try:
                await asyncio.wait_for(stop.wait(), timeout=5)
            except TimeoutError:
                pass
    finally:
        stop.set()
        if runner and not runner.done():
            await runner
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("service", choices=["worker", "maintenance"])
    asyncio.run(run(parser.parse_args().service))
