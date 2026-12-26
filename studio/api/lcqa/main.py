import asyncio
import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from cryptography.fernet import InvalidToken
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from . import db
from .api import router
from .config import Delay, Pause

PASSWORD = os.environ.get("AUTH_PASSWORD", "")
LOCAL = ("localhost", "127.0.0.1", "::1", "testserver")


@asynccontextmanager
async def lifespan(app):
    if not PASSWORD and os.getenv("BIND_IP", "127.0.0.1") not in LOCAL:
        raise RuntimeError("远程部署必须配置 LCQA_PASSWORD")
    db.migrate()
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


def valid(req):
    if not PASSWORD:
        return req.url.hostname in LOCAL
    try:
        return secrets.compare_digest(
            db.cipher().decrypt(req.cookies.get("lcqa", "").encode(), ttl=7 * 86400),
            db.digest(PASSWORD).encode(),
        )
    except InvalidToken:
        return False


@app.middleware("http")
async def secure(req: Request, call_next):
    if req.method != "GET" and req.headers.get("x-lcqa") != "web":
        return JSONResponse({"detail": "需要同源请求"}, 403)
    if (
        req.url.path.startswith("/api/")
        and req.url.path not in ("/api/health", "/api/login", "/api/auth")
        and not valid(req)
    ):
        return JSONResponse({"detail": "请登录"}, 401)
    response = await call_next(req)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; base-uri 'none'"
    )
    return response


@app.get("/api/health")
def health():
    db.one("SELECT 1")
    return {"ok": True}


@app.get("/api/auth")
def auth(request: Request):
    return {"authenticated": valid(request), "password": bool(PASSWORD)}


@app.post("/api/login")
async def login(data: dict, response: Response, request: Request):
    if not PASSWORD or not secrets.compare_digest(
        str(data.get("password", "")).encode(), PASSWORD.encode()
    ):
        await asyncio.sleep(1)
        raise HTTPException(401, "访问密码错误")
    response.set_cookie(
        "lcqa",
        db.cipher().encrypt(db.digest(PASSWORD).encode()).decode(),
        max_age=604800,
        httponly=True,
        samesite="strict",
        secure=request.headers.get("x-forwarded-proto") == "https"
        or request.url.scheme == "https",
    )
    return {"ok": True}


@app.post("/api/logout")
def logout(response: Response):
    response.delete_cookie("lcqa")
    return {"ok": True}


@app.exception_handler(Pause)
@app.exception_handler(Delay)
@app.exception_handler(ValueError)
@app.exception_handler(httpx.HTTPError)
@app.exception_handler(RuntimeError)
@app.exception_handler(RequestValidationError)
async def error(request: Request, exc: Exception):
    if isinstance(exc, (ValidationError, RequestValidationError)):
        x = exc.errors()[0]
        msg = ".".join(map(str, x["loc"])) + " · " + x["msg"]
    elif isinstance(exc, httpx.HTTPError):
        msg = "服务商请求失败，请核对接口与凭据"
    else:
        msg = str(exc)[:180] or "服务正在冷却，请稍后再试"
    return JSONResponse({"detail": msg}, 422)


app.include_router(router)
if Path("static").is_dir():
    app.mount("/", StaticFiles(directory="static", html=True))
