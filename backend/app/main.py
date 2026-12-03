"""组装 FastAPI 应用，并管理数据库初始化等进程生命周期动作。"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.accounts import router as account_router
from app.api import router
from app.briefing_api import public_router as briefing_public_router
from app.briefing_api import router as briefing_router
from app.config import get_settings
from app.database import Base, SessionLocal, engine
from app.logging_config import configure_logging
from app.seed import seed_journals

settings = get_settings()
configure_logging(settings)


@asynccontextmanager
async def lifespan(_: FastAPI):
    """在允许自动建表的环境中初始化模式和期刊配置。"""

    # 生产 PostgreSQL 应由 Alembic 管理模式，避免应用启动时静默修改结构；SQLite 部署
    # 没有独立迁移服务，因此仍需自举建表。期刊种子是幂等更新，可安全随启动同步配置。
    if settings.app_env in {"development", "test"} or settings.database_url.startswith("sqlite"):
        Base.metadata.create_all(engine)
        with SessionLocal() as session:
            seed_journals(session)
    yield


# 生产环境关闭交互式文档。
app = FastAPI(
    title="LIS Frontier API",
    version="0.1.0",
    docs_url="/api/docs" if settings.app_env != "production" else None,
    redoc_url=None,
    lifespan=lifespan,
)
app.include_router(account_router)
app.include_router(router)
app.include_router(briefing_router)
app.include_router(briefing_public_router)

@app.middleware("http")
async def private_responses(request, call_next):
    response = await call_next(request)
    if request.url.path.startswith(("/api/v1/auth/", "/api/v1/me/", "/api/v1/papers")):
        response.headers["Cache-Control"] = "private, no-store"
        response.headers.add_vary_header("Cookie")
    return response


if settings.app_env != "production":
    # 静态前端在生产环境与 API 同源，不需要 CORS；仅开发环境允许两个常见本机地址，且
    # 写请求通过 Origin 与可撤销会话校验。
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3000", "http://127.0.0.1:3000", settings.public_site_url.rstrip("/")],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["*"],
    )
