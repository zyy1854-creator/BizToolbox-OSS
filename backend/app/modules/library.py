"""Software releases and moderated shares. Only current revisions may be downloaded."""

import asyncio
import os
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse, RedirectResponse, Response
from pydantic import Field, HttpUrl, StringConstraints
from sqlalchemy import text

from app.core import library, storage
from app.core.database import audit, engine, one
from app.core.security import offline, site

from .accounts import Input

router = APIRouter(prefix="/api")
Module = Literal["software", "sharing"]
Title = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)
]
Description = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
]
Revision = Annotated[int, Field(ge=1, le=2147483647, strict=True)]


class Category(Input):
    name: Title


class Release(Category):
    category_id: UUID
    version: Title
    description: str = Field(default="", max_length=2000)
    license_note: Description
    enabled: bool = Field(strict=True)
    asset_id: UUID | None = None
    website: HttpUrl | None = None


class EditRelease(Release):
    revision: Revision


class Share(Category):
    description: Description
    asset_id: UUID


class EditShare(Share):
    revision: Revision


class Review(Input):
    revision: Revision
    decision: Literal["published", "rejected", "removed"]
    reason: str = Field(default="", max_length=500)


def conflict():
    return HTTPException(409, "记录已更新或状态已变化，请刷新后重试")


async def record(db, actor, action, row):
    await audit(db, actor["id"], f"{action}.{row['id'].hex}.{row['revision']}")
    return row


@router.post("/{module}/uploads", status_code=201)
async def upload(module: Module, request: Request):
    return await library.receive(request, module)


@router.post("/software/categories", status_code=201)
async def add_category(request: Request, body: Category):
    return await category(request, body, None)


@router.put("/software/categories/{key}")
async def rename_category(request: Request, body: Category, key: UUID):
    return await category(request, body, key)


async def category(request, body, key):
    async with engine.begin() as db:
        actor, _ = await library.access(db, request, "software", admin=True, lock=True)
        await db.execute(text("SELECT pg_advisory_xact_lock(7310023)"))
        category_id = key or uuid4()
        if await one(
            db,
            "SELECT id FROM software_categories WHERE lower(name)=lower(:name) AND id<>:key",
            name=body.name,
            key=category_id,
        ):
            raise HTTPException(409, "分类名称已存在")
        sql = (
            "UPDATE software_categories SET name=:name WHERE id=:id"
            if key
            else "INSERT INTO software_categories(id,name) VALUES(:id,:name)"
        )
        row = await one(db, sql + " RETURNING id,name", id=category_id, name=body.name)
        if not row:
            raise HTTPException(404, "分类不存在")
        await audit(
            db,
            actor["id"],
            "category." + ("rename" if key else "create") + "." + row["id"].hex,
        )
        return row


@router.delete("/software/categories/{key}")
async def remove_category(request: Request, key: UUID):
    async with engine.begin() as db:
        actor, _ = await library.access(db, request, "software", admin=True, lock=True)
        if not await one(
            db, "SELECT id FROM software_categories WHERE id=:id FOR UPDATE", id=key
        ):
            raise HTTPException(404, "分类不存在")
        if await one(
            db, "SELECT id FROM software_releases WHERE category_id=:id LIMIT 1", id=key
        ):
            raise HTTPException(409, "该分类仍有软件版本，请先调整分类")
        await db.execute(
            text("DELETE FROM software_categories WHERE id=:id"), {"id": key}
        )
        await audit(db, actor["id"], "category.delete." + key.hex)
        return {"id": key}


@router.get("/software")
async def software(
    request: Request, q: str = Query("", max_length=80), category_id: UUID | None = None
):
    async with engine.begin() as db:
        actor, _ = await library.access(db, request, "software")
        categories = (
            (await db.execute(text("SELECT * FROM software_categories ORDER BY name")))
            .mappings()
            .all()
        )
        rows = (
            (
                await db.execute(
                    text("""SELECT r.*,c.name AS category,a.size_bytes,a.sha256,a.extension
    FROM software_releases r JOIN software_categories c ON c.id=r.category_id
    LEFT JOIN library_assets a ON a.id=r.asset_id
    WHERE (r.enabled OR :admin) AND strpos(lower(r.name),lower(:q))>0
    AND (CAST(:category AS uuid) IS NULL OR r.category_id=:category)
    ORDER BY r.name,r.updated_at DESC"""),
                    {"admin": actor["admin"], "q": q.strip(), "category": category_id},
                )
            )
            .mappings()
            .all()
        )
        return {"categories": categories, "items": rows}


