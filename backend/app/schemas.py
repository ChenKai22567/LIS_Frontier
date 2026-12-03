"""只读 API 的响应契约。

SQLite 不会保留 ``DateTime(timezone=True)`` 的时区信息，而本项目写入的时间统一是 UTC。
这里在序列化边界补回 UTC，确保浏览器不会把裸时间误当作访问者本地时间。
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field


def _attach_utc(value: object) -> object:
    """为 SQLite 读出的无时区 datetime 恢复 UTC 语义。"""
    if isinstance(value, datetime) and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


# 复用同一 Annotated 类型，防止不同响应模型遗漏时区修复。
UtcDateTime = Annotated[datetime, BeforeValidator(_attach_utc)]
JcrQuartile = Literal["Q1", "Q2", "Q3", "Q4"]
ScuSocialTier = Literal["A", "B", "C"]


class JcrRank(BaseModel):
    category: str
    quartile: JcrQuartile


class JcrVersion(BaseModel):
    data_year: int
    edition_year: int
    release_month: int


class PaperSummary(BaseModel):
    """列表卡片所需的规范化文献字段。"""

    model_config = ConfigDict(from_attributes=True)

    is_favorite: bool = False
    id: str
    doi: str | None = None
    title: str
    title_zh: str = ""
    abstract: str = ""
    abstract_zh: str = ""
    authors: list[str] = Field(default_factory=list)
    journal_name: str
    jcr_quartiles: list[JcrQuartile] = Field(default_factory=list)
    scu_social_tier: ScuSocialTier | None = None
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
    jcr_ranks: list[JcrRank] = Field(default_factory=list)
    jcr_version: JcrVersion | None = None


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
    jcr_quartiles: list[FacetOption] = Field(default_factory=list)
    scu_social_tiers: list[FacetOption] = Field(default_factory=list)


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


class BriefingCount(BaseModel):
    """周报证据包中的稳定计数项。"""

    label: str
    count: int


class BriefingTask(BaseModel):
    """交给用户侧 AI 的版本化任务说明，而不是服务器端模型请求。"""

    kind: str
    prompt_version: str
    instructions: str
    required_sections: list[str] = Field(default_factory=list)
    next_actions: list[str] = Field(default_factory=list)


class BriefingWindow(BaseModel):
    """本期和紧邻等长对照期的闭区间。"""

    timezone: str
    current_from: date
    current_to: date
    previous_from: date
    previous_to: date


class BriefingFreshness(BaseModel):
    """自动采集状态及可用于缓存失效的数据版本。"""

    data_version: str
    last_successful_run_at: UtcDateTime | None = None
    latest_run_status: str = "unknown"
    latest_run_at: UtcDateTime | None = None
    journals_succeeded: int | None = None
    journals_total: int | None = None


class BriefingStatistics(BaseModel):
    """正文范围、噪声规模与元数据完整度。"""

    all_papers: int
    relevant_papers: int
    other_papers: int
    by_tier: list[BriefingCount] = Field(default_factory=list)
    abstracts_available: int
    translations_available: int
    abstract_coverage: float
    translation_coverage: float
    network_methods: list[BriefingCount] = Field(default_factory=list)


class BriefingPaper(BaseModel):
    """供本地 Agent 或网页 Chat 归纳的净化文献证据。"""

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
    detail_url: str
    pool: str = ""
    tier: str
    relevance_reasons: list[str] = Field(default_factory=list)
    method_tags: list[str] = Field(default_factory=list)
    method_tag_status: str = "not-applicable"
    method_tag_confidence: float = 0.0
    method_tag_reasons: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    citation_count: int = 0
    primary_source: str = ""
    abstract_source: str = ""
    source_names: list[str] = Field(default_factory=list)
    openalex_id: str = ""
    semantic_scholar_id: str = ""
    discovered_at: UtcDateTime
    updated_at: UtcDateTime


class BriefingPreviousSummary(BaseModel):
    """对照期只提供聚合证据，避免把大量旧摘要塞入聊天上下文。"""

    all_papers: int
    relevant_papers: int
    other_papers: int
    by_tier: list[BriefingCount] = Field(default_factory=list)
    pools: list[BriefingCount] = Field(default_factory=list)
    keywords: list[BriefingCount] = Field(default_factory=list)
    network_methods: list[BriefingCount] = Field(default_factory=list)


class BriefingEvidence(BaseModel):
    """本期逐篇证据和对照期聚合证据。"""

    current_papers: list[BriefingPaper] = Field(default_factory=list)
    previous_summary: BriefingPreviousSummary


class BriefingLinks(BaseModel):
    """让不同聊天客户端无需猜测后续接口地址。"""

    weekly_markdown: str
    weekly_json: str
    monthly_markdown: str
    focus_template: str
    paper_brief_template: str


class BriefingContext(BaseModel):
    """周报/月报只读上下文的完整公开契约。"""

    schema_version: str
    report_kind: str
    focus: str = ""
    task: BriefingTask
    window: BriefingWindow
    freshness: BriefingFreshness
    statistics: BriefingStatistics
    evidence: BriefingEvidence
    links: BriefingLinks


class PaperBriefingContext(BaseModel):
    """逐篇速读使用的任务说明与单篇完整证据。"""

    schema_version: str
    task: BriefingTask
    freshness: BriefingFreshness
    paper: BriefingPaper
