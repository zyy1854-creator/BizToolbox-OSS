"""Owner-only API. PostgreSQL snapshots are shared by all API replicas."""

import asyncio
import json
import os
from contextlib import AsyncExitStack, asynccontextmanager
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import UUID4, Field
from sqlalchemy import text

from app.core import storage
from app.core.conversions import MIME, TOOLS, options
from app.core.database import engine, one
from app.core.security import identity

from .accounts import Input
from .catalog import available, worker_engines

router = APIRouter(prefix="/api/jobs")
PUBLIC = """id,processor,version,parent_id,state,created_at,finished_at,progress,seq,
 error_code,params,expires_at,generation,deleted_at,
 coalesce(expires_at<=clock_timestamp(),false) AS expired,
 (SELECT count(*) FROM job_files f WHERE job_id=jobs.id AND position>0) AS pages,
 (SELECT f.mime FROM job_files r JOIN files f ON f.id=r.file_id WHERE r.job_id=jobs.id AND position=0) AS result_type,
 CASE WHEN processor='pdf-compress' THEN (SELECT count(distinct f.sha256)=1 AND count(*)=2 FROM job_files r JOIN files f ON f.id=r.file_id WHERE r.job_id=jobs.id) ELSE false END AS unchanged"""


class Retry(Input):
    request_id: UUID4


class Submit(Retry):
    processor: str
    params: dict = Field(default_factory=dict)
    files: list[UUID] = Field(min_length=1, max_length=storage.MAX_IMAGES)


async def owned(db, key, uid, lock=False):
    row = await one(
        db,
        f"SELECT {PUBLIC} FROM jobs WHERE id=:id AND owner_id=:uid"
        + (" FOR UPDATE" if lock else ""),
        id=key,
        uid=uid,
    )
    if not row:
        raise HTTPException(404, "任务不存在")
    return row


def alive(job):
    if job["expired"] or job["deleted_at"]:
        raise HTTPException(410, "文件已到期或已删除，请重新上传")


async def inputs(db, key):
    return (
        (
            await db.execute(
                text(
                    "SELECT file_id FROM job_files WHERE job_id=:id AND position>0 ORDER BY position"
                ),
                {"id": key},
            )
        )
        .scalars()
        .all()
    )


