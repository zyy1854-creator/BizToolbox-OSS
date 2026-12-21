"""Link metadata only. The API never requests the destination."""

from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field, HttpUrl
from sqlalchemy import text

from app.core.database import audit, engine, one
from app.core.security import identity, offline, site

from .accounts import Input

router = APIRouter(prefix="/api")


class Link(Input):
    name: str = Field(min_length=1, max_length=64, pattern=r"\S")
    url: HttpUrl
    enabled: bool = Field(strict=True)
    position: int = Field(strict=True, ge=0, le=9999)


async def listing(request, admin):
    async with engine.begin() as db:
        await identity(request, db, admin=admin)
        if offline() and not admin:
            return []
        rows = await db.execute(
            text(
                "SELECT * FROM external_links WHERE enabled OR :all_rows ORDER BY position,name,id"
            ),
            {"all_rows": admin},
        )
        return rows.mappings().all()


@router.get("/links")
async def public(request: Request):
    return await listing(request, False)


@router.get("/admin/links")
async def manage(request: Request):
    return await listing(request, True)


async def save(request, key, body=None, create=False):
    async with engine.begin() as db:
        actor = await identity(request, db, admin=True)
        values = {"id": key}
        if body is None:
            action = "delete"
            sql = "DELETE FROM external_links WHERE id=:id"
        else:
            url = body.url
            if (
                url.scheme != "https"
                or url.username
                or url.password
                or not url.host
                or url.host.rstrip(".") == site.hostname.rstrip(".")
            ):
                raise HTTPException(
                    422, "仅支持其他主机的 HTTPS 地址，请移除账号和密码"
                )
            values.update(body.model_dump(mode="json"))
            if create:
                action = "create"
                sql = "INSERT INTO external_links(id,name,url,enabled,position) VALUES(:id,:name,:url,:enabled,:position)"
            else:
                action = "update"
                sql = "UPDATE external_links SET name=:name,url=:url,enabled=:enabled,position=:position WHERE id=:id"
        if not await one(db, sql + " RETURNING id", **values):
            raise HTTPException(404, "外链不存在")
        await audit(db, actor["id"], "link." + action + "." + key.hex)
        return {"id": key}


@router.post("/admin/links", status_code=201)
async def create(body: Link, request: Request):
    return await save(request, uuid4(), body, True)


@router.put("/admin/links/{key}")
async def update(key: UUID, body: Link, request: Request):
    return await save(request, key, body)


@router.delete("/admin/links/{key}")
async def remove(key: UUID, request: Request):
    return await save(request, key)