@router.post("/software", status_code=201)
async def create_software(body: Release, request: Request):
    return await save_release(request, body)


@router.put("/software/{key}")
async def update_software(key: UUID, body: EditRelease, request: Request):
    return await save_release(request, body, key)


async def save_release(request, body, key=None):
    async with engine.begin() as db:
        actor, limit = await library.access(
            db, request, "software", admin=True, lock=True
        )
        url = body.website
        if bool(url) == bool(body.asset_id):
            raise HTTPException(422, "请选择一个文件或一个官网地址")
        if url and (
            url.scheme != "https"
            or url.username
            or url.password
            or not url.host
            or url.host.rstrip(".") == site.hostname.rstrip(".")
        ):
            raise HTTPException(422, "请使用不含账号和密码的外部 HTTPS 官网地址")
        if not await one(
            db,
            "SELECT id FROM software_categories WHERE id=:id FOR KEY SHARE",
            id=body.category_id,
        ):
            raise HTTPException(422, "请先选择有效分类")
        await db.execute(text("SELECT pg_advisory_xact_lock(7310024)"))
        uid = key or uuid4()
        if await one(
            db,
            """SELECT id FROM software_releases WHERE lower(name)=lower(:name) AND lower(version)=lower(:version)
    AND id<>:id LIMIT 1""",
            name=body.name,
            version=body.version,
            id=uid,
        ):
            raise HTTPException(409, "该软件版本已存在")
        old = None
        if key:
            old = await one(
                db, "SELECT * FROM software_releases WHERE id=:id FOR UPDATE", id=key
            )
            if not old:
                raise HTTPException(404, "软件版本不存在")
            if old["revision"] != body.revision:
                raise conflict()
        if body.asset_id and (not old or old["asset_id"] != body.asset_id):
            await library.bind(
                db,
                body.asset_id,
                actor["id"],
                "software",
                limit,
                uid,
                old["revision"] + 1 if old else 1,
            )
        sql = (
            """UPDATE software_releases SET name=:name,category_id=:category_id,version=:version,
    description=:description,license_note=:license_note,enabled=:enabled,asset_id=:asset_id,website=:website,
    revision=revision+1,updated_at=now() WHERE id=:id"""
            if key
            else """
    INSERT INTO software_releases(id,name,category_id,version,description,license_note,enabled,asset_id,website)
    VALUES(:id,:name,:category_id,:version,:description,:license_note,:enabled,:asset_id,:website)"""
        )
        values = body.model_dump(exclude={"revision", "website"})
        row = await one(
            db,
            sql + " RETURNING id,revision",
            id=uid,
            website=str(url) if url else None,
            **values,
        )
        return await record(
            db, actor, "software." + ("publish" if body.enabled else "disable"), row
        )


@router.get("/sharing")
async def shares(request: Request):
    async with engine.begin() as db:
        actor, _ = await library.access(db, request, "sharing")
        return (
            (
                await db.execute(
                    text("""SELECT s.*,u.display_name AS author,a.size_bytes,a.sha256,a.extension
    FROM shared_tools s JOIN users u ON u.id=s.author_id JOIN library_assets a ON a.id=s.asset_id
    WHERE s.state='published' OR s.author_id=:uid OR :admin
    ORDER BY s.updated_at DESC"""),
                    {"uid": actor["id"], "admin": actor["admin"]},
                )
            )
            .mappings()
            .all()
        )


@router.post("/sharing", status_code=201)
async def submit(body: Share, request: Request):
    return await save_share(request, body)


@router.put("/sharing/{key}")
async def replace_share(key: UUID, body: EditShare, request: Request):
    return await save_share(request, body, key)


