from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class PaperSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    doi: str | None = None
    title: str
    title_zh: str = ""
    abstract: str = ""
    abstract_zh: str = ""
    authors: list[str] = Field(default_factory=list)
    journal_name: str
    publication_date: date | None = None
    year: int | None = None
    paper_type: str
    canonical_url: str = ""
    pool: str = ""
    tier: str = "other"
    relevance_reasons: list[str] = Field(default_factory=list)
    method_tags: list[str] = Field(default_factory=list)
    method_tag_status: str = "not-applicable"
    method_tag_confidence: float = 0.0
    method_tag_reasons: list[str] = Field(default_factory=list)
    method_tag_source: str = ""
    method_tag_model: str = ""
    keywords: list[str] = Field(default_factory=list)
    citation_count: int = 0
    primary_source: str = "crossref"
    abstract_source: str = ""
    source_names: list[str] = Field(default_factory=list)
    discovered_at: datetime
    updated_at: datetime
    bibtex: str = ""


class SourceDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    source: str
    external_id: str
    fetched_at: datetime


class PaperDetail(PaperSummary):
    openalex_id: str = ""
    semantic_scholar_id: str = ""
    source_records: list[SourceDetail] = Field(default_factory=list)


class FacetOption(BaseModel):
    value: str
    count: int
    group: str = ""


class PaperFacets(BaseModel):
    journals: list[FacetOption] = Field(default_factory=list)
    pools: list[FacetOption] = Field(default_factory=list)
    years: list[FacetOption] = Field(default_factory=list)
    tiers: list[FacetOption] = Field(default_factory=list)
    types: list[FacetOption] = Field(default_factory=list)
    sources: list[FacetOption] = Field(default_factory=list)
    network_methods: list[FacetOption] = Field(default_factory=list)


class PaperList(BaseModel):
    items: list[PaperSummary]
    total: int
    page: int
    page_size: int
    facets: PaperFacets
    last_updated_at: datetime | None = None


class StatsResponse(BaseModel):
    papers: int
    journals: int
    core: int
    proxy: int
    eco: int
    other: int
    last_updated_at: datetime | None = None


class RunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    started_at: datetime
    finished_at: datetime | None = None
    status: str
    from_date: date
    to_date: date
    journals_total: int
    journals_succeeded: int
    journals_failed: int
    fetched: int
    inserted: int
    updated: int
    duplicates: int
    requeued_for_enrichment: int
    rate_limited: int
    truncated: bool
    errors: list[dict] = Field(default_factory=list)


class HealthResponse(BaseModel):
    status: str
    database: str
