from datetime import date

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.config import Settings
from app.database import Base
from app.models import IngestionRun, Journal, Paper
from app.services import enrichment as enrichment_service
from app.services import ingestion
from app.services.sources import SourceMetrics


class FakeCrossref:
    def __init__(self, _settings) -> None:
        self.metrics = SourceMetrics()

    def fetch_journal(self, journal, _from_date, to_date):
        return [
            {
                "doi": "10.1000/idempotent",
                "title": "Bibliometric science of science",
                "abstract": "A citation network study.",
                "authors": ["Kaiyi Chen"],
                "journal_name": journal["journal"],
                "publication_date": to_date,
                "year": to_date.year,
                "paper_type": "journal-article",
                "canonical_url": "https://doi.org/10.1000/idempotent",
                "pool": journal["pool"],
                "keywords": ["Bibliometrics"],
                "citation_count": 2,
                "primary_source": "crossref",
                "abstract_source": "crossref",
                "source_names": ["crossref"],
                "external_ids": {"crossref": "10.1000/idempotent"},
                "raw_sources": {"crossref": {"DOI": "10.1000/idempotent"}},
            }
        ]

    def close(self):
        pass


class FakeEnricher:
    def __init__(self, _settings) -> None:
        self.metrics = SourceMetrics()

    def enrich(self, _records):
        pass

    def enrich_missing(self, _records):
        pass

    def close(self):
        pass


class FakeTranslator:
    def __init__(self, _settings) -> None:
        pass

    def translate_paper(self, _session, _paper):
        pass

    def close(self):
        pass


class FakeMethodTagger:
    def __init__(self, _settings) -> None:
        pass

    def tag_records(self, records):
        for record in records:
            record.update(
                method_tags=["social-network-analysis"],
                method_tag_status="confirmed",
                method_tag_confidence=0.99,
                method_tag_reasons=["Uses a citation network"],
                method_tag_source="test",
                method_tag_model="test-model",
            )

    def close(self):
        pass


def test_same_window_is_idempotent(tmp_path, monkeypatch) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'ingestion.db'}")
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    Base.metadata.create_all(engine)
    with factory() as session:
        session.add(Journal(name="Scientometrics", issn="0138-9130", family="LIS", pool="bibliometrics-evaluation"))
        session.commit()

    monkeypatch.setattr(ingestion, "SessionLocal", factory)
    monkeypatch.setattr(ingestion, "CrossrefClient", FakeCrossref)
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'ingestion.db'}")

    ingestion.run_ingestion(date(2026, 8, 1), date(2026, 8, 2), settings)
    ingestion.run_ingestion(date(2026, 8, 1), date(2026, 8, 2), settings)

    monkeypatch.setattr(enrichment_service, "SessionLocal", factory)
    monkeypatch.setattr(enrichment_service, "OpenAlexClient", FakeEnricher)
    monkeypatch.setattr(enrichment_service, "SemanticScholarClient", FakeEnricher)
    monkeypatch.setattr(enrichment_service, "TranslationService", FakeTranslator)
    monkeypatch.setattr(enrichment_service, "NetworkMethodTagger", FakeMethodTagger)
    enrichment_service.run_enrichment_batch(settings)

    with factory() as session:
        assert len(session.scalars(select(Paper)).all()) == 1
        runs = session.scalars(select(IngestionRun).order_by(IngestionRun.started_at)).all()
        assert runs[0].inserted == 1
        assert runs[1].inserted == 0
        assert runs[1].duplicates == 1
        paper = session.scalar(select(Paper))
        assert paper.method_tags == ["social-network-analysis"]
        assert paper.enrichment_status == "complete"
