from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

from sqlalchemy import select, text
from sqlalchemy.orm import selectinload

from app.config import Settings, get_settings
from app.database import SessionLocal
from app.models import Paper
from app.services.classifier import classify, load_profile
from app.services.ingestion import _apply_method_tag_cache, _merge_paper, _upsert_sources
from app.services.method_tagging import NetworkMethodTagger
from app.services.normalization import build_search_text
from app.services.sources import OpenAlexClient, SemanticScholarClient
from app.services.translation import TranslationService

logger = logging.getLogger(__name__)
ENRICHMENT_LOCK_ID = 6242027


@contextmanager
def enrichment_lock(session) -> Iterator[bool]:
    if session.bind and session.bind.dialect.name == "postgresql":
        acquired = bool(
            session.scalar(
                text("SELECT pg_try_advisory_lock(:lock_id)"),
                {"lock_id": ENRICHMENT_LOCK_ID},
            )
        )
        try:
            yield acquired
        finally:
            if acquired:
                session.execute(
                    text("SELECT pg_advisory_unlock(:lock_id)"),
                    {"lock_id": ENRICHMENT_LOCK_ID},
                )
    else:
        yield True


def _record_from_paper(paper: Paper) -> dict:
    return {
        "doi": paper.doi,
        "title": paper.title,
        "abstract": paper.abstract,
        "authors": paper.authors,
        "journal_name": paper.journal_name,
        "publication_date": paper.publication_date,
        "year": paper.year,
        "paper_type": paper.paper_type,
        "canonical_url": paper.canonical_url,
        "pool": paper.pool,
        "keywords": paper.keywords,
        "citation_count": paper.citation_count,
        "primary_source": paper.primary_source,
        "abstract_source": paper.abstract_source,
        "source_names": paper.source_names,
        "external_ids": {},
        "raw_sources": {},
    }


def run_enrichment_batch(settings: Settings | None = None) -> int:
    settings = settings or get_settings()
    openalex = OpenAlexClient(settings)
    semantic = SemanticScholarClient(settings)
    translator = TranslationService(settings)
    method_tagger = NetworkMethodTagger(settings)
    profile = load_profile(settings.profile_path)
    try:
        with SessionLocal() as session, enrichment_lock(session) as acquired:
            if not acquired:
                logger.info("Another enrichment batch is active")
                return 0
            papers = session.scalars(
                select(Paper)
                .options(selectinload(Paper.journal), selectinload(Paper.source_records))
                .where(Paper.enrichment_status.in_(["pending", "processing"]))
                .order_by(
                    Paper.publication_date.is_(None),
                    Paper.publication_date.desc(),
                    Paper.id,
                )
                .limit(settings.enrichment_batch_size)
            ).all()
            if not papers:
                return 0

            for paper in papers:
                paper.enrichment_status = "processing"
            session.commit()

            records = [_record_from_paper(paper) for paper in papers]
            openalex.enrich(records)
            semantic.enrich_missing(records)
            reused = _apply_method_tag_cache(session, records, settings)
            logger.info("Network method tag cache reused records=%s", reused)
            method_tagger.tag_records(records)

            for index, (paper, record) in enumerate(zip(papers, records, strict=True), start=1):
                journal = paper.journal
                if journal is None:
                    paper.enrichment_status = "complete"
                    paper.enriched_at = datetime.now(UTC)
                    continue
                result = classify(record["title"], record.get("abstract", ""), journal.pool, profile)
                record["tier"] = result.tier
                record["relevance_reasons"] = result.reasons
                _merge_paper(paper, record, journal)
                _upsert_sources(session, paper, record)
                translator.translate_paper(session, paper)
                paper.search_text = build_search_text(
                    paper.title,
                    paper.title_zh,
                    paper.abstract,
                    paper.abstract_zh,
                    paper.authors,
                    paper.journal_name,
                    [*paper.keywords, *paper.method_tags],
                    paper.relevance_reasons,
                )
                paper.enrichment_status = "complete"
                paper.enriched_at = datetime.now(UTC)
                if index % 10 == 0:
                    session.commit()
                    logger.info("Enrichment committed records=%s/%s", index, len(papers))
            session.commit()
            logger.info(
                "Enrichment batch completed records=%s openalex_requests=%s method_rate_limits=%s",
                len(papers),
                openalex.metrics.requests,
                openalex.metrics.rate_limited,
            )
            return len(papers)
    finally:
        openalex.close()
        semantic.close()
        translator.close()
        method_tagger.close()
