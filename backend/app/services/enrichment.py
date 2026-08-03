"""消费补全队列：聚合外部元数据、判定方法标签、翻译并重建搜索文本。"""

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
# PostgreSQL advisory lock 使用固定命名空间编号，确保同一数据库只有一个补全批次写入；
# 它不锁业务表，API 读请求仍可正常执行。
ENRICHMENT_LOCK_ID = 6242027


@contextmanager
def enrichment_lock(session) -> Iterator[bool]:
    """跨进程尝试获取补全锁，并保证离开上下文时释放。"""

    if session.bind and session.bind.dialect.name == "postgresql":
        # try 版本不会等待另一个 Worker，未获得锁的进程可直接返回，避免部署重启期间堆积。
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
                # advisory lock 绑定数据库连接而非事务，必须显式释放以支持连接池复用。
                session.execute(
                    text("SELECT pg_advisory_unlock(:lock_id)"),
                    {"lock_id": ENRICHMENT_LOCK_ID},
                )
    else:
        # SQLite 由数据库写锁和单机 systemd 服务约束并发；它没有 PostgreSQL advisory lock。
        yield True


def _record_from_paper(paper: Paper) -> dict:
    """把 ORM 文献转换为各来源客户端共同使用的可变记录。"""

    # 外部补全先在内存字典上合并，成功后再统一写回 ORM；这样任一来源失败不会留下字段
    # 更新一半的文献，也能沿用采集阶段的合并函数。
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
    """处理一个有上限的补全批次，返回本批选中的文献数量。"""

    settings = settings or get_settings()
    # 每批创建独立客户端，使资源生命周期与批次一致，finally 可在数据库或上游异常时
    # 一次性关闭连接池；调用方的长驻循环不会累计连接。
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
            # pending 与 processing 都可重试：进程若在标记 processing 后崩溃，下次启动仍能
            # 找回记录。空日期显式排在最后以兼容旧版 SQLite 不支持 NULLS LAST 的情况。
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
            # 先提交 processing 状态，让运行状态可观察；后续失败仍会被下一批重新选择。
            session.commit()

            records = [_record_from_paper(paper) for paper in papers]
            # 来源按可信度和成本排序：OpenAlex 批量补全，Semantic Scholar 只查询仍缺摘要
            # 的记录；方法缓存优先于模型请求，减少费用且保持相同文本判定稳定。
            openalex.enrich(records)
            semantic.enrich_missing(records)
            reused = _apply_method_tag_cache(session, records, settings)
            logger.info("Network method tag cache reused records=%s", reused)
            method_tagger.tag_records(records)

            for index, (paper, record) in enumerate(zip(papers, records, strict=True), start=1):
                journal = paper.journal
                if journal is None:
                    # 历史异常数据缺期刊时无法应用池级规则，但应结束队列状态，避免永久重试。
                    paper.enrichment_status = "complete"
                    paper.enriched_at = datetime.now(UTC)
                    continue
                result = classify(record["title"], record.get("abstract", ""), journal.pool, profile)
                record["tier"] = result.tier
                record["relevance_reasons"] = result.reasons
                # 合并、来源留痕、翻译完成后重建搜索文本，保证 API 搜索索引与最终展示字段
                # 同一事务提交，不会短暂出现“页面已翻译但中文搜索不到”的状态。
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
                # 分段提交缩短 SQLite 写事务并保留已完成进度；单篇处理保持字段原子性。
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
        # 客户端关闭不依赖数据库事务是否成功，防止上游持续失败时泄漏文件描述符。
        openalex.close()
        semantic.close()
        translator.close()
        method_tagger.close()
