import secrets
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import text

from app.core.database import audit, engine, one
from app.core.security import (
    COOKIE,
    DUMMY,
    PUBLIC,
    SECURE,
    SETUP_KEY,
    csrf,
    digest,
    hash_password,
    identity,
    lock_settings,
    matches,
    public,
    revoke,
)

router = APIRouter(prefix="/api")
Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)
]
LoginName = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, to_lower=True, pattern=r"^[A-Za-z0-9_.-]{3,40}$"
    ),
]
Password = Annotated[str, Field(min_length=10, max_length=128)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Credentials(Input):
    username: LoginName
    password: Password


class Setup(Credentials):
    key: str = Field(max_length=256)
    name: Name


class NewUser(Credentials):
    display_name: Name
    admin: bool = False


class Change(Input):
    current: Password
    password: Password


class Update(Input):
    active: bool | None = None
    admin: bool | None = None
    password: Password | None = None


@router.post("/setup", status_code=201)
async def setup(body: Setup):
    async with engine.begin() as db:
        settings = await lock_settings(db)
        if settings["initialized"]:
            raise HTTPException(409, "平台已初始化")
        if not secrets.compare_digest(SETUP_KEY.encode(), body.key.encode()):
            raise HTTPException(403, "初始化密钥无效")
        user = await one(
            db,
            """
            INSERT INTO users(username,display_name,password_hash,admin,must_change)
            VALUES (:username,:username,:password,true,false) RETURNING id
        """,
            username=body.username,
            password=await hash_password(body.password),
        )
        await db.execute(
            text("UPDATE settings SET initialized=true,name=:name WHERE id=1"),
            {"name": body.name},
        )
        await audit(db, user["id"], "setup")
    return {"initialized": True}


async def issue_session(db, request, response, uid):
    await db.execute(
        text("DELETE FROM sessions WHERE digest=:old"),
        {"old": digest(request.cookies.get(COOKIE, ""))},
    )
    token = secrets.token_urlsafe(32)
    await db.execute(
        text("""
        INSERT INTO sessions(digest,user_id,expires_at)
        VALUES (:digest,:uid,now()+interval '12 hours')
    """),
        {"digest": digest(token), "uid": uid},
    )
    response.set_cookie(
        COOKIE,
        token,
        httponly=True,
        secure=SECURE,
        samesite="lax",
        max_age=43200,
        path="/",
    )
    return token


@router.post("/auth/login")
async def login(body: Credentials, request: Request, response: Response):
    async with engine.begin() as db:
        user = await one(
            db,
            """
            SELECT *, coalesce(retry_after>now(),false) AS blocked
            FROM users WHERE username=:username FOR UPDATE
        """,
            username=body.username,
        )
        valid = await matches(
            user["password_hash"]
            if user and not user["blocked"] and user["password_hash"]
            else DUMMY,
            body.password,
        )
        if (
            user
            and not user["blocked"]
            and user["active"]
            and user["password_hash"]
            and valid
        ):
            await db.execute(
                text("UPDATE users SET failures=0,retry_after=NULL WHERE id=:id"),
                {"id": user["id"]},
            )
            token = await issue_session(db, request, response, user["id"])
            return {"user": public(user), "csrf": csrf(token)}
        if user and user["active"] and not user["blocked"]:
            await db.execute(
                text("""
                UPDATE users SET failures=CASE WHEN retry_after < now()-interval '15 minutes'
                    THEN 1 ELSE least(failures+1,9) END,
                  retry_after=CASE WHEN retry_after < now()-interval '15 minutes' THEN NULL
                    WHEN failures>=4 THEN now()+interval '1 minute' * least(15,1 << least(4,failures-4)) END
                WHERE id=:id
            """),
                {"id": user["id"]},
            )
    # Commit the failed-login counter before returning an error.
    raise HTTPException(401, "登录失败，请检查账号和密码或稍后再试")


@router.get("/auth/me")
async def me(request: Request):
    async with engine.begin() as db:
        user = await identity(request, db, allow_pending=True)
        result = {"user": public(user), "csrf": csrf(request.cookies[COOKIE])}
        if not user["must_change"]:
            result["modules"] = await one(
                db, "SELECT software,sharing FROM settings WHERE id=1"
            )
        return result


@router.post("/auth/logout")
async def logout(request: Request, response: Response):
    async with engine.begin() as db:
        await identity(request, db, allow_pending=True)
        await db.execute(
            text("DELETE FROM sessions WHERE digest=:token"),
            {"token": digest(request.cookies[COOKIE])},
        )
    response.delete_cookie(COOKIE, path="/", secure=SECURE, httponly=True)
    return {"logged_out": True}


@router.post("/auth/password")
async def change_password(body: Change, request: Request, response: Response):
    async with engine.begin() as db:
        await lock_settings(db)
        user = await identity(request, db, allow_pending=True)
        # Re-read after any concurrent login/reset and hold the user lock through revocation.
        row = await one(
            db,
            "SELECT password_hash FROM users WHERE id=:uid FOR UPDATE",
            uid=user["id"],
        )
        if not row["password_hash"] or not await matches(
            row["password_hash"], body.current
        ):
            raise HTTPException(400, "当前密码不正确")
        if body.current == body.password:
            raise HTTPException(400, "新密码不能与当前密码相同")
        await db.execute(
            text("""
            UPDATE users SET password_hash=:pwd,must_change=false,failures=0,retry_after=NULL
            WHERE id=:uid
        """),
            {"pwd": await hash_password(body.password), "uid": user["id"]},
        )
        await revoke(db, user["id"])
        await audit(db, user["id"], "password.change", user["id"])
    response.delete_cookie(COOKIE, path="/", secure=SECURE, httponly=True)
    return {"logged_out": True}


@router.get("/admin/users")
async def users(request: Request):
    async with engine.begin() as db:
        await identity(request, db, admin=True)
        return (
            (await db.execute(text(f"SELECT {PUBLIC} FROM users ORDER BY id")))
            .mappings()
            .all()
        )


@router.post("/admin/users", status_code=201)
async def create(body: NewUser, request: Request):
    async with engine.begin() as db:
        await lock_settings(db)
        actor = await identity(request, db, admin=True)
        row = await one(
            db,
            f"""
            INSERT INTO users(username,display_name,password_hash,admin)
            VALUES (:name,:display,:pwd,:admin)
            ON CONFLICT (username) DO NOTHING RETURNING {PUBLIC}
        """,
            name=body.username,
            display=body.display_name,
            pwd=await hash_password(body.password),
            admin=body.admin,
        )
        if row is None:
            raise HTTPException(409, "登录名已被使用")
        await audit(db, actor["id"], "account.create", row["id"])
        return row


@router.patch("/admin/users/{uid}")
async def change_user(
    uid: Annotated[int, Path(gt=0, le=2**63 - 1)], body: Update, request: Request
):
    fields = body.model_dump(exclude_none=True)
    if len(fields) != 1:
        raise HTTPException(422, "一次只能执行一项账号操作")
    action = next(iter(fields))
    async with engine.begin() as db:
        await lock_settings(db)
        actor = await identity(request, db, admin=True)
        target = await one(db, "SELECT * FROM users WHERE id=:uid FOR UPDATE", uid=uid)
        if not target:
            raise HTTPException(404, "账号不存在")
        if body.password:
            if uid == actor["id"]:
                raise HTTPException(400, "请通过修改密码更新自己的密码")
            await db.execute(
                text("""
                UPDATE users SET password_hash=:pwd,must_change=true,failures=0,retry_after=NULL
                WHERE id=:uid
            """),
                {"pwd": await hash_password(body.password), "uid": uid},
            )
        else:
            await db.execute(
                text("""
                UPDATE users SET active=coalesce(:active, active),admin=coalesce(:admin,admin)
                WHERE id=:uid
            """),
                {"active": body.active, "admin": body.admin, "uid": uid},
            )
        if not await one(
            db,
            """
            SELECT id FROM users WHERE admin AND active AND NOT must_change AND password_hash IS NOT NULL LIMIT 1
        """,
        ):
            raise HTTPException(409, "必须保留至少一名已完成改密的本地管理员")
        await revoke(db, uid)
        detail = ""
        if action in ("active", "admin"):
            detail = ".on" if fields[action] else ".off"
        await audit(db, actor["id"], "account." + action + detail, uid)
        return await one(db, f"SELECT {PUBLIC} FROM users WHERE id=:uid", uid=uid)
