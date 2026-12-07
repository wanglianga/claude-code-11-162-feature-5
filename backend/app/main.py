"""FastAPI 入口：路由注册、统一错误、启动建库种子、生产模式托管前端构建产物。"""
from __future__ import annotations

import os
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles

from .db import BASE_DIR, connect, init_db
from .errors import ApiError
from .seed import seed_if_empty
from .routers import auth, meta, trips, receipts, reports, loans, finance, cashier, admin, ledger, delegation_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    conn = connect()
    try:
        init_db(conn)
        seeded = seed_if_empty(conn)
        conn.commit()
        app.state.seeded = seeded
    finally:
        conn.close()
    yield


app = FastAPI(
    title="宏基建设 · 差旅借款与报销系统（虚构演示）",
    description="React+TS 前端 + FastAPI 后端；SQLite 整数分记账；净额结清协议；本地收付款模拟。",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(ApiError)
async def api_error_handler(request: Request, exc: ApiError):
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": {"code": exc.code, "message": exc.message, "details": exc.details}},
    )


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content={"error": {"code": "validation_error", "message": "请求参数校验失败",
                           "details": {"errors": exc.errors()}}},
    )


@app.exception_handler(sqlite3.IntegrityError)
async def integrity_handler(request: Request, exc: sqlite3.IntegrityError):
    return JSONResponse(
        status_code=409,
        content={"error": {"code": "integrity_conflict",
                           "message": f"数据约束冲突：{exc}", "details": {}}},
    )


@app.get("/api/health", tags=["meta"])
def health():
    return {"ok": True, "service": "hj-travel-expense", "version": app.version}


# ---- API 路由 ----
app.include_router(auth.router)
app.include_router(meta.router)
app.include_router(trips.router)
app.include_router(receipts.router)
app.include_router(reports.router)
app.include_router(loans.router)
app.include_router(finance.router)
app.include_router(cashier.router)
app.include_router(admin.router)
app.include_router(ledger.router)
app.include_router(delegation_router.router)


# ---- 前端静态产物（Docker/单进程模式；本地开发用 Vite 代理）----
STATIC_DIR = Path(os.environ.get("FRONTEND_DIST", str(BASE_DIR / "static")))
if STATIC_DIR.exists() and (STATIC_DIR / "index.html").exists():
    assets_dir = STATIC_DIR / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa_fallback(full_path: str):
        if full_path.startswith("api/"):
            return JSONResponse(status_code=404,
                                content={"error": {"code": "not_found", "message": "API 路径不存在"}})
        candidate = STATIC_DIR / full_path
        if full_path and candidate.is_file():
            return FileResponse(str(candidate))
        return FileResponse(str(STATIC_DIR / "index.html"))
