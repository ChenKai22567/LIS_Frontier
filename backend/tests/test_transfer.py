from datetime import UTC, date, datetime

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models import IngestionRun, Journal, Paper, PaperSource, Translation
from app.transfer import export_archive, import_archive, snapshot_sqlite


def test_transfer_archive_round_trip(tmp_path) -> None:
    source_engine = create_engine(f"sqlite:///{tmp_path / 'source.db'}")
    target_engine = create_engine(f"sqlite:///{tmp_path / 'target.db'}")
    Base.metadata.create_all(source_engine)
    Base.metadata.create_all(target_engine)
    source_factory = sessionmaker(bind=source_engine, expire_on_commit=False)

    with source_factory() as session:
        journal = Journal(
            name="Scientometrics",
            issn="0138-9130",
            family="LIS",
            pool="bibliometrics-evaluation",
        )
        paper = Paper(
            id="00000000-0000-0000-0000-000000000001",
            doi="10.1000/transfer",
            fingerprint="transfer-fingerprint",
            title="Transfer test",
            title_zh="迁移测试",
            abstract="An abstract",
            abstract_zh="摘要",
            authors=["Kaiyi Chen"],
            journal=journal,
            journal_name="Scientometrics",
            publication_date=date(2026, 8, 2),
            year=2026,
            pool="bibliometrics-evaluation",
            tier="core",
            enrichment_status="complete",
        )
        session.add_all(
            [
                paper,
                PaperSource(paper=paper, source="crossref", external_id="10.1000/transfer", raw_data={"ok": True}),
                Translation(
                    paper=paper,
                    field="title",
                    source_hash="hash",
                    provider="deepseek",
                    model="test-model",
                    content="迁移测试",
                ),
                IngestionRun(
                    id="00000000-0000-0000-0000-000000000002",
                    started_at=datetime(2026, 8, 2, tzinfo=UTC),
                    finished_at=datetime(2026, 8, 2, 0, 1, tzinfo=UTC),
                    status="success",
                    from_date=date(2026, 7, 19),
                    to_date=date(2026, 8, 2),
                    journals_total=1,
                    journals_succeeded=1,
                ),
            ]
        )
        session.commit()

    archive = tmp_path / "lis-frontier.jsonl.gz"
    exported = export_archive(archive, source_engine)
    imported = import_archive(archive, target_engine=target_engine)

    assert imported == exported
    with target_engine.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(Paper)) == 1
        transferred = connection.execute(select(Paper.__table__)).mappings().one()
        assert transferred["authors"] == ["Kaiyi Chen"]
        assert transferred["publication_date"] == date(2026, 8, 2)

    with pytest.raises(RuntimeError, match="already contains literature data"):
        import_archive(archive, target_engine=target_engine)
    assert import_archive(archive, replace=True, target_engine=target_engine) == exported

    snapshot = tmp_path / "snapshot.db.gz"
    snapshot_counts = snapshot_sqlite(snapshot, source_engine)
    assert snapshot_counts == exported
    assert snapshot.stat().st_size > 0
