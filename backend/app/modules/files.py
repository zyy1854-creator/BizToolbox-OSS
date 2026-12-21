"""One raw file per request. Do not receive or persist client paths."""

import asyncio
import hashlib
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import text
from starlette.requests import ClientDisconnect

from app.core import storage
from app.core.conversions import MIME, SIGNATURE, TOOLS
from app.core.database import engine, one
from app.core.security import identity

from .catalog import available

router = APIRouter(prefix="/api/files")


async def reserve(request, key, size, mime):
    async with engine.begin() as db:
        actor = await identity(request, db)
        tool = request.headers.get("x-processor", "image-to-pdf")
        await available(db, tool)
        ext = request.headers.get("x-file-ext", "").lower()
        if ext == "jpeg":
            ext = "jpg"
        if tool not in TOOLS or ext not in TOOLS[tool][0] or MIME.get(ext) != mime:
            raise HTTPException(415, "文件扩展名、类型与工具不匹配")
        policy = await one(db, "SELECT max_upload_mb FROM settings WHERE id=1")
        if (
            not 0
            < size
            <= min(policy["max_upload_mb"] * storage.MIB, storage.MAX_BATCH)
        ):
            raise HTTPException(413, "文件为空或超过上传上限")
        await storage.lifecycle_lock(db)
        await storage.check_quota(db, actor["id"], size)
        await db.execute(
            text("""INSERT INTO files(id,owner_id,kind,mime,size_bytes,expires_at)
   VALUES (:key,:uid,'input',:mime,:size,now()+interval '4 minutes')"""),
            {"key": key, "uid": actor["id"], "mime": mime, "size": size},
        )
        return SIGNATURE[ext]


async def discard(key):
    try:
        await asyncio.to_thread(storage.path(key).unlink, missing_ok=True)
    except OSError:
        return  # reservation will expire
    async with engine.begin() as db:
        await db.execute(
            text(
                "UPDATE files SET revoked_at=now(),purged_at=now() WHERE id=:id AND expires_at IS NOT NULL"
            ),
            {"id": key},
        )


@router.post("", status_code=201)
async def upload(request: Request):
    mime = request.headers.get("content-type", "").lower()
    try:
        size = int(request.headers.get("content-length", ""))
    except ValueError:
        raise HTTPException(411, "请提供文件长度") from None
    key = uuid4()
    signature = await reserve(request, key, size, mime)
    complete = False
    try:
        await asyncio.to_thread(storage.check_space, size)
        hashed = hashlib.sha256()
        prefix = bytearray()
        received = 0
        async with asyncio.timeout(180):
            with storage.path(key).open("xb") as out:
                async for block in request.stream():
                    received += len(block)
                    if received > size:
                        raise HTTPException(413, "上传超出声明大小")
                    prefix.extend(block[: 8 - len(prefix)])
                    hashed.update(block)
                    await asyncio.to_thread(out.write, block)
        if received != size or not prefix.startswith(signature):
            raise HTTPException(415, "文件内容与声明类型不符")
        async with engine.begin() as db:
            await identity(request, db)
            row = await one(
                db,
                """UPDATE files SET sha256=:sha,expires_at=now()+interval '15 minutes'
    WHERE id=:id AND revoked_at IS NULL AND expires_at>now() RETURNING id,expires_at""",
                sha=hashed.hexdigest(),
                id=key,
            )
            if not row:
                raise HTTPException(410, "上传已过期，请重新上传")
        complete = True
        return row
    except (TimeoutError, ClientDisconnect):
        raise HTTPException(408, "上传中断，请重试") from None
    except OSError:
        raise HTTPException(507, "临时存储空间不足或无法写入，请稍后重试") from None
    finally:
        if not complete:
            await discard(key)


@router.delete("/{key}")
async def remove_unbound(key: UUID, request: Request):
    async with engine.begin() as db:
        actor = await identity(request, db)
        await storage.lifecycle_lock(db)
        row = await one(
            db,
            """UPDATE files SET revoked_at=now() WHERE id=:key AND owner_id=:uid
    AND kind='input' AND expires_at IS NOT NULL RETURNING id""",
            key=key,
            uid=actor["id"],
        )
        if not row:
            raise HTTPException(404, "文件不可用")
    return {"deleted": True}