async def save_share(request, body, key=None):
    async with engine.begin() as db:
        actor, limit = await library.access(db, request, "sharing", lock=True)
        if key:
            old = await one(
                db,
                "SELECT revision FROM shared_tools WHERE id=:id AND author_id=:uid FOR UPDATE",
                id=key,
                uid=actor["id"],
            )
            if not old:
                raise HTTPException(404, "分享不存在")
            if body.revision != old["revision"]:
                raise conflict()
        share_id = key or uuid4()
        await library.bind(
            db,
            body.asset_id,
            actor["id"],
            "sharing",
            limit,
            share_id,
            body.revision + 1 if key else 1,
        )
        sql = (
            """UPDATE shared_tools SET name=:name,description=:description,asset_id=:asset_id,
    state='pending',reason='',revision=revision+1,updated_at=now() WHERE id=:id"""
            if key
            else """
    INSERT INTO shared_tools(id,author_id,name,description,asset_id,state)
    VALUES(:id,:uid,:name,:description,:asset_id,'pending')"""
        )
        row = await one(
            db,
            sql + " RETURNING id,revision",
            id=share_id,
            uid=actor["id"],
            **body.model_dump(exclude={"revision"}),
        )
        return await record(db, actor, "sharing.submit", row)


@router.post("/sharing/{key}/review")
async def review(key: UUID, body: Review, request: Request):
    async with engine.begin() as db:
        actor, _ = await library.access(db, request, "sharing", admin=True, lock=True)
        reason = body.reason.strip() if body.decision != "published" else ""
        if body.decision == "rejected" and not reason:
            raise HTTPException(422, "请填写驳回原因")
        row = await one(
            db,
            """UPDATE shared_tools SET state=:decision,reason=:reason,revision=revision+1,updated_at=now()
    WHERE id=:id AND revision=:revision AND state=:previous RETURNING id,revision""",
            decision=body.decision,
            reason=reason,
            id=key,
            revision=body.revision,
            previous="published" if body.decision == "removed" else "pending",
        )
        if not row:
            raise conflict()
        return await record(db, actor, "sharing." + body.decision, row)


async def resolve(db, module, key, revision, request, lock=False):
    actor, _ = await library.access(db, request, module, lock=lock)
    if module == "software":
        sql = "SELECT asset_id,website FROM software_releases WHERE enabled AND id=:id AND revision=:rev"
    else:
        sql = """SELECT asset_id,NULL AS website FROM shared_tools WHERE id=:id AND revision=:rev
    AND (state='published' OR author_id=:uid OR :admin)"""
    row = await one(
        db,
        sql + (" FOR SHARE" if lock else ""),
        id=key,
        rev=revision,
        uid=actor["id"],
        admin=actor["admin"],
    )
    if not row:
        raise HTTPException(404, "附件不可用或版本已更新")
    return actor, row


@router.get("/{module}/{key}/download")
async def download(module: Module, key: UUID, revision: int, request: Request):
    async with engine.begin() as db:
        _, row = await resolve(db, module, key, revision, request)
        if row["website"] and offline():
            raise HTTPException(403, "离线模式不提供官网跳转")
        if row["asset_id"]:
            asset = await one(
                db,
                "SELECT * FROM library_assets WHERE id=:id AND module=:module AND expires_at IS NULL",
                id=row["asset_id"],
                module=module,
            )
            if not asset:
                raise HTTPException(410, "附件缺失")
            file = library.path(asset["id"])
    if row["asset_id"]:
        try:
            valid = await asyncio.to_thread(storage.digest, file) == asset["sha256"]
        except OSError:
            valid = False
        if not valid:
            raise HTTPException(409, "附件校验失败，请联系管理员")
    # Recheck both the session and the exact approved revision after disk I/O.
    async with engine.begin() as db:
        actor, current = await resolve(db, module, key, revision, request, True)
        await db.execute(
            text("""INSERT INTO download_logs(actor_id,module,resource_id,revision,asset_id)
    VALUES(:uid,:module,:key,:revision,:asset)"""),
            {
                "uid": actor["id"],
                "module": module,
                "key": key,
                "revision": revision,
                "asset": current["asset_id"],
            },
        )
    if row["website"]:
        return RedirectResponse(
            row["website"], status_code=303, headers={"Referrer-Policy": "no-referrer"}
        )
    name = f"{module}-{key.hex[:12]}-r{revision}.{asset['extension']}"
    headers = {
        "Content-Disposition": f'attachment; filename="{name}"',
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; sandbox",
    }
    if os.getenv("BIZ_ACCEL") == "1":
        return Response(
            media_type="application/octet-stream",
            headers={**headers, "X-Accel-Redirect": "/_library/" + asset["id"].hex},
        )
    return FileResponse(file, media_type="application/octet-stream", headers=headers)
