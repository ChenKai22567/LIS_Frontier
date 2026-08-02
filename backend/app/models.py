from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


def uuid_string() -> str:
    return str(uuid.uuid4())


class Journal(Base):
    __tablename__ = "journals"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    issn: Mapped[str] = mapped_column(String(16), unique=True, index=True)
    family: Mapped[str] = mapped_column(String(120), default="")
    pool: Mapped[str] = mapped_column(String(80), index=True)
    scope_note: Mapped[str] = mapped_column(Text, default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    papers: Mapped[list[Paper]] = relationship(back_populates="journal")


class Paper(Base):
    __tablename__ = "papers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    doi: Mapped[str | None] = mapped_column(String(512), unique=True, nullable=True, index=True)
    fingerprint: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    title: Mapped[str] = mapped_column(Text)
    title_zh: Mapped[str] = mapped_column(Text, default="")
    abstract: Mapped[str] = mapped_column(Text, default="")
    abstract_zh: Mapped[str] = mapped_column(Text, default="")
    authors: Mapped[list[str]] = mapped_column(JSON, default=list)
    journal_id: Mapped[int | None] = mapped_column(ForeignKey("journals.id"), nullable=True)
    journal_name: Mapped[str] = mapped_column(String(255), index=True)
    publication_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    year: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    paper_type: Mapped[str] = mapped_column(String(80), default="journal-article", index=True)
    canonical_url: Mapped[str] = mapped_column(Text, default="")
    pool: Mapped[str] = mapped_column(String(80), default="", index=True)
    tier: Mapped[str] = mapped_column(String(16), default="other", index=True)
    relevance_reasons: Mapped[list[str]] = mapped_column(JSON, default=list)
    method_tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    method_tag_status: Mapped[str] = mapped_column(String(24), default="not-applicable", index=True)
    method_tag_confidence: Mapped[float] = mapped_column(default=0.0)
    method_tag_reasons: Mapped[list[str]] = mapped_column(JSON, default=list)
    method_tag_source: Mapped[str] = mapped_column(String(32), default="")
    method_tag_model: Mapped[str] = mapped_column(String(80), default="")
    method_tag_input_hash: Mapped[str] = mapped_column(String(64), default="", index=True)
    keywords: Mapped[list[str]] = mapped_column(JSON, default=list)
    citation_count: Mapped[int] = mapped_column(Integer, default=0)
    primary_source: Mapped[str] = mapped_column(String(32), default="crossref", index=True)
    abstract_source: Mapped[str] = mapped_column(String(32), default="")
    source_names: Mapped[list[str]] = mapped_column(JSON, default=list)
    openalex_id: Mapped[str] = mapped_column(String(64), default="")
    semantic_scholar_id: Mapped[str] = mapped_column(String(64), default="")
    enrichment_status: Mapped[str] = mapped_column(String(24), default="pending", index=True)
    enriched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    search_text: Mapped[str] = mapped_column(Text, default="")
    discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    journal: Mapped[Journal | None] = relationship(back_populates="papers")
    source_records: Mapped[list[PaperSource]] = relationship(
        back_populates="paper", cascade="all, delete-orphan"
    )
    translations: Mapped[list[Translation]] = relationship(
        back_populates="paper", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_papers_date_tier", "publication_date", "tier"),
        Index("ix_papers_pool_date", "pool", "publication_date"),
    )


class PaperSource(Base):
    __tablename__ = "paper_sources"

    id: Mapped[int] = mapped_column(primary_key=True)
    paper_id: Mapped[str] = mapped_column(ForeignKey("papers.id", ondelete="CASCADE"), index=True)
    source: Mapped[str] = mapped_column(String(32))
    external_id: Mapped[str] = mapped_column(String(512), default="")
    raw_data: Mapped[dict] = mapped_column(JSON, default=dict)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    paper: Mapped[Paper] = relationship(back_populates="source_records")

    __table_args__ = (UniqueConstraint("paper_id", "source", name="uq_paper_source"),)


class Translation(Base):
    __tablename__ = "translations"

    id: Mapped[int] = mapped_column(primary_key=True)
    paper_id: Mapped[str] = mapped_column(ForeignKey("papers.id", ondelete="CASCADE"), index=True)
    field: Mapped[str] = mapped_column(String(32))
    source_hash: Mapped[str] = mapped_column(String(64), index=True)
    provider: Mapped[str] = mapped_column(String(32), default="")
    model: Mapped[str] = mapped_column(String(80), default="")
    content: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(24), default="success")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    paper: Mapped[Paper] = relationship(back_populates="translations")

    __table_args__ = (
        UniqueConstraint("paper_id", "field", "source_hash", "model", name="uq_translation_cache"),
    )


class IngestionRun(Base):
    __tablename__ = "ingestion_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="running", index=True)
    from_date: Mapped[date] = mapped_column(Date)
    to_date: Mapped[date] = mapped_column(Date)
    journals_total: Mapped[int] = mapped_column(Integer, default=0)
    journals_succeeded: Mapped[int] = mapped_column(Integer, default=0)
    journals_failed: Mapped[int] = mapped_column(Integer, default=0)
    fetched: Mapped[int] = mapped_column(Integer, default=0)
    inserted: Mapped[int] = mapped_column(Integer, default=0)
    updated: Mapped[int] = mapped_column(Integer, default=0)
    duplicates: Mapped[int] = mapped_column(Integer, default=0)
    requeued_for_enrichment: Mapped[int] = mapped_column(Integer, default=0)
    rate_limited: Mapped[int] = mapped_column(Integer, default=0)
    truncated: Mapped[bool] = mapped_column(Boolean, default=False)
    errors: Mapped[list[dict]] = mapped_column(JSON, default=list)
