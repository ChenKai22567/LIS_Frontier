"""采集任务命令行入口与每日 06:30 调度循环。

Worker 不承担补全工作，只负责 Crossref 基线与近期缺失记录重新入队；独立 Enricher
因此可以在采集完成后继续运行，而不会延长或阻塞下一次调度。
"""

from __future__ import annotations

import argparse
import logging
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from app.config import get_settings
from app.database import SessionLocal
from app.logging_config import configure_logging
from app.models import Paper
from app.services.ingestion import run_ingestion

logger = logging.getLogger(__name__)


def scheduled_window(days: int, timezone_name: str) -> tuple[date, date]:
    """按业务时区生成含首尾日期的滚动窗口，避免依赖宿主机时区。"""
    end = datetime.now(ZoneInfo(timezone_name)).date()
    return end - timedelta(days=days), end


def seconds_until_run(timezone_name: str, hour: int = 6, minute: int = 30) -> float:
    """计算到业务时区下一次调度点的秒数。"""
    timezone = ZoneInfo(timezone_name)
    now = datetime.now(timezone)
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return (target - now).total_seconds()


def sleep_for(seconds: float, chunk_seconds: float = 60) -> None:
    """分段休眠，使进程能在 systemd 停止请求后较快退出。"""
    remaining = max(seconds, 0)
    while remaining > 0:
        interval = min(remaining, chunk_seconds)
        time.sleep(interval)
        remaining -= interval


def database_has_papers() -> bool:
    """只判断是否需要首次回填，不把总数加载到 Python。"""
    with SessionLocal() as session:
        return bool(session.scalar(select(func.count()).select_from(Paper)))


def main() -> None:
    """解析一次性/回溯命令，或进入持久的每日调度循环。"""
    parser = argparse.ArgumentParser(description="Run LIS Frontier ingestion")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--backfill", action="store_true")
    parser.add_argument("--from-date", type=date.fromisoformat)
    parser.add_argument("--to-date", type=date.fromisoformat)
    args = parser.parse_args()
    settings = get_settings()
    configure_logging(settings)

    if args.from_date or args.to_date:
        end = args.to_date or datetime.now(ZoneInfo(settings.app_timezone)).date()
        start = args.from_date or end - timedelta(days=settings.ingestion_overlap_days)
        print(run_ingestion(start, end, settings, run_kind="manual"))
        return
    if args.backfill:
        start, end = scheduled_window(settings.initial_backfill_days, settings.app_timezone)
        print(run_ingestion(start, end, settings, run_kind="backfill"))
        return
    if args.once:
        start, end = scheduled_window(settings.ingestion_overlap_days, settings.app_timezone)
        print(run_ingestion(start, end, settings, run_kind="manual"))
        return

    if settings.auto_backfill_on_empty and not database_has_papers():
        start, end = scheduled_window(settings.initial_backfill_days, settings.app_timezone)
        logger.info("Empty database detected; starting initial backfill from=%s to=%s", start, end)
        try:
            run_id = run_ingestion(start, end, settings, run_kind="bootstrap")
            logger.info("Initial backfill completed run_id=%s", run_id)
        except Exception as exc:
            logger.error("Initial backfill failed error=%s", type(exc).__name__)

    logger.info("Worker scheduled daily at 06:30 timezone=%s", settings.app_timezone)
    while settings.run_scheduled_ingestion:
        remaining = seconds_until_run(settings.app_timezone)
        logger.info("Next scheduled ingestion in %.0f seconds", remaining)
        sleep_for(remaining)
        start, end = scheduled_window(settings.ingestion_overlap_days, settings.app_timezone)
        try:
            # 只有这一分支标为 scheduled，人工 --once 不会污染首页“最近更新”。
            run_id = run_ingestion(start, end, settings, run_kind="scheduled")
            logger.info("Scheduled ingestion completed run_id=%s", run_id)
        except Exception as exc:
            logger.error("Scheduled ingestion failed error=%s", type(exc).__name__)


if __name__ == "__main__":
    main()
