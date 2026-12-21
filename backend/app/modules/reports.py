"""UTC daily activity and live queue. No filenames, parameters or file content."""

from datetime import UTC, date, datetime, time, timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy import text

from app.core.database import engine, one
from app.core.security import identity

from .catalog import TOOLS

router = APIRouter(prefix="/api/admin")


def period(day):
    if day == date.max:
        raise HTTPException(422, "日期超出范围")
    start = datetime.combine(day, time.min, UTC)
    return {"start": start, "end": start + timedelta(days=1)}


@router.get("/report")
async def report(request: Request, day: date, tool: str = ""):
    if tool and tool not in TOOLS:
        raise HTTPException(422, "请选择已安装工具")
    async with engine.begin() as db:
        await identity(request, db, admin=True)
        counters = (
            await db.execute(
                text("""SELECT tool_id,uses FROM usage_daily WHERE day=:day"""),
                {"day": day},
            )
        ).all()
        finished = (
            await db.execute(
                text("""SELECT processor,
      count(*) FILTER (WHERE state='succeeded') AS succeeded,
      count(*) FILTER (WHERE state='failed') AS failed,
      count(*) FILTER (WHERE state='cancelled') AS cancelled
      FROM jobs WHERE finished_at>=:start AND finished_at<:end GROUP BY processor"""),
                period(day),
            )
        ).mappings()
        queues = (
            await db.execute(
                text("""SELECT processor,
       count(*) FILTER (WHERE state='queued') AS queued,
       count(*) FILTER (WHERE state IN ('running','cancelling')) AS running
       FROM jobs WHERE state IN ('queued','running','cancelling') GROUP BY processor""")
            )
        ).mappings()
        rows = {
            key: {
                "id": key,
                "uses": 0,
                "succeeded": 0,
                "failed": 0,
                "cancelled": 0,
                "queued": 0,
                "running": 0,
            }
            for key in TOOLS
            if not tool or key == tool
        }
        for key, count in counters:
            if key in rows:
                rows[key]["uses"] = count
        for group in (finished, queues):
            for values in group:
                key = values["processor"]
                if key in rows:
                    rows[key].update(
                        {k: v for k, v in values.items() if k != "processor"}
                    )
        return list(rows.values())


@router.get("/records")
async def records(
    request: Request,
    day: date,
    kind: Literal["audit", "downloads"] = "audit",
    before: int = Query(default=2**63 - 1, ge=1, le=2**63 - 1),
):
    async with engine.begin() as db:
        await identity(request, db, admin=True)
        policy = await one(db, "SELECT audit_days FROM settings WHERE id=1")
        fields = (
            "l.action,l.target_id FROM audit_logs"
            if kind == "audit"
            else "l.module,l.resource_id,l.revision,l.asset_id FROM download_logs"
        )
        data = (
            (
                await db.execute(
                    text(f"""SELECT l.id::text AS id,l.created_at,l.actor_id,u.display_name AS actor,{fields} l
      JOIN users u ON u.id=l.actor_id
      WHERE l.created_at>=:start AND l.created_at<:end AND l.id<:before
      ORDER BY l.id DESC LIMIT 51"""),
                    {**period(day), "before": before},
                )
            )
            .mappings()
            .all()
        )
        return {
            "retention": policy["audit_days"],
            "items": data[:50],
            "next": data[49]["id"] if len(data) > 50 else None,
        }
