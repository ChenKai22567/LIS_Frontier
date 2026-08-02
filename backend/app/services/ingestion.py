from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.database import SessionLocal
from app.models import IngestionRun, Journal, Paper, PaperSource
from app.services.classifier import classify, load_profile
from app.services.normalization import build_search_text, paper_fingerprint, text_hash
from app.services.sources import CrossrefClient

logger = logging.getLogger(__name__)
LOCK_ID = 6242026
ABSTRACT_SOURCE_RANK = {"": 0, "semantic_scholar": 1, "openalex": 2, "crossref": 3}
METHOD_CACHE_FIELDS = (
    "method_tags",
    "method_tag_status",
    "method_tag_confidence",
    "method_tag_reasons",
    "method_tag_source",
    "method_tag_model",
    "method_tag_input_hash",
)


@contextmanager
def ingestion_lock(session: Session) -> Iterator[bool]:
    if session.bind and session.bind.dialect.name == "postgresql":
        acquired = bool(session.scalar(text("SELECT pg_try_advisory_lock(:lock_id)"), {"lock_id": LOCK_ID}))
        try:
            yield acquired
        finally:
            if acquired:
                session.execute(text("SELECT pg_advisory_unlock(:lock_id)"), {"lock_id": LOCK_ID})
    else:
        yield True


def _merge_paper(paper: Paper, record: dict, journal: Journal) -> bool:
    changed = False
    direct_fields = {
        "doi": record.get("doi"),
        "title": record["title"],
        "authors": record.get("authors", []),
        "journal_id": journal.id,
        "journal_name": record.get("journal_name") or journal.name,
        "publication_date": record.get("publication_date"),
        "year": record.get("year"),
        "paper_type": record.get("paper_type", "journal-article"),
        "canonical_url": record.get("canonical_url", ""),
        "pool": journal.pool,
        "tier": record.get("tier", "other"),
        "relevance_reasons": record.get("relevance_reasons", []),
        "primary_source": record.get("primary_source", "crossref"),
    }
    direct_fields.update({field: record[field] for field in METHOD_CACHE_FIELDS if field in record})
    for field in ("openalex_id", "semantic_scholar_id"):
        if record.get(field):
            direct_fields[field] = record[field]
    for field, value in direct_fields.items():
        if value is not None and getattr(paper, field) != value:
            setattr(paper, field, value)
            changed = True

    merged_keywords = list(dict.fromkeys([*(paper.keywords or []), *(record.get("keywords") or [])]))
    if (paper.keywords or []) != merged_keywords:
        paper.keywords = merged_keywords
        changed = True
    merged_sources = list(dict.fromkeys([*(paper.source_names or []), *(record.get("source_names") or [])]))
    if (paper.source_names or []) != merged_sources:
        paper.source_names = merged_sources
        changed = True
    incoming_citations = int(record.get("citation_count") or 0)
    if incoming_citations > (paper.citation_count or 0):
        paper.citation_count = incoming_citations
        changed = True
    incoming_source = record.get("abstract_source", "")
    if record.get("abstract") and ABSTRACT_SOURCE_RANK.get(incoming_source, 0) >= ABSTRACT_SOURCE_RANK.get(
        paper.abstract_source, 0
    ):
        if paper.abstract != record["abstract"] or paper.abstract_source != incoming_source:
            paper.abstract = record["abstract"]
            paper.abstract_source = incoming_source
            changed = True
    return changed


def _upsert_sources(session: Session, paper: Paper, record: dict) -> None:
    existing = {source.source: source for source in paper.source_records}
    for source_name, raw_data in record.get("raw_sources", {}).items():
        source = existing.get(source_name)
        if source is None:
            source = PaperSource(paper=paper, source=source_name)
            session.add(source)
        source.external_id = record.get("external_ids", {}).get(source_name, "")
        source.raw_data = raw_data
        source.fetched_at = datetime.now(UTC)


