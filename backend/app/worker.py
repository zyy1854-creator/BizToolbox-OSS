"""One child per worker. DB transitions are fenced by generation and lease."""

import asyncio
import errno
import json
import logging
import os
import signal
import sys
import tempfile
from pathlib import Path
from uuid import uuid4

from asyncpg import PostgresError
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.exc import TimeoutError as PoolTimeout

from app.core import storage
from app.core.conversions import MIME, TOOLS, extension
from app.core.database import engine, one

PROCESSOR = Path(__file__).resolve().parent / "processors/image_pdf.py"
logger = logging.getLogger(__name__)
SLOTS = max(1, int(os.getenv("BIZ_WORKER_SLOTS", "1")))


async def recover():
    async with engine.begin() as db:
        await storage.lifecycle_lock(db)
        await db.execute(
            text("""
   UPDATE jobs SET state=CASE WHEN state='cancelling' THEN 'cancelled'
      WHEN generation<2 THEN 'queued' ELSE 'failed' END,
      error_code=CASE WHEN state='running' AND generation>=2 THEN 'LEASE_LOST' END,
      progress=NULL,lease_until=NULL
   WHERE state IN ('running','cancelling') AND lease_until<=now()
  """)
        )


async def claim(engines=()):
    async with engine.begin() as db:
        # The short admission lock also makes slot counts consistent across replicas.
        await storage.lifecycle_lock(db)
        candidate = await one(
            db,
            """
   SELECT j.id FROM jobs j WHERE j.state='queued' AND j.processor=ANY(CAST(:tools AS text[]))
   AND j.version='1.0.0'
   AND (j.processor!='word-to-pdf' OR :office)
   AND (coalesce(j.params->>'ocr','false')!='true' OR :ocr)
   AND (NOT (j.processor='word-to-pdf' OR coalesce(j.params->>'ocr','false')='true')
        OR NOT EXISTS (SELECT 1 FROM jobs h WHERE h.state IN ('running','cancelling')
        AND (h.processor='word-to-pdf' OR h.params->>'ocr'='true')))
   AND NOT EXISTS (SELECT 1 FROM jobs a WHERE a.owner_id=j.owner_id AND a.state IN ('running','cancelling'))
   AND (SELECT count(*) FROM jobs WHERE state IN ('running','cancelling'))<:slots
   ORDER BY priority DESC,created_at,id LIMIT 1 FOR UPDATE OF j SKIP LOCKED
  """,
            office="worker-office" in engines,
            ocr="worker-ocr" in engines,
            slots=SLOTS,
            tools=list(TOOLS),
        )
        if not candidate:
            return
        job = await one(
            db,
            """
    UPDATE jobs SET state='running',progress=0, generation=generation+1,
    heartbeat_at=now(),lease_until=now()+interval '60 seconds'
    WHERE id=:id RETURNING id,owner_id,generation,processor,params
  """,
            id=candidate["id"],
        )
        files = (
            (
                await db.execute(
                    text("""SELECT file_id FROM job_files WHERE job_id=:id
    AND position>0 ORDER BY position"""),
                    {"id": job["id"]},
                )
            )
            .scalars()
            .all()
        )
        source = await one(db, "SELECT mime FROM files WHERE id=:file", file=files[0])
        ext = extension(job["processor"], job["params"], source["mime"])
        output = uuid4()
        await db.execute(
            text("""INSERT INTO files(id,owner_id,kind,mime,size_bytes,expires_at)
   VALUES(:id,:uid,'output',:mime,:limit,now()+interval '4 minutes')"""),
            {
                "id": output,
                "uid": job["owner_id"],
                "limit": storage.MAX_OUTPUT,
                "mime": MIME[ext],
            },
        )
        return {**job, "files": files, "output": output, "ext": ext}


async def pulse(job, progress):
    async with engine.begin() as db:
        row = await one(
            db,
            """UPDATE jobs SET progress=:p,
     heartbeat_at=CASE WHEN heartbeat_at<=now()-interval '10 seconds' THEN now() ELSE heartbeat_at END,
     lease_until=CASE WHEN heartbeat_at<=now()-interval '10 seconds' THEN now()+interval '60 seconds' ELSE lease_until END
   WHERE id=:id AND generation=:gen AND state='running' AND lease_until>now()
   RETURNING id""",
            id=job["id"],
            gen=job["generation"],
            p=progress,
        )
        return bool(row)


async def finish(job, error=None):
    output = storage.path(job["output"])
    size = sha = None
    if not error:
        try:
            size = output.stat().st_size
            if not 0 < size <= storage.MAX_OUTPUT:
                error = "LIMIT"
            else:
                sha = await asyncio.to_thread(storage.digest, output)
        except OSError:
            error = "IO"
    async with engine.begin() as db:
        await storage.lifecycle_lock(db)
        current = await one(
            db,
            """SELECT state FROM jobs WHERE id=:id AND generation=:gen
    AND state IN ('running','cancelling') AND lease_until>clock_timestamp() FOR UPDATE""",
            id=job["id"],
            gen=job["generation"],
        )
        if not current:
            return False  # The reservation expires independently. Never touch a newer result.
        if current["state"] == "cancelling":
            state, error = "cancelled", None
        elif error in ("IO", "INTERRUPTED") and job["generation"] < 2:
            state, error = "queued", None
        elif error:
            state = "failed"
        else:
            state = "succeeded"
        if state == "succeeded":
            published = await one(
                db,
                """UPDATE files SET expires_at=NULL,size_bytes=:size,sha256=:sha
     WHERE id=:output AND revoked_at IS NULL AND expires_at>now() RETURNING id""",
                size=size,
                sha=sha,
                output=job["output"],
            )
            if not published:
                raise OSError("expired reservation")
            await db.execute(
                text(
                    "INSERT INTO job_files(job_id,file_id,position) VALUES (:id,:file,0)"
                ),
                {"id": job["id"], "file": job["output"]},
            )
            await db.execute(
                text("""INSERT INTO usage_daily(day,tool_id,uses)
    VALUES ((now() at time zone 'UTC')::date,:tool,1)
    ON CONFLICT(day,tool_id) DO UPDATE SET uses=usage_daily.uses+1"""),
                {"tool": job["processor"]},
            )
        else:
            await db.execute(
                text("UPDATE files SET revoked_at=now() WHERE id=:id"),
                {"id": job["output"]},
            )
        await db.execute(
            text("""UPDATE jobs SET state=:state,error_code=:error,progress=:p,lease_until=NULL
    WHERE id=:id"""),
            {
                "state": state,
                "error": error,
                "p": 100 if state == "succeeded" else None,
                "id": job["id"],
            },
        )
        return True


