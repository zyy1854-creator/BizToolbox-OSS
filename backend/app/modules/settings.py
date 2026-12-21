import base64
import binascii
from io import BytesIO
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from PIL import Image, UnidentifiedImageError
from pydantic import Field, field_validator
from sqlalchemy import text

from app.core.database import audit, engine, one
from app.core.security import identity, lock_settings, offline

from .accounts import Input, Name

router = APIRouter(prefix="/api")


class Settings(Input):
    name: Name
    logo: str = Field(max_length=360000)
    retention_minutes: int = Field(ge=1, le=10080)
    audit_days: int = Field(ge=1, le=3650)
    max_upload_mb: int = Field(ge=1, le=1024)
    software: bool
    sharing: bool
    dingtalk: bool
    feishu: bool
    wecom: bool
    auto_register: bool

    @field_validator("logo")
    @classmethod
    def check_logo(cls, value):
        if not value:
            return ""
        try:
            header, encoded = value.split(",", 1)
            data = base64.b64decode(encoded, validate=True)
            if len(data) > 256 * 1024:
                raise ValueError()
            with Image.open(BytesIO(data), formats=["PNG", "JPEG"]) as image:
                if (
                    max(image.size) > 512
                    or header != "data:" + image.get_format_mimetype() + ";base64"
                ):
                    raise ValueError()
                image.load()
        except (
            UnidentifiedImageError,
            ValueError,
            OSError,
            binascii.Error,
            Image.DecompressionBombError,
            SyntaxError,
        ):
            raise ValueError(
                "请上传 512 像素以内、不超过 256 KB 的 PNG 或 JPEG 图片"
            ) from None
        return value


@router.get("/bootstrap")
async def bootstrap():
    async with engine.begin() as db:
        row = await one(db, "SELECT initialized,name,logo FROM settings WHERE id=1")
        return {**row, "offline": offline()}


@router.get("/settings")
async def read(request: Request):
    async with engine.begin() as db:
        user = await identity(request, db)
        row = await one(db, "SELECT * FROM settings WHERE id=1")
        keys = (
            Settings.model_fields
            if user["admin"]
            else (
                "name",
                "logo",
                "software",
                "sharing",
                "retention_minutes",
                "max_upload_mb",
            )
        )
        return {key: row[key] for key in keys}


@router.put("/admin/settings")
async def save(body: Settings, request: Request):
    async with engine.begin() as db:
        old = await lock_settings(db)
        user = await identity(request, db, admin=True)
        values = body.model_dump()
        # Keys come only from the fixed schema, never the request.
        clauses = ", ".join(f"{k}=:{k}" for k in Settings.model_fields)
        await db.execute(text(f"UPDATE settings SET {clauses} WHERE id=1"), values)
        changed = sorted(k for k in values if old[k] != values[k])
        if changed:
            # Only server-defined numeric and boolean values may enter the log.
            changes = [
                f"{k}={str(values[k]).lower()}"
                if isinstance(values[k], (bool, int))
                else k
                for k in changed
            ]
            await audit(db, user["id"], "settings." + ",".join(changes))
        return values


@router.get("/modules/{module}")
async def module_access(module: Literal["software", "sharing"], request: Request):
    async with engine.begin() as db:
        await identity(request, db)
        settings = await one(db, "SELECT software,sharing FROM settings WHERE id=1")
        if not settings[module]:
            raise HTTPException(403, "模块已关闭")
        return {"module": module, "enabled": True}
