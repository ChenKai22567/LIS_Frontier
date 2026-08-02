from __future__ import annotations

from app import worker


def test_sleep_for_waits_in_bounded_chunks(monkeypatch) -> None:
    waits: list[float] = []
    monkeypatch.setattr(worker.time, "sleep", waits.append)

    worker.sleep_for(125, chunk_seconds=60)

    assert waits == [60, 60, 5]