async def enqueue(
    request, request_id, files=None, parent=None, processor=None, params=None
):
    async with engine.begin() as db:
        uid = (await identity(request, db))["id"]
        await storage.lifecycle_lock(db)
        if parent:
            source = await owned(db, parent, uid, True)
            processor, params = source["processor"], source["params"]
        if processor not in TOOLS:
            raise HTTPException(422, "不支持的转换类型")
        tool = await available(db, processor)
        try:
            params = options(
                processor, params, len(files) if files else TOOLS[processor][1]
            )
        except ValueError:
            raise HTTPException(422, "请检查文件数量、页码范围和转换选项") from None
        previous = await one(
            db,
            "SELECT id,parent_id,processor,params FROM jobs WHERE owner_id=:uid AND request_id=:rid",
            uid=uid,
            rid=request_id,
        )
        if previous:
            if (
                previous["processor"] != processor
                or previous["params"] != params
                or previous["parent_id"] != parent
                or (files is not None and files != await inputs(db, previous["id"]))
            ):
                raise HTTPException(409, "同一请求编号不能更改文件、顺序或参数")
            return {"id": previous["id"]}
        # Existing request IDs must remain replayable across worker changes.
        required = (
            "office"
            if processor == "word-to-pdf"
            else "ocr"
            if params.get("ocr")
            else None
        )
        if required:
            capabilities = await worker_engines(db)
            if not capabilities:
                raise HTTPException(503, "暂未收到转换服务的能力信息，请稍后再试")
            if not capabilities[required]:
                raise HTTPException(
                    409,
                    "未安装 LibreOffice" if required == "office" else "未安装本地 OCR",
                )
        if parent:
            alive(source)
            if source["state"] not in ("failed", "cancelled"):
                raise HTTPException(409, "只能重试失败或取消的任务")
            files = await inputs(db, parent)
        if not files or len(files) != len(set(files)):
            raise HTTPException(422, "文件列表为空或文件编号重复")
        selected = (
            (
                await db.execute(
                    text("""SELECT id,mime,size_bytes,revoked_at,expires_at,expires_at<=clock_timestamp() AS expired
    FROM files WHERE id=ANY(CAST(:ids AS uuid[])) AND owner_id=:uid AND kind='input'
     AND sha256 IS NOT NULL FOR UPDATE"""),
                    {"ids": files, "uid": uid},
                )
            )
            .mappings()
            .all()
        )
        if len(selected) != len(files):
            raise HTTPException(404, "文件不可用")
        if any(
            f["mime"] not in {MIME[ext] for ext in TOOLS[processor][0]}
            for f in selected
        ):
            raise HTTPException(415, "文件类型与任务不匹配")
        if any(f["revoked_at"] or f["expired"] for f in selected):
            raise HTTPException(410, "文件已到期，请重新上传")
        if not parent and any(f["expires_at"] is None for f in selected):
            raise HTTPException(409, "文件已绑定任务")
        policy = await one(db, "SELECT max_upload_mb FROM settings WHERE id=1")
        if sum(f["size_bytes"] for f in selected) > storage.MAX_BATCH or any(
            f["size_bytes"] > policy["max_upload_mb"] * storage.MIB for f in selected
        ):
            raise HTTPException(413, "单个文件或整批文件过大")
        counts = await one(
            db,
            """SELECT count(*) AS total,count(*) FILTER (WHERE owner_id=:uid) AS mine
    FROM jobs WHERE state='queued'""",
            uid=uid,
        )
        if counts["total"] >= 50 or counts["mine"] >= 3:
            raise HTTPException(
                429,
                "队列已满，个人最多等待 3 个任务，请稍后重试",
                headers={"Retry-After": "10"},
            )
        await storage.check_quota(db, uid, storage.MAX_OUTPUT)
        key = uuid4()
        await db.execute(
            text("""INSERT INTO jobs(id,owner_id,request_id,parent_id,processor,version,params)
    VALUES (:id,:uid,:rid,:parent,:tool,:version,CAST(:opts AS jsonb))"""),
            {
                "id": key,
                "uid": uid,
                "rid": request_id,
                "parent": parent,
                "tool": processor,
                "opts": json.dumps(params),
                "version": tool["version"],
            },
        )
        await db.execute(
            text("UPDATE files SET expires_at=NULL WHERE id=ANY(CAST(:ids AS uuid[]))"),
            {"ids": files},
        )
        await db.execute(
            text(
                "INSERT INTO job_files(job_id,file_id,position) VALUES (:id,:file,:n)"
            ),
            [{"id": key, "file": f, "n": n} for n, f in enumerate(files, 1)],
        )
        return {"id": key}


@router.post("", status_code=202)
async def create(body: Submit, request: Request):
    return await enqueue(
        request,
        body.request_id,
        files=body.files,
        processor=body.processor,
        params=body.params,
    )


@router.post("/{key}/retry", status_code=202)
async def retry(key: UUID, body: Retry, request: Request):
    return await enqueue(request, body.request_id, parent=key)


@router.get("")
async def mine(request: Request, before: UUID | None = None):
    async with engine.begin() as db:
        uid = (await identity(request, db))["id"]
        query = f"SELECT {PUBLIC} FROM jobs WHERE owner_id=:uid"
        params = {"uid": uid}
        if before:
            cursor = await owned(db, before, uid)
            query += " AND (created_at,id)<(:created,:before)"
            params.update(created=cursor["created_at"], before=before)
        return (
            (
                await db.execute(
                    text(query + " ORDER BY created_at DESC,id DESC LIMIT 50"), params
                )
            )
            .mappings()
            .all()
        )