def _apply_method_tag_cache(session: Session, records: list[dict], settings: Settings) -> int:
    by_doi: dict[str, Paper] = {}
    by_fingerprint: dict[str, Paper] = {}
    for record in records:
        record["_fingerprint"] = paper_fingerprint(
            record["title"], record.get("year"), record.get("authors", [])
        )
        record["method_tag_input_hash"] = text_hash(
            "\n".join(
                [
                    record.get("title", ""),
                    record.get("abstract", ""),
                    "|".join(record.get("keywords", [])),
                ]
            )
        )

    for offset in range(0, len(records), 300):
        batch = records[offset : offset + 300]
        dois = [record["doi"] for record in batch if record.get("doi")]
        fingerprints = [record["_fingerprint"] for record in batch]
        papers = session.scalars(
            select(Paper).where(or_(Paper.doi.in_(dois), Paper.fingerprint.in_(fingerprints)))
        ).all()
        by_doi.update({paper.doi: paper for paper in papers if paper.doi})
        by_fingerprint.update({paper.fingerprint: paper for paper in papers})

    reused = 0
    for record in records:
        paper = by_doi.get(record.get("doi", "")) or by_fingerprint.get(record["_fingerprint"])
        if paper is None or paper.method_tag_input_hash != record["method_tag_input_hash"]:
            continue
        final_status = paper.method_tag_status in {"confirmed", "not-applicable"}
        model_matches = (
            paper.method_tag_source == "candidate-rules"
            or paper.method_tag_model == settings.deepseek_model
        )
        if not final_status or not model_matches:
            continue
        for field in METHOD_CACHE_FIELDS:
            record[field] = getattr(paper, field)
        record["method_tag_cached"] = True
        reused += 1
    return reused


def _index_existing_papers(session: Session, records: list[dict]) -> tuple[dict[str, Paper], dict[str, Paper]]:
    by_doi: dict[str, Paper] = {}
    by_fingerprint: dict[str, Paper] = {}
    for offset in range(0, len(records), 300):
        batch = records[offset : offset + 300]
        dois = [record["doi"] for record in batch if record.get("doi")]
        fingerprints = [record["_fingerprint"] for record in batch]
        papers = session.scalars(
            select(Paper).where(or_(Paper.doi.in_(dois), Paper.fingerprint.in_(fingerprints)))
        ).all()
        by_doi.update({paper.doi: paper for paper in papers if paper.doi})
        by_fingerprint.update({paper.fingerprint: paper for paper in papers})
    return by_doi, by_fingerprint


def requeue_incomplete_recent_papers(session: Session, as_of: date, lookback_days: int) -> int:
    """Requeue recent completed papers whose retriable enrichment is incomplete.

    Abstract discovery applies to every tier. Translation applies only to the
    core/proxy/eco tiers that the translation service intentionally supports.
    Pending and processing rows are already in the queue and are not counted
    again.
    """
    cutoff = as_of - timedelta(days=lookback_days)
    missing_abstract = func.length(func.trim(func.coalesce(Paper.abstract, ""))) == 0
    missing_title_translation = func.length(func.trim(func.coalesce(Paper.title_zh, ""))) == 0
    has_abstract = func.length(func.trim(func.coalesce(Paper.abstract, ""))) > 0
    missing_abstract_translation = func.length(func.trim(func.coalesce(Paper.abstract_zh, ""))) == 0
    incomplete_translation = and_(
        Paper.tier.in_(["core", "proxy", "eco"]),
        or_(
            missing_title_translation,
            and_(has_abstract, missing_abstract_translation),
        ),
    )
    papers = session.scalars(
        select(Paper).where(
            Paper.enrichment_status == "complete",
            Paper.publication_date >= cutoff,
            Paper.publication_date <= as_of,
            or_(missing_abstract, incomplete_translation),
        )
    ).all()
    for paper in papers:
        paper.enrichment_status = "pending"
        paper.enriched_at = None
    return len(papers)


