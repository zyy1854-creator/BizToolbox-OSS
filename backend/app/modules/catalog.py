"""The same public manifests drive the API and Vite's lazy entry points."""

import json
import re
from datetime import date
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from pydantic import UUID4, Field
from sqlalchemy import text

from app.core.conversions import TOOLS as CONVERTERS
from app.core.database import audit, engine, one
from app.core.security import identity, lock_settings

from .accounts import Input

router = APIRouter(prefix="/api")


def installed():
    base = Path(__file__).resolve().parents[2]
    root = base / "tools"
    if not root.is_dir():
        root = base.parent / "frontend/src/tools"
    result = {}
    for path in sorted(root.glob("*/manifest.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        key = data["id"]
        if (
            not re.fullmatch("[a-z0-9]+(?:-[a-z0-9]+)*", key)
            or key != path.parent.name
            or key in result
            or data["processing"] != ("server" if key in CONVERTERS else "browser")
            or (key in CONVERTERS and data["version"] != "1.0.0")
            or data["type"] != "tool"
            or data["apiVersion"] != 1
        ):
            raise RuntimeError(f"Invalid public tool {path.parent.name}")
        result[key] = data
    if not result:
        raise RuntimeError("No public tool manifests found")
    return result


TOOLS = installed()
CAPABILITIES = {"json", "qr-encode", "image-pdf"}


class Override(Input):
    enabled: bool = Field(strict=True)
    position: int = Field(ge=0, le=9999, strict=True)


class Success(Input):
    event_id: UUID4


def describe(key, override=None):
    if key not in TOOLS:
        raise HTTPException(404, "工具不可用")
    manifest = TOOLS[key]
    missing = sorted(set(manifest.get("capabilities", [])) - CAPABILITIES)
    return {
        **manifest,
        "missing": missing,
        "position": override["position"] if override else 100,
        "enabled": not missing and (override["enabled"] if override else True),
    }


async def available(db, key):
    row = await one(
        db, "SELECT enabled,position FROM tool_settings WHERE tool_id=:key", key=key
    )
    tool = describe(key, row)
    if not tool["enabled"]:
        raise HTTPException(404, "工具不可用")
    return tool


async def listing(request, admin):
    async with engine.begin() as db:
        await identity(request, db, admin=admin)
        rows = (await db.execute(text("SELECT * FROM tool_settings"))).mappings()
        prefs = {row["tool_id"]: row for row in rows}
        tools = [describe(key, prefs.get(key)) for key in TOOLS]
        return sorted(
            [t for t in tools if admin or t["enabled"]],
            key=lambda t: (t["position"], t["id"]),
        )


@router.get("/tools")
async def catalog(request: Request):
    return await listing(request, False)


async def worker_engines(db):
    # A new worker must not inherit capabilities from a previous build.
    return await one(
        db,
        """SELECT
    EXISTS (SELECT 1 FROM heartbeats h WHERE h.service='worker-office' AND h.seen_at=w.seen_at) AS office,
    EXISTS (SELECT 1 FROM heartbeats h WHERE h.service='worker-ocr' AND h.seen_at=w.seen_at) AS ocr
    FROM heartbeats w WHERE w.service='worker' AND w.seen_at>now()-interval '20 seconds'""",
    )


@router.get("/tools/{key}")
async def detail(key: str, request: Request):
    async with engine.begin() as db:
        await identity(request, db)
        tool = await available(db, key)
        if key in ("word-to-pdf", "pdf-to-word"):
            status = await worker_engines(db)
            tool["engines"] = dict(status) if status else None
        return tool


@router.get("/admin/tools")
async def manage(request: Request):
    return await listing(request, True)


@router.put("/admin/tools/{key}")
async def update(key: str, body: Override, request: Request):
    async with engine.begin() as db:
        await lock_settings(db)
        actor = await identity(request, db, admin=True)
        tool = describe(key, body.model_dump())
        if body.enabled and tool["missing"]:
            raise HTTPException(409, "缺少运行能力，无法启用")
        await db.execute(
            text("""
          INSERT INTO tool_settings(tool_id,enabled,position) VALUES (:key,:enabled,:position)
          ON CONFLICT (tool_id) DO UPDATE SET enabled=excluded.enabled,position=excluded.position
        """),
            {"key": key, **body.model_dump()},
        )
        await audit(db, actor["id"], f"tool.{key}.{body.enabled}.{body.position}")
        return tool


@router.post("/tools/{key}/uses")
async def count_success(key: str, body: Success, request: Request):
    async with engine.begin() as db:
        await identity(request, db)
        tool = await available(db, key)
        if tool["processing"] != "browser":
            raise HTTPException(403, "服务器任务由转换进程计数")
        # Only the winner of a concurrent retry contributes to the counter.
        row = await one(
            db,
            """
        WITH accepted AS (
          INSERT INTO usage_receipts(event_id,day) VALUES (:event,(now() at time zone 'UTC')::date)
          ON CONFLICT DO NOTHING RETURNING day
        )
        INSERT INTO usage_daily(day,tool_id,uses) SELECT day,:key,1 FROM accepted
        ON CONFLICT (day,tool_id) DO UPDATE SET uses=usage_daily.uses+1
        RETURNING uses
        """,
            event=body.event_id,
            key=key,
        )
        return {"counted": row is not None}


@router.get("/admin/usage")
async def totals(request: Request, day: date):
    async with engine.begin() as db:
        await identity(request, db, admin=True)
        rows = (
            await db.execute(
                text("SELECT tool_id,uses FROM usage_daily WHERE day=:day"),
                {"day": day},
            )
        ).mappings()
        return {row["tool_id"]: row["uses"] for row in rows}
