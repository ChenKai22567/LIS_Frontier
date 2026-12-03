"""LIS 文献库的同源只读 API。

所有查询都只返回服务端净化后的规范化字段。筛选、排序、分页和采集状态在数据库端
完成，前端不需要下载全量数据，也不会接触采集密钥或原始请求 URL。
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date
from itertools import groupby

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import String, and_, case, cast, func, or_, select, text
from sqlalchemy.orm import Session, selectinload

from app.accounts import current_reader
from app.database import get_db
from app.models import (
    Favorite,
    IngestionRun,
    Journal,
    JournalJcrRank,
    JournalJcrSnapshot,
    JournalScuRank,
    Paper,
    Reader,
)
from app.schemas import (
    FacetOption,
    HealthResponse,
    JcrQuartile,
    JcrRank,
    JcrVersion,
    PaperDetail,
    PaperFacets,
    PaperList,
    PaperSummary,
    RunResponse,
    ScuSocialTier,
    StatsResponse,
)
from app.services.normalization import make_bibtex, normalize_text

router = APIRouter(prefix="/api/v1")
NETWORK_METHODS = ("social-network-analysis", "complex-network-analysis")
AUTOMATIC_RUN_KINDS = ("scheduled", "bootstrap")
SUCCESSFUL_RUN_STATUSES = ("success", "partial")
JCR_QUARTILES: tuple[JcrQuartile, ...] = ("Q1", "Q2", "Q3", "Q4")
SCU_SOCIAL_TIERS: tuple[ScuSocialTier, ...] = ("A", "B", "C")


@dataclass(frozen=True)
class _JournalRanking:
    jcr_ranks: tuple[JcrRank, ...] = ()
    scu_social_tier: ScuSocialTier | None = None

    @property
    def jcr_quartiles(self) -> list[JcrQuartile]:
        return sorted({rank.quartile for rank in self.jcr_ranks})


_UNRANKED = _JournalRanking()


def _split(value: str | None) -> list[str]:
    """把逗号分隔查询参数转换为去空白的多选值。"""
    return [part.strip() for part in (value or "").split(",") if part.strip()]


def _journal_rankings(session: Session) -> tuple[dict[int | None, _JournalRanking], JcrVersion | None]:
    """一次性读取分区与版次，使本次筛选和展示共享同一快照。"""
    rows = session.execute(
        select(
            Journal.id.label("journal_id"),
            JournalScuRank.tier,
            JournalJcrRank.category,
            JournalJcrRank.quartile,
            JournalJcrSnapshot.data_year,
            JournalJcrSnapshot.edition_year,
            JournalJcrSnapshot.release_month,
        )
        .select_from(Journal)
        .outerjoin(JournalScuRank, JournalScuRank.journal_id == Journal.id)
        .outerjoin(JournalJcrRank, JournalJcrRank.journal_id == Journal.id)
        .outerjoin(JournalJcrSnapshot, JournalJcrSnapshot.id == 1)
        .where(or_(JournalScuRank.tier.is_not(None), JournalJcrRank.quartile.is_not(None)))
        .order_by(Journal.id, JournalJcrRank.category)
    )
    rankings: dict[int | None, _JournalRanking] = {}
    version = None
    for journal_id, journal_rows in groupby(rows, key=lambda row: row.journal_id):
        entries = list(journal_rows)
        first = entries[0]
        ranks = tuple(
            JcrRank(category=row.category, quartile=JCR_QUARTILES[row.quartile - 1])
            for row in entries
            if row.quartile is not None
        )
        tier: ScuSocialTier | None = first.tier
        if tier is None and ranks:
            tier = "B" if min(rank.quartile for rank in ranks) in ("Q1", "Q2") else "C"
        rankings[journal_id] = _JournalRanking(ranks, tier)
        if version is None and first.data_year is not None:
            version = JcrVersion(
                data_year=first.data_year, edition_year=first.edition_year, release_month=first.release_month
            )
    return rankings, version


def _summary_updates(paper: Paper, ranking: _JournalRanking) -> dict[str, object]:
    return {
        "bibtex": make_bibtex(paper),
        "jcr_quartiles": ranking.jcr_quartiles,
        "scu_social_tier": ranking.scu_social_tier,
    }


def _summary(paper: Paper, ranking: _JournalRanking, is_favorite: bool) -> PaperSummary:
    """从 ORM 文献生成列表模型，并按当前规范即时构造 BibTeX。"""
    return PaperSummary.model_validate(paper).model_copy(update={
        **_summary_updates(paper, ranking), "is_favorite": is_favorite,
    })


def _method_tag_clause(value: str):
    """兼容 SQLite/PostgreSQL 的 JSON 数组成员查询。

    标签只来自受控枚举，LIKE 模式不会接受任意用户片段；双引号边界可避免命中子串。
    """
    return cast(Paper.method_tags, String).like(f'%"{value}"%')


def _latest_automatic_run(
    session: Session,
    *,
    successful_only: bool,
) -> IngestionRun | None:
    """返回最新自动批次；升级后尚无新记录时回退到 legacy。

    首页统计只采用 success/partial，而运行报告允许显示最近一次失败尝试。人工 --once
    和 backfill 被明确排除，避免维护动作改写面向读者的自动更新时间。
    """
    status_clause = (
        IngestionRun.status.in_(SUCCESSFUL_RUN_STATUSES)
        if successful_only
        else True
    )
    run = session.scalar(
        select(IngestionRun)
        .where(IngestionRun.run_kind.in_(AUTOMATIC_RUN_KINDS), status_clause)
        .order_by(IngestionRun.started_at.desc())
        .limit(1)
    )
    if run is not None:
        return run
    return session.scalar(
        select(IngestionRun)
        .where(IngestionRun.run_kind == "legacy", status_clause)
        .order_by(IngestionRun.started_at.desc())
        .limit(1)
    )


def _facets(session: Session, rankings: dict[int | None, _JournalRanking]) -> PaperFacets:
    """聚合首页筛选面；计数基于全库，便于用户预判筛选规模。"""
    def options(column: object) -> list[FacetOption]:
        """为普通字符串列生成按数量降序排列的选项。"""
        rows = session.execute(
            select(column, func.count(Paper.id)).where(column != "").group_by(column).order_by(func.count(Paper.id).desc())
        ).all()
        return [FacetOption(value=str(value), count=count) for value, count in rows if value]

    method_options = [
        FacetOption(
            value=value,
            count=session.scalar(select(func.count(Paper.id)).where(_method_tag_clause(value))) or 0,
        )
        for value in NETWORK_METHODS
    ]
    journal_rows = session.execute(
        select(Paper.journal_name, Paper.pool, func.count(Paper.id))
        .where(Paper.journal_name != "")
        .group_by(Paper.journal_name, Paper.pool)
        .order_by(func.count(Paper.id).desc())
    ).all()
    year_rows = session.execute(
        select(Paper.year, func.count(Paper.id))
        .where(Paper.year.is_not(None))
        .group_by(Paper.year)
        .order_by(Paper.year.desc())
    ).all()
    jcr_counts: Counter[str] = Counter()
    scu_counts: Counter[str] = Counter()
    if rankings:
        # 以期刊 ID 分组计算文献数，每刊对同一分区的多学科记录只汇总一次。
        journal_counts = session.execute(
            select(Paper.journal_id, func.count(Paper.id))
            .where(Paper.journal_id.in_(rankings))
            .group_by(Paper.journal_id)
        )
        for journal_id, count in journal_counts:
            ranking = rankings[journal_id]
            for quartile in ranking.jcr_quartiles:
                jcr_counts[quartile] += count
            if ranking.scu_social_tier is not None:
                scu_counts[ranking.scu_social_tier] += count
    return PaperFacets(
        journals=[
            FacetOption(value=str(value), count=count, group=str(pool or ""))
            for value, pool, count in journal_rows
            if value
        ],
        pools=options(Paper.pool),
        years=[FacetOption(value=str(value), count=count) for value, count in year_rows],
        tiers=options(Paper.tier),
        types=options(Paper.paper_type),
        sources=options(Paper.primary_source),
        network_methods=method_options,
        jcr_quartiles=[FacetOption(value=value, count=jcr_counts[value]) for value in JCR_QUARTILES],
        scu_social_tiers=[FacetOption(value=value, count=scu_counts[value]) for value in SCU_SOCIAL_TIERS],
    )


@router.get("/papers", response_model=PaperList)
def list_papers(
    reader: Reader | None = Depends(current_reader),
    favorites_only: bool = False,
    q: str = Query(default="", max_length=300),
    date_from: date | None = None,
    date_to: date | None = None,
    journal: str | None = None,
    pool: str | None = None,
    jcr_quartile: str | None = None,
    scu_social_tier: str | None = None,
    tier: str | None = None,
    paper_type: str | None = None,
    source: str | None = None,
    network_method: str | None = None,
    has_abstract: bool | None = None,
    has_translation: bool | None = None,
    sort: str = Query(
        default="published_desc",
        pattern="^(published_desc|published_asc|tier|discovered_desc|relevance)$",
    ),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    session: Session = Depends(get_db),
) -> PaperList:
    """按搜索词和多维筛选返回一页文献。

    期刊与期刊池遵循产品约定：存在重合时取交集，不重合时取并集；其余多选维度
    同维度取并集、跨维度取交集。所有排序都把空发表日期稳定放在最后。
    """
    clauses = []
    if favorites_only:
        if reader is None:
            raise HTTPException(401, "unauthorized")
        clauses.append(Paper.id.in_(select(Favorite.paper_id).where(Favorite.reader_id == reader.id)))
    normalized_query = normalize_text(q)
    if normalized_query:
        pattern = f"%{normalized_query}%"
        clauses.append(Paper.search_text.ilike(pattern))
    if date_from:
        clauses.append(Paper.publication_date >= date_from)
    if date_to:
        clauses.append(Paper.publication_date <= date_to)
    journal_values = _split(journal)
    pool_values = _split(pool)
    if journal_values and pool_values:
        # 先探测所选集合是否真实重合，才能按用户定义在交集与并集之间切换。
        has_overlap = session.scalar(
            select(Paper.id)
            .where(Paper.journal_name.in_(journal_values), Paper.pool.in_(pool_values))
            .limit(1)
        ) is not None
        clauses.append(
            and_(Paper.journal_name.in_(journal_values), Paper.pool.in_(pool_values))
            if has_overlap
            else or_(Paper.journal_name.in_(journal_values), Paper.pool.in_(pool_values))
        )
    elif journal_values:
        clauses.append(Paper.journal_name.in_(journal_values))
    elif pool_values:
        clauses.append(Paper.pool.in_(pool_values))
    if values := _split(tier):
        clauses.append(Paper.tier.in_(values))
    if values := _split(paper_type):
        clauses.append(Paper.paper_type.in_(values))
    if values := _split(source):
        clauses.append(Paper.primary_source.in_(values))
    if values := _split(network_method):
        # 网络标签查询使用 JSON LIKE，必须先校验枚举，防止通配符扩大匹配范围。
        invalid = set(values) - set(NETWORK_METHODS)
        if invalid:
            raise HTTPException(status_code=422, detail="Unsupported network method")
        clauses.append(or_(*(_method_tag_clause(value) for value in values)))
    if has_abstract is not None:
        clauses.append(func.length(Paper.abstract) > 0 if has_abstract else func.length(Paper.abstract) == 0)
    if has_translation is not None:
        translated = or_(func.length(Paper.title_zh) > 0, func.length(Paper.abstract_zh) > 0)
        clauses.append(translated if has_translation else ~translated)

    jcr_values = set(_split(jcr_quartile))
    scu_values = set(_split(scu_social_tier))
    if jcr_values.difference(JCR_QUARTILES):
        raise HTTPException(status_code=422, detail="Unsupported JCR quartile")
    if scu_values.difference(SCU_SOCIAL_TIERS):
        raise HTTPException(status_code=422, detail="Unsupported SCU social sciences tier")
    rankings, _ = _journal_rankings(session)
    if jcr_values:
        journal_ids = [journal_id for journal_id, rank in rankings.items() if jcr_values.intersection(rank.jcr_quartiles)]
        clauses.append(Paper.journal_id.in_(journal_ids))
    if scu_values:
        journal_ids = [journal_id for journal_id, rank in rankings.items() if rank.scu_social_tier in scu_values]
        clauses.append(Paper.journal_id.in_(journal_ids))

    where = and_(*clauses) if clauses else True
    total = session.scalar(select(func.count(Paper.id)).where(where)) or 0
    statement = select(Paper).where(where)
    if sort == "published_asc":
        statement = statement.order_by(
            Paper.publication_date.is_(None),
            Paper.publication_date.asc(),
            Paper.discovered_at.asc(),
        )
    elif sort == "tier":
        statement = statement.order_by(
            case(
                (Paper.tier == "core", 0),
                (Paper.tier == "proxy", 1),
                (Paper.tier == "eco", 2),
                else_=3,
            ),
            Paper.publication_date.is_(None),
            Paper.publication_date.desc(),
        )
    elif sort == "discovered_desc":
        statement = statement.order_by(Paper.discovered_at.desc(), Paper.publication_date.desc())
    elif sort == "relevance" and normalized_query:
        pattern = f"%{normalized_query}%"
        statement = statement.order_by(
            case((Paper.title.ilike(pattern), 0), (Paper.title_zh.ilike(pattern), 1), else_=2),
            Paper.publication_date.desc(),
        )
    else:
        statement = statement.order_by(
            Paper.publication_date.is_(None),
            Paper.publication_date.desc(),
            Paper.discovered_at.desc(),
        )
    statement = statement.offset((page - 1) * page_size).limit(page_size)
    papers = session.scalars(statement).all()
    saved = set(session.scalars(select(Favorite.paper_id).where(
        Favorite.reader_id == reader.id, Favorite.paper_id.in_([p.id for p in papers])
    ))) if reader and papers else set()
    latest_successful_run = _latest_automatic_run(session, successful_only=True)
    return PaperList(
        items=[_summary(paper, rankings.get(paper.journal_id, _UNRANKED), paper.id in saved) for paper in papers],
        total=total,
        page=page,
        page_size=page_size,
        facets=_facets(session, rankings),
        last_updated_at=latest_successful_run.started_at if latest_successful_run else None,
    )


@router.get("/papers/{paper_id}", response_model=PaperDetail)
def get_paper(paper_id: str, reader: Reader | None = Depends(current_reader), session: Session = Depends(get_db)) -> PaperDetail:
    """按稳定 UUID 返回详情；来源记录通过 selectinload 避免延迟查询泄漏。"""
    paper = session.scalar(
        select(Paper).options(selectinload(Paper.source_records)).where(Paper.id == paper_id)
    )
    if paper is None:
        raise HTTPException(status_code=404, detail="Paper not found")
    rankings, version = _journal_rankings(session)
    ranking = rankings.get(paper.journal_id, _UNRANKED)
    return PaperDetail.model_validate(paper).model_copy(update={
        **_summary_updates(paper, ranking),
        "is_favorite": reader is not None and session.get(Favorite, (reader.id, paper.id)) is not None,
        "jcr_ranks": list(ranking.jcr_ranks),
        "jcr_version": version if ranking.jcr_ranks else None,
    })


@router.get("/stats", response_model=StatsResponse)
def get_stats(session: Session = Depends(get_db)) -> StatsResponse:
    """返回全库数量与最后一次成功自动采集的启动时间。"""
    tier_counts = dict(session.execute(select(Paper.tier, func.count(Paper.id)).group_by(Paper.tier)).all())
    latest_successful_run = _latest_automatic_run(session, successful_only=True)
    return StatsResponse(
        papers=session.scalar(select(func.count(Paper.id))) or 0,
        journals=session.scalar(select(func.count(Journal.id)).where(Journal.active.is_(True))) or 0,
        core=tier_counts.get("core", 0),
        proxy=tier_counts.get("proxy", 0),
        eco=tier_counts.get("eco", 0),
        other=tier_counts.get("other", 0),
        last_updated_at=latest_successful_run.started_at if latest_successful_run else None,
    )


@router.get("/runs/latest", response_model=RunResponse | None)
def latest_run(session: Session = Depends(get_db)) -> IngestionRun | None:
    """返回最近一次自动尝试，失败批次也保留给采集状态区显示。"""
    return _latest_automatic_run(session, successful_only=False)


@router.get("/health", response_model=HealthResponse)
def health(session: Session = Depends(get_db)) -> HealthResponse:
    """以最小只读 SQL 验证 API 与数据库链路。"""
    try:
        session.execute(text("SELECT 1"))
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc
    return HealthResponse(status="ok", database="ok")