@router.get("/{key}")
async def detail(key: UUID, request: Request):
    async with engine.begin() as db:
        return await owned(db, key, (await identity(request, db))["id"])


@router.get("/{key}/events")
async def events(key: UUID, request: Request):
    initial = await detail(key, request)

    async def snapshots():
        item = initial
        seq = 0
        for _ in range(60):
            if item["seq"] != seq:
                seq = item["seq"]
                data = json.dumps(jsonable_encoder(dict(item)), separators=(",", ":"))
                yield f"id: {seq}\ndata: {data}\n\n"
            else:
                yield ": keepalive\n\n"
            if item["finished_at"]:
                return
            await asyncio.sleep(1)
            try:
                item = await detail(key, request)
            except HTTPException:
                yield "event: revoked\ndata: {}\n\n"
                return

    return StreamingResponse(
        snapshots(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
    )


@router.post("/{key}/cancel")
async def cancel(key: UUID, request: Request):
    async with engine.begin() as db:
        uid = (await identity(request, db))["id"]
        job = await owned(db, key, uid, True)
        if job["state"] in ("queued", "running"):
            await db.execute(
                text("""UPDATE jobs SET state=CASE WHEN state='queued' THEN 'cancelled' ELSE 'cancelling' END
     WHERE id=:id"""),
                {"id": key},
            )
        return await owned(db, key, uid)


@router.delete("/{key}/files")
async def remove(key: UUID, request: Request):
    async with engine.begin() as db:
        uid = (await identity(request, db))["id"]
        await storage.lifecycle_lock(db)
        job = await owned(db, key, uid, True)
        if not job["finished_at"]:
            raise HTTPException(409, "请先取消任务，等待停止后再删除")
        await db.execute(
            text("UPDATE jobs SET deleted_at=coalesce(deleted_at,now()) WHERE id=:id"),
            {"id": key},
        )
        return await owned(db, key, uid)


@router.get("/{key}/result")
async def download(key: UUID, request: Request):
    async with engine.begin() as db:
        uid = (await identity(request, db))["id"]
        job = await owned(db, key, uid)
        alive(job)
        if job["state"] != "succeeded":
            raise HTTPException(409, "任务尚未生成结果")
        await available(db, job["processor"])
        result = await one(
            db,
            """SELECT f.id,f.mime FROM job_files r JOIN files f ON f.id=r.file_id
    WHERE r.job_id=:key AND r.position=0 AND f.owner_id=:uid AND f.revoked_at IS NULL""",
            key=key,
            uid=uid,
        )
        if not result or not storage.path(result["id"]).is_file():
            raise HTTPException(410, "结果文件不可用")
        ext = next(k for k, v in MIME.items() if v == result["mime"])
        filename = (
            ("images" if job["processor"] == "image-to-pdf" else job["processor"])
            + "-"
            + key.hex[:8]
            + "."
            + ext
        )
        if os.getenv("BIZ_ACCEL") == "1":
            return Response(
                media_type=result["mime"],
                headers={
                    "X-Accel-Redirect": "/_results/" + result["id"].hex,
                    "Content-Disposition": f'attachment; filename="{filename}"',
                },
            )
        return OpenResult(
            storage.path(result["id"]), filename=filename, media_type=result["mime"]
        )


class OpenResult(FileResponse):
    """Open before sending headers. Preserve Starlette ranges and conditional headers."""

    @asynccontextmanager
    async def _open_file(self):
        yield self.handle

    async def __call__(self, scope, receive, send):
        async with AsyncExitStack() as stack:
            try:
                self.handle = await stack.enter_async_context(super()._open_file())
            except FileNotFoundError:
                await Response(status_code=410)(scope, receive, send)
                return
            self.stat_result = os.fstat(self.handle.fileno())
            self.set_stat_headers(self.stat_result)
            # A pathsend extension would reopen the path after the expiry check.
            extensions = dict(scope.get("extensions", {}))
            extensions.pop("http.response.pathsend", None)
            await super().__call__({**scope, "extensions": extensions}, receive, send)