def run_ingestion(from_date: date, to_date: date, settings: Settings | None = None) -> str:
    settings = settings or get_settings()
    today = date.today()
    if from_date > to_date:
        raise ValueError("from_date must not be after to_date")
    if to_date > today:
        raise ValueError("to_date must not be in the future")

    with SessionLocal() as session, ingestion_lock(session) as acquired:
        if not acquired:
            raise RuntimeError("Another ingestion run is already active")
        journals = session.scalars(select(Journal).where(Journal.active.is_(True)).order_by(Journal.id)).all()
        run = IngestionRun(from_date=from_date, to_date=to_date, journals_total=len(journals))
        session.add(run)
        session.commit()
        run_id = run.id

        crossref = CrossrefClient(settings)
        profile = load_profile(settings.profile_path)
        records: list[tuple[Journal, dict]] = []
        errors: list[dict] = []
        try:
            for journal in journals:
                try:
                    fetched = crossref.fetch_journal(
                        {"journal": journal.name, "issn": journal.issn, "pool": journal.pool},
                        from_date,
                        to_date,
                    )
                    records.extend((journal, record) for record in fetched)
                    run.journals_succeeded += 1
                    logger.info(
                        "Crossref journal fetch completed journal=%s issn=%s records=%s",
                        journal.name,
                        journal.issn,
                        len(fetched),
                    )
                except Exception as exc:
                    logger.error("Crossref journal fetch failed issn=%s error=%s", journal.issn, type(exc).__name__)
                    errors.append({"journal": journal.name, "issn": journal.issn, "error": type(exc).__name__})
                    run.journals_failed += 1
                session.commit()

            payloads = [record for _, record in records]
            for record in payloads:
                record["_fingerprint"] = paper_fingerprint(
                    record["title"], record.get("year"), record.get("authors", [])
                )
            by_doi, by_fingerprint = _index_existing_papers(session, payloads)
            run.fetched = len(records)
            run.rate_limited = crossref.metrics.rate_limited
            run.truncated = crossref.metrics.truncated

            for index, (journal, record) in enumerate(records, start=1):
                result = classify(record["title"], record.get("abstract", ""), journal.pool, profile)
                record["tier"] = result.tier
                record["relevance_reasons"] = result.reasons
                fingerprint = record["_fingerprint"]
                paper = by_doi.get(record.get("doi", "")) or by_fingerprint.get(fingerprint)
                created = paper is None
                if created:
                    paper = Paper(
                        fingerprint=fingerprint,
                        title=record["title"],
                        journal_name=record.get("journal_name") or journal.name,
                    )
                    session.add(paper)
                changed = _merge_paper(paper, record, journal)
                _upsert_sources(session, paper, record)
                paper.search_text = build_search_text(
                    paper.title,
                    paper.title_zh or "",
                    paper.abstract or "",
                    paper.abstract_zh or "",
                    paper.authors or [],
                    paper.journal_name,
                    [*(paper.keywords or []), *(paper.method_tags or [])],
                    paper.relevance_reasons or [],
                )
                if created:
                    run.inserted += 1
                    by_fingerprint[fingerprint] = paper
                    if record.get("doi"):
                        by_doi[record["doi"]] = paper
                elif changed:
                    run.updated += 1
                else:
                    run.duplicates += 1
                if created or changed:
                    paper.enrichment_status = "pending"
                    paper.enriched_at = None
                if index % 500 == 0:
                    session.commit()
                    logger.info("Crossref baseline committed records=%s/%s", index, len(records))

            run.requeued_for_enrichment = requeue_incomplete_recent_papers(
                session,
                to_date,
                settings.enrichment_requeue_days,
            )
            logger.info(
                "Recent incomplete enrichment requeued records=%s lookback_days=%s",
                run.requeued_for_enrichment,
                settings.enrichment_requeue_days,
            )

            run.errors = errors
            run.status = "partial" if errors else "success"
            if run.journals_succeeded == 0 and run.journals_total:
                run.status = "failed"
            run.finished_at = datetime.now(UTC)
            session.commit()
            return run_id
        except Exception:
            session.rollback()
            failed_run = session.get(IngestionRun, run_id)
            if failed_run:
                failed_run.status = "failed"
                failed_run.finished_at = datetime.now(UTC)
                failed_run.errors = [*errors, {"error": "UnrecoverableIngestionError"}]
                session.commit()
            raise
        finally:
            crossref.close()
