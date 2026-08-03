"""Worker 的分段等待与业务时区窗口测试。"""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app import worker


def test_sleep_for_waits_in_bounded_chunks(monkeypatch) -> None:
    """125 秒应拆成 60+60+5，既不丢时间也不产生零长度休眠。"""
    waits: list[float] = []
    monkeypatch.setattr(worker.time, "sleep", waits.append)

    worker.sleep_for(125, chunk_seconds=60)

    assert waits == [60, 60, 5]


def test_scheduled_window_uses_business_timezone() -> None:
    """滚动窗口的截止日必须来自 APP_TIMEZONE，而不是宿主机本地日期。"""
    timezone_name = "Asia/Shanghai"
    start, end = worker.scheduled_window(14, timezone_name)

    assert end == datetime.now(ZoneInfo(timezone_name)).date()
    assert end - start == timedelta(days=14)
