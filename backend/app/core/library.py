"""Only opaque bytes live here. Never parse, import, extract or serve them inline."""

import asyncio
import hashlib
import os
import re
import shutil
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import text
from starlette.requests import ClientDisconnect

from .database import engine, one
from .storage import MIB

ROOT = Path(os.getenv("BIZ_LIBRARY_ROOT", "./.data/library")).resolve()
QUOTA = int(os.getenv("BIZ_LIBRARY_MB", "20480")) * MIB


def path(key):
    return ROOT / UUID(str(key)).hex


async def access(db, request, module, admin=False, lock=False):
    # The maintenance process only collects abandoned uploads and has no API secrets.
    from .security import identity

    policy = await one(
        db,
        "SELECT software,sharing,max_upload_mb FROM settings WHERE id=1"
        + (" FOR SHARE" if lock else ""),
    )
    actor = await identity(request, db, admin=admin)
    if not policy[module]:
        raise HTTPException(403, "模块已关闭")
    return actor, policy["max_upload_mb"] * MIB


async def reserve(request, module, key):
    async with engine.begin() as db:
        actor, limit = await access(
            db, request, module, admin=module == "software", lock=True
        )
        ext = request.headers.get("x-file-ext", "bin").lower()
        if (
            not re.fullmatch("[a-z0-9]{1,12}", ext)
            or request.headers.get("content-type") != "application/octet-stream"
        ):
            raise HTTPException(415, "请使用二进制附件和有效扩展名")
        try:
            size = int(request.headers.get("content-length", ""))
        except ValueError:
            raise HTTPException(411, "请提供文件长度") from None
        if not 0 < size <= limit:
            raise HTTPException(413, "附件为空或超过平台上传上限")
        await db.execute(text("SELECT pg_advisory_xact_lock(7310022)"))
        used = await one(
            db,
            """SELECT coalesce(sum(size_bytes),0) AS total,
    count(*) FILTER (WHERE owner_id=:uid AND expires_at IS NOT NULL) AS staged FROM library_assets""",
            uid=actor["id"],
        )
        if used["total"] + size > QUOTA:
            raise HTTPException(507, "长期附件空间不足，请联系管理员")
        if used["staged"] >= 10:
            raise HTTPException(429, "待提交的附件过多，请稍后重试")
        await db.execute(
            text("""INSERT INTO library_assets(id,owner_id,module,extension,size_bytes,expires_at)
       VALUES(:id,:uid,:module,:ext,:size,now()+interval '15 minutes')"""),
            {"id": key, "uid": actor["id"], "module": module, "ext": ext, "size": size},
        )
        return size


async def receive(request, module):
    key = uuid4()
    size = await reserve(request, module, key)
    target = path(key)
    complete = False
    try:
        ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
        if shutil.disk_usage(ROOT).free < size + 256 * MIB:
            raise HTTPException(507, "磁盘剩余空间不足")
        digest = hashlib.sha256()
        count = 0
        async with asyncio.timeout(600):
            with target.open("xb") as stream:
                async for block in request.stream():
                    count += len(block)
                    if count > size:
                        raise HTTPException(413, "上传超出声明长度")
                    digest.update(block)
                    await asyncio.to_thread(stream.write, block)
        sha = digest.hexdigest()
        expected = request.headers.get("x-content-sha256", "").lower()
        if count != size or (expected and expected != sha):
            raise HTTPException(422, "文件长度或 SHA-256 校验失败")
        async with engine.begin() as db:
            actor, limit = await access(
                db, request, module, admin=module == "software", lock=True
            )
            row = await one(
                db,
                """UPDATE library_assets SET sha256=:sha,expires_at=now()+interval '15 minutes'
        WHERE id=:id AND owner_id=:uid AND expires_at>clock_timestamp() AND size_bytes<=:limit
        RETURNING id,sha256,size_bytes,expires_at""",
                sha=sha,
                id=key,
                uid=actor["id"],
                limit=limit,
            )
            if not row:
                raise HTTPException(410, "附件已失效，请重新上传")
            complete = True
            return row
    except (TimeoutError, ClientDisconnect):
        raise HTTPException(408, "附件上传中断") from None
    except OSError:
        raise HTTPException(507, "附件空间不足或无法写入") from None
    finally:
        # A committed upload has a digest. Leave failed reservations to the same
        # idempotent collector as interrupted requests and process crashes.
        if not complete:
            async with engine.begin() as db:
                await db.execute(
                    text(
                        "UPDATE library_assets SET expires_at=now() WHERE id=:id AND sha256 IS NULL"
                    ),
                    {"id": key},
                )


async def bind(db, key, uid, module, limit, resource, revision):
    row = await one(
        db,
        """UPDATE library_assets SET expires_at=NULL,resource_id=:resource,bound_revision=:revision
 WHERE id=:id AND owner_id=:uid AND module=:module AND size_bytes<=:limit
 AND expires_at>clock_timestamp() AND sha256 IS NOT NULL RETURNING id""",
        id=key,
        uid=uid,
        module=module,
        resource=resource,
        revision=revision,
        limit=limit,
    )
    if not row:
        raise HTTPException(409, "附件无效、已使用或已过期，请重新上传")


async def collect():
    # Only unbound uploads can expire. Never search the volume by filename.
    async with engine.begin() as db:
        expired = (
            (
                await db.execute(
                    text("""SELECT id FROM library_assets
       WHERE expires_at<=now() ORDER BY expires_at LIMIT 100 FOR UPDATE SKIP LOCKED""")
                )
            )
            .scalars()
            .all()
        )
    for key in expired:
        try:
            await asyncio.to_thread(path(key).unlink, missing_ok=True)
        except OSError:
            continue
        async with engine.begin() as db:
            await db.execute(
                text("DELETE FROM library_assets WHERE id=:id AND expires_at<=now()"),
                {"id": key},
            )
