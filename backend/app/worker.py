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


def scheduled_window(days: int) -> tuple[date, date]:
    end = date.today()
    return end - timedelta(days=days), end


def seconds_until_run(timezone_name: str, hour: int = 6, minute: int = 30) -> float:
    timezone = ZoneInfo(timezone_name)
    now = datetime.now(timezone)
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return (target - now).total_seconds()


def sleep_for(seconds: float, chunk_seconds: float = 60) -> None:
    remaining = max(seconds, 0)
    while remaining > 0:
        interval = min(remaining, chunk_seconds)
        time.sleep(interval)
        remaining -= interval


def database_has_papers() -> bool:
    with SessionLocal() as session:
        return bool(session.scalar(select(func.count()).select_from(Paper)))


def main() -> None:
    parser = argparse.ArgumentParser(description="Run LIS Frontier ingestion")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--backfill", action="store_true")
    parser.add_argument("--from-date", type=date.fromisoformat)
    parser.add_argument("--to-date", type=date.fromisoformat)
    args = parser.parse_args()
    settings = get_settings()
    configure_logging(settings)

    if args.from_date or args.to_date:
        end = args.to_date or date.today()
        start = args.from_date or end - timedelta(days=settings.ingestion_overlap_days)
        print(run_ingestion(start, end, settings))
        return
    if args.backfill:
        start, end = scheduled_window(settings.initial_backfill_days)
        print(run_ingestion(start, end, settings))
        return
    if args.once:
        start, end = scheduled_window(settings.ingestion_overlap_days)
        print(run_ingestion(start, end, settings))
        return

    if settings.auto_backfill_on_empty and not database_has_papers():
        start, end = scheduled_window(settings.initial_backfill_days)
        logger.info("Empty database detected; starting initial backfill from=%s to=%s", start, end)
        try:
            run_id = run_ingestion(start, end, settings)
            logger.info("Initial backfill completed run_id=%s", run_id)
        except Exception as exc:
            logger.error("Initial backfill failed error=%s", type(exc).__name__)

    logger.info("Worker scheduled daily at 06:30 timezone=%s", settings.app_timezone)
    while settings.run_scheduled_ingestion:
        remaining = seconds_until_run(settings.app_timezone)
        logger.info("Next scheduled ingestion in %.0f seconds", remaining)
        sleep_for(remaining)
        start, end = scheduled_window(settings.ingestion_overlap_days)
        try:
            run_id = run_ingestion(start, end, settings)
            logger.info("Scheduled ingestion completed run_id=%s", run_id)
        except Exception as exc:
            logger.error("Scheduled ingestion failed error=%s", type(exc).__name__)


if __name__ == "__main__":
    main()
