"""The only on-disk names are canonical, server-generated UUIDs."""

import asyncio
import errno
import hashlib
import logging
import os
import shutil
from pathlib import Path
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text

from .database import engine, one

MIB = 1024**2
MAX_IMAGES = 30
MAX_BATCH = 200 * MIB
USER_QUOTA = 1024 * MIB
MAX_OUTPUT = 128 * MIB
ROOT = Path(os.getenv("BIZ_FILE_ROOT", "./.data/files")).resolve()
logger = logging.getLogger(__name__)


def path(key):
    return ROOT / UUID(str(key)).hex


def check_space(size):
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    if shutil.disk_usage(ROOT).free < size + 256 * MIB:
        raise OSError(errno.ENOSPC, "low disk space")


def digest(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


async def lifecycle_lock(db):
    # Serializes only admission and reference changes. No file I/O under this lock.
    await db.execute(text("SELECT pg_advisory_xact_lock(7310021)"))


async def check_quota(db, uid, size):
    # Pending jobs also reserve room for an output before any worker claims them.
    used = await one(
        db,
        """
        SELECT coalesce(sum(size_bytes),0) AS bytes, count(*) AS amount,
          (SELECT count(*) FROM jobs WHERE owner_id=:uid AND state='queued') AS queued
        FROM files WHERE owner_id=:uid AND purged_at IS NULL
    """,
        uid=uid,
    )
    if (
        used["bytes"] + size + used["queued"] * MAX_OUTPUT > USER_QUOTA
        or used["amount"] + used["queued"] >= 200
    ):
        raise HTTPException(
            429,
            "个人临时空间已满，请删除旧任务或等待回收",
            headers={"Retry-After": "10"},
        )


async def collect():
    async with engine.begin() as db:
        await lifecycle_lock(db)
        await db.execute(
            text("""
   UPDATE files f SET revoked_at=now()
   WHERE revoked_at IS NULL AND (
      expires_at<=now() OR
      (expires_at IS NULL AND NOT EXISTS(
       SELECT 1 FROM job_files r JOIN jobs j ON j.id=r.job_id
       WHERE r.file_id=f.id AND j.deleted_at IS NULL
        AND (j.expires_at IS NULL OR j.expires_at>now())
      ))
   )""")
        )
        ids = (
            (
                await db.execute(
                    text("""
   SELECT id FROM files WHERE revoked_at IS NOT NULL AND purged_at IS NULL
   ORDER BY revoked_at LIMIT 512
  """)
                )
            )
            .scalars()
            .all()
        )

    # Idempotent even if another maintenance instance or a crash intervenes.
    def unlink():
        done = []
        for key in ids:
            try:
                path(key).unlink(missing_ok=True)
                done.append(key)
            except OSError:
                logger.warning("private file cleanup will retry")
        return done

    if ids:
        done = await asyncio.to_thread(unlink)
        async with engine.begin() as db:
            await db.execute(
                text("""UPDATE files SET purged_at=now(),sha256=NULL
    WHERE id=ANY(CAST(:ids AS uuid[]))"""),
                {"ids": done},
            )
