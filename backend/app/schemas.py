"""只读 API 的响应契约。

SQLite 不会保留 ``DateTime(timezone=True)`` 的时区信息，而本项目写入的时间统一是 UTC。
这里在序列化边界补回 UTC，确保浏览器不会把裸时间误当作访问者本地时间。
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field


def _attach_utc(value: object) -> object:
    """为 SQLite 读出的无时区 datetime 恢复 UTC 语义。"""
    if isinstance(value, datetime) and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


# 复用同一 Annotated 类型，防止不同响应模型遗漏时区修复。
UtcDateTime = Annotated[datetime, BeforeValidator(_attach_utc)]


class PaperSummary(BaseModel):
    """列表卡片所需的规范化文献字段。"""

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
    discovered_at: UtcDateTime
    updated_at: UtcDateTime
    bibtex: str = ""


class SourceDetail(BaseModel):
    """详情页展示的来源追溯信息。"""

    model_config = ConfigDict(from_attributes=True)

    source: str
    external_id: str
    fetched_at: UtcDateTime


class PaperDetail(PaperSummary):
    """在列表字段上补充外部标识符与来源记录。"""

    openalex_id: str = ""
    semantic_scholar_id: str = ""
    source_records: list[SourceDetail] = Field(default_factory=list)


class FacetOption(BaseModel):
    """筛选项及其当前全库计数；group 用于期刊与期刊池联动。"""

    value: str
    count: int
    group: str = ""


class PaperFacets(BaseModel):
    """首页全部筛选维度的集合。"""

    journals: list[FacetOption] = Field(default_factory=list)
    pools: list[FacetOption] = Field(default_factory=list)
    years: list[FacetOption] = Field(default_factory=list)
    tiers: list[FacetOption] = Field(default_factory=list)
    types: list[FacetOption] = Field(default_factory=list)
    sources: list[FacetOption] = Field(default_factory=list)
    network_methods: list[FacetOption] = Field(default_factory=list)


class PaperList(BaseModel):
    """带分页信息、筛选面与自动更新时间的列表响应。"""

    items: list[PaperSummary]
    total: int
    page: int
    page_size: int
    facets: PaperFacets
    last_updated_at: UtcDateTime | None = None


class StatsResponse(BaseModel):
    """采集状态区使用的全库聚合统计。"""

    papers: int
    journals: int
    core: int
    proxy: int
    eco: int
    other: int
    last_updated_at: UtcDateTime | None = None


class RunResponse(BaseModel):
    """最近一次自动采集批次的执行报告。"""

    model_config = ConfigDict(from_attributes=True)

    id: str
    started_at: UtcDateTime
    finished_at: UtcDateTime | None = None
    status: str
    run_kind: str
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
    """供反向代理和监控使用的轻量健康检查。"""

    status: str
    database: str