async def read_progress(stream, count, report):
    # A library may log arbitrary text, including lines longer than StreamReader's limit.
    pending = b""
    while chunk := await stream.read(8192):
        parts = chunk.split(b"\n")
        for part in parts[:-1]:
            value = (pending + part).strip()
            if len(value) <= 9 and value.isdigit() and int(value) <= count:
                report(int(value) * 95 // count)
            pending = b""
        pending = (pending + parts[-1])[:32]


async def execute(job, stop):
    output = storage.path(job["output"])
    inputs = [storage.path(key) for key in job["files"]]
    try:
        await asyncio.to_thread(storage.check_space, storage.MAX_OUTPUT)
        with tempfile.TemporaryDirectory(prefix="biz-job-") as work:
            env = {"TEMP": work, "TMPDIR": work, "TMP": work}
            if os.name == "nt":
                env["SystemRoot"] = os.environ["SystemRoot"]
            program = PROCESSOR
            if job["processor"] != "image-to-pdf":
                program = PROCESSOR.with_name("documents.py")
                env.update(
                    HOME=work,
                    PATH="/usr/bin:/bin",
                    LANG="C.UTF-8",
                    OPENBLAS_NUM_THREADS="1",
                    OMP_NUM_THREADS="1",
                )
                Path(work, "options.json").write_text(
                    json.dumps([job["processor"], job["params"], job["ext"]]),
                    encoding="utf-8",
                )
            child = await asyncio.create_subprocess_exec(
                sys.executable,
                "-I",
                "-B",
                str(program),
                str(output),
                *map(str, inputs),
                cwd=work,
                env=env,
                start_new_session=os.name == "posix",
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            progress = 0

            def report(value):
                nonlocal progress
                progress = max(progress, value)

            reader = asyncio.create_task(
                read_progress(child.stdout, len(inputs), report)
            )
            code = "TIMEOUT"
            try:
                async with asyncio.timeout(120):
                    while child.returncode is None:
                        if stop.is_set():
                            code = "INTERRUPTED"
                            break
                        if not await pulse(job, progress):
                            code = "IO"
                            break
                        try:
                            await asyncio.wait_for(child.wait(), 1)
                        except TimeoutError:
                            pass
                    else:
                        code = {
                            0: None,
                            2: "INVALID_IMAGE",
                            3: "LIMIT",
                            4: "STORAGE",
                            5: "INVALID_DOCUMENT",
                            6: "ENCRYPTED",
                            7: "PAGE_RANGE",
                            8: "OCR_MISSING",
                            9: "OFFICE_MISSING",
                            10: "SHEET_MISMATCH",
                            11: "NO_TEXT",
                            12: "UNSAFE_DOCUMENT",
                            13: "TIMEOUT",
                            -getattr(signal, "SIGXFSZ", 25): "LIMIT",
                            -getattr(signal, "SIGXCPU", 24): "LIMIT",
                        }.get(child.returncode, "PROCESSOR_ERROR")
            except TimeoutError:
                pass
            finally:
                # Office descendants inherit this job's group. The direct process
                # can already have exited after its own, shorter timeout.
                if os.name == "posix" or child.returncode is None:
                    try:
                        if os.name == "posix":
                            os.killpg(child.pid, signal.SIGKILL)
                        else:
                            child.kill()
                    except ProcessLookupError:
                        pass
                await child.wait()
                await reader
    except OSError as exc:
        # Quota and space failures need operator action, not an immediate retry.
        code = {
            errno.ENOSPC: "STORAGE",
            getattr(errno, "EDQUOT", 122): "STORAGE",
            errno.EFBIG: "LIMIT",
        }.get(exc.errno, "IO")
    await finish(job, code)


def connection_lost(error):
    if isinstance(error, (OSError, PoolTimeout)):
        return True
    if isinstance(error, DBAPIError):
        if error.connection_invalidated:
            return True
        error = error.orig
    state = getattr(error, "sqlstate", None) or ""
    return state.startswith("08") or state in ("57P01", "57P02", "57P03", "53300")


async def work(stop, engines=None):
    failures = 0
    while not stop.is_set():
        try:
            job = await claim() if engines is None else await claim(engines)
            if job:
                await execute(job, stop)
            failures = 0
            if job:
                continue
            delay = 0.6
        except (OSError, PoolTimeout, DBAPIError, PostgresError) as exc:
            if not connection_lost(exc):
                raise
            # An interrupted commit may already have succeeded. Never replay it.
            # Recovery requeues only expired leases and fences stale generations.
            if not failures:
                logger.warning("Worker database unavailable, retrying")
            failures = min(failures + 1, 4)
            delay = min(5, 2 ** (failures - 1))
        try:
            await asyncio.wait_for(stop.wait(), delay)
        except TimeoutError:
            pass
