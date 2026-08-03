"""创建 SQLAlchemy 基础设施，并提供请求级/任务级数据库会话。"""

from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    """所有 ORM 模型共享的声明式基类。"""

    pass


# 引擎在每个进程中只创建一次，连接池因此可被 API 请求和 Worker 批次复用。
settings = get_settings()
# SQLite 驱动默认限制连接只能在创建线程使用；FastAPI 会把同步依赖放入线程池，因此需要
# 关闭该检查。30 秒连接超时与下方 busy_timeout 一起缓冲短暂的写锁竞争。
connect_args = {"check_same_thread": False, "timeout": 30} if settings.database_url.startswith("sqlite") else {}
# pool_pre_ping 在复用连接前验证其可用性，避免数据库重启后的陈旧连接直接污染请求。
engine = create_engine(settings.database_url, pool_pre_ping=True, connect_args=connect_args)


if settings.database_url.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _configure_sqlite(dbapi_connection, _connection_record) -> None:
        """为每条 SQLite 连接设置并发安全与一致性相关的 PRAGMA。"""

        cursor = dbapi_connection.cursor()
        # WAL 允许读请求与 Worker 写入并行；NORMAL 在保留断电恢复能力的同时减少每次提交
        # 的同步开销，适合可从上游重新采集的元数据工作负载。
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        # SQLite 默认不执行外键约束，必须逐连接启用，才能与 PostgreSQL 行为保持一致。
        cursor.execute("PRAGMA foreign_keys=ON")
        # 遇到短时写锁先等待而非立即报错，降低 API、采集和补全进程同时访问时的失败率。
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.close()


# 禁止隐式 autoflush 让批处理明确控制写入时机；提交后不失效对象，便于随后构建日志和
# 搜索字段时读取刚写入的值，而不触发额外查询。
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    """向 FastAPI 依赖注入一个必定关闭的数据库会话。"""

    session = SessionLocal()
    try:
        yield session
    finally:
        # 无论路由成功还是抛出异常都归还连接，防止长时间运行后耗尽连接池。
        session.close()
