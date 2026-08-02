from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import String, and_, case, cast, func, or_, select, text
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.models import IngestionRun, Journal, Paper
from app.schemas import (
    FacetOption,
    HealthResponse,
    PaperDetail,
    PaperFacets,
    PaperList,
    PaperSummary,
    RunResponse,
    StatsResponse,
)
from app.services.normalization import make_bibtex, normalize_text

router = APIRouter(prefix="/api/v1")
NETWORK_METHODS = ("social-network-analysis", "complex-network-analysis")


def _split(value: str | None) -> list[str]:
    return [part.strip() for part in (value or "").split(",") if part.strip()]


def _summary(paper: Paper) -> PaperSummary:
    return PaperSummary.model_validate(paper).model_copy(update={"bibtex": make_bibtex(paper)})


def _method_tag_clause(value: str):
    return cast(Paper.method_tags, String).like(f'%"{value}"%')


def _facets(session: Session) -> PaperFacets:
    def options(column: object) -> list[FacetOption]:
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
    )


@router.get("/papers", response_model=PaperList)
def list_papers(
    q: str = Query(default="", max_length=300),
    date_from: date | None = None,
    date_to: date | None = None,
    journal: str | None = None,
    pool: str | None = None,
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
    clauses = []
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
        invalid = set(values) - set(NETWORK_METHODS)
        if invalid:
            raise HTTPException(status_code=422, detail="Unsupported network method")
        clauses.append(or_(*(_method_tag_clause(value) for value in values)))
    if has_abstract is not None:
        clauses.append(func.length(Paper.abstract) > 0 if has_abstract else func.length(Paper.abstract) == 0)
    if has_translation is not None:
        translated = or_(func.length(Paper.title_zh) > 0, func.length(Paper.abstract_zh) > 0)
        clauses.append(translated if has_translation else ~translated)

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
    last_updated = session.scalar(select(func.max(Paper.updated_at)))
    return PaperList(
        items=[_summary(paper) for paper in papers],
        total=total,
        page=page,
        page_size=page_size,
        facets=_facets(session),
        last_updated_at=last_updated,
    )


@router.get("/papers/{paper_id}", response_model=PaperDetail)
def get_paper(paper_id: str, session: Session = Depends(get_db)) -> PaperDetail:
    paper = session.scalar(
        select(Paper).options(selectinload(Paper.source_records)).where(Paper.id == paper_id)
    )
    if paper is None:
        raise HTTPException(status_code=404, detail="Paper not found")
    return PaperDetail.model_validate(paper).model_copy(update={"bibtex": make_bibtex(paper)})


@router.get("/stats", response_model=StatsResponse)
def get_stats(session: Session = Depends(get_db)) -> StatsResponse:
    tier_counts = dict(session.execute(select(Paper.tier, func.count(Paper.id)).group_by(Paper.tier)).all())
    return StatsResponse(
        papers=session.scalar(select(func.count(Paper.id))) or 0,
        journals=session.scalar(select(func.count(Journal.id)).where(Journal.active.is_(True))) or 0,
        core=tier_counts.get("core", 0),
        proxy=tier_counts.get("proxy", 0),
        eco=tier_counts.get("eco", 0),
        other=tier_counts.get("other", 0),
        last_updated_at=session.scalar(select(func.max(Paper.updated_at))),
    )


@router.get("/runs/latest", response_model=RunResponse | None)
def latest_run(session: Session = Depends(get_db)) -> IngestionRun | None:
    return session.scalar(select(IngestionRun).order_by(IngestionRun.started_at.desc()).limit(1))


@router.get("/health", response_model=HealthResponse)
def health(session: Session = Depends(get_db)) -> HealthResponse:
    try:
        session.execute(text("SELECT 1"))
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc
    return HealthResponse(status="ok", database="ok")
