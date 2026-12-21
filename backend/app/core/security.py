import hashlib
import os
import secrets
from urllib.parse import urlsplit

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import HTTPException, Request
from sqlalchemy import text
from starlette.concurrency import run_in_threadpool

from .database import one


def offline():
    return os.getenv("BIZ_OFFLINE", "0") != "0"


ORIGIN = os.environ["BIZ_ORIGIN"]
site = urlsplit(ORIGIN)
if (
    not site.hostname
    or site.username
    or site.path
    or site.query
    or site.fragment
    or not (
        site.scheme == "https"
        or (
            site.scheme == "http" and site.hostname in {"localhost", "127.0.0.1", "::1"}
        )
    )
):
    raise RuntimeError("BIZ_ORIGIN must be an HTTPS origin or a loopback HTTP origin")
SECURE = site.scheme == "https"
COOKIE = ("__Host-" if SECURE else "") + f"biz_oss_{site.port or 'site'}"
SETUP_KEY = os.environ["BIZ_SETUP_KEY"]
if len(SETUP_KEY) < 24:
    raise RuntimeError("Generate BIZ_SETUP_KEY with scripts/configure.py")
hasher = PasswordHasher(time_cost=3, memory_cost=32768, parallelism=1)
DUMMY = hasher.hash(secrets.token_hex(32))
PUBLIC = "id, username, display_name, admin, active, must_change"


async def hash_password(password):
    return await run_in_threadpool(hasher.hash, password)


async def matches(encoded, password):
    try:
        return await run_in_threadpool(hasher.verify, encoded, password)
    except VerifyMismatchError:
        return False


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def csrf(token):
    return digest("csrf:" + token)


def public(user):
    return {
        **{k: user[k] for k in PUBLIC.split(", ")},
        "local_password": bool(user["password_hash"]),
    }


async def revoke(db, uid):
    await db.execute(text("DELETE FROM sessions WHERE user_id=:uid"), {"uid": uid})


async def identity(request: Request, db, *, admin=False, allow_pending=False):
    token = request.cookies.get(COOKIE, "")
    user = await one(
        db,
        """
        SELECT u.* FROM users u JOIN sessions s ON u.id=s.user_id
        WHERE s.digest=:digest AND s.expires_at>now() AND u.active
    """,
        digest=digest(token),
    )
    if not user:
        raise HTTPException(401, "请重新登录")
    if request.method not in ("GET", "HEAD") and not secrets.compare_digest(
        request.headers.get("X-CSRF-Token", "").encode(), csrf(token).encode()
    ):
        raise HTTPException(403, "请求验证失败，请刷新后重试")
    if user["must_change"] and not allow_pending:
        raise HTTPException(403, "请先修改临时密码")
    if admin and not user["admin"]:
        raise HTTPException(403, "仅管理员可执行此操作")
    return user


async def lock_settings(db):
    # Serialize setup, privilege changes and the last recovery-account check.
    return await one(db, "SELECT * FROM settings WHERE id=1 FOR UPDATE")
