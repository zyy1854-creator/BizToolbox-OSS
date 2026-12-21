import secrets
from contextlib import asynccontextmanager

from asyncpg import PostgresError
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException

from .core.database import engine, one
from .core.security import ORIGIN
from .modules import (
    accounts,
    catalog,
    enterprise,
    files,
    jobs,
    library,
    links,
    reports,
    settings,
)


@asynccontextmanager
async def lifespan(app):
    yield
    await engine.dispose()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(accounts.router)
app.include_router(settings.router)
app.include_router(enterprise.router)
app.include_router(catalog.router)
app.include_router(files.router)
app.include_router(jobs.router)
app.include_router(links.router)
app.include_router(library.router)
app.include_router(reports.router)


@app.middleware("http")
async def protect(request: Request, call_next):
    if request.method not in {"GET", "HEAD"} and (
        request.headers.get("origin") != ORIGIN
        or (
            not (
                request.method == "POST"
                and request.url.path
                in ("/api/files", "/api/software/uploads", "/api/sharing/uploads")
            )
            and request.headers.get("content-type", "").partition(";")[0]
            != "application/json"
        )
    ):
        response = JSONResponse(
            {"code": "invalid_request", "detail": "来源或请求格式不正确"},
            status_code=403,
        )
    else:
        response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Request-ID"] = secrets.token_hex(12)
    return response


@app.exception_handler(HTTPException)
async def request_error(request, exc):
    codes = {
        400: "bad_request",
        401: "unauthorized",
        403: "forbidden",
        404: "not_found",
        409: "conflict",
        410: "expired",
        411: "length_required",
        408: "interrupted",
        413: "too_large",
        415: "invalid_format",
        507: "storage_full",
        422: "invalid_input",
        429: "rate_limited",
    }
    return JSONResponse(
        {"code": codes.get(exc.status_code, "http_error"), "detail": exc.detail},
        status_code=exc.status_code,
        headers=exc.headers,
    )


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    # Never echo an invalid request body (including passwords).
    fields = {str(err["loc"][-1]) for err in exc.errors() if err["loc"]}
    detail = "请检查输入格式和取值范围"
    if "logo" in fields:
        detail = "请上传 512 像素以内、不超过 256 KB 的 PNG 或 JPEG"
    elif "username" in fields:
        detail = "登录名需为 3–40 位英文、数字、点、下划线或短横线"
    elif fields & {"password", "current"}:
        detail = "密码长度应为 10–128 位"
    return JSONResponse({"code": "invalid_input", "detail": detail}, status_code=422)


@app.exception_handler(SQLAlchemyError)
@app.exception_handler(PostgresError)
@app.exception_handler(OSError)
@app.exception_handler(TimeoutError)
async def unavailable(request, exc):
    return JSONResponse(
        {"code": "database_unavailable", "detail": "数据库暂不可用，请稍后重试"},
        status_code=503,
    )


@app.get("/api/health/live")
async def live():
    return {"api": "ok"}


@app.get("/api/health")
async def health():
    state = {
        "api": "ok",
        "database": "unavailable",
        "worker": "unknown",
        "maintenance": "unknown",
    }
    try:
        async with engine.begin() as db:
            await one(db, "SELECT initialized FROM settings WHERE id=1")
            state["database"] = "ok"
            for name in ("worker", "maintenance"):
                current = await one(
                    db,
                    """
                    SELECT service FROM heartbeats WHERE service=:service
                    AND seen_at>now()-interval '20 seconds'
                """,
                    service=name,
                )
                state[name] = "ok" if current else "offline"
    except (SQLAlchemyError, PostgresError, OSError, TimeoutError):
        return JSONResponse(state, status_code=503)
    return state
