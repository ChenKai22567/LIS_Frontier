"""封装 Crossref、OpenAlex 与 Semantic Scholar 的采集和字段补全策略。"""

from __future__ import annotations

import logging
import random
import re
import time
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from itertools import islice
from typing import Any
from urllib.parse import quote

import httpx

from app.config import Settings
from app.services.normalization import (
    doi_url,
    normalize_doi,
    parse_crossref_date,
    redacted_url,
    strip_markup,
)

logger = logging.getLogger(__name__)
# 在主来源入口排除勘误、撤稿、封面与目录等非研究内容，避免它们进入后续昂贵的补全和
# 翻译队列。规则锚定标题开头，防止正文题名中偶然提及 correction 等词被误删。
NON_RESEARCH = re.compile(
    r"^(author correction|publisher correction|correction(?:\s+to)?\s*:|corrigendum\b|"
    r"retraction\b|erratum\b|expression of concern\b|addendum\b|editorial(?:\s*:|\s*$)|"
    r"news & views|reply to|response to|issue information|volume information|cover image|"
    r"front cover|back cover|table of contents|contents$|masthead$|editorial board$|index$|"
    r"withdrawn:)",
    re.IGNORECASE,
)


@dataclass
class SourceMetrics:
    """累计单个来源客户端的请求、限流、失败和安全上限状态。"""

    rate_limited: int = 0
    truncated: bool = False
    requests: int = 0
    failures: int = 0


def chunks(values: Iterable[str], size: int) -> Iterable[list[str]]:
    """惰性把标识符切分为上游接口允许的批量大小。"""

    iterator = iter(values)
    while chunk := list(islice(iterator, size)):
        yield chunk


class JsonClient:
    """为元数据来源提供统一的重试、限流统计与安全日志策略。"""

    def __init__(self, settings: Settings, headers: dict[str, str] | None = None) -> None:
        """创建共享配置和可复用连接池；每个来源实例拥有独立指标。"""

        self.settings = settings
        self.metrics = SourceMetrics()
        self.client = httpx.Client(
            timeout=settings.request_timeout_seconds,
            follow_redirects=True,
            headers=headers,
        )

    def close(self) -> None:
        """释放 HTTP 连接池。"""

        self.client.close()

    def get(self, url: str, *, params: dict[str, Any] | None = None) -> dict:
        """GET JSON，并对限流和瞬时网络错误执行有上限的指数退避。"""

        for attempt in range(self.settings.request_max_attempts):
            self.metrics.requests += 1
            try:
                response = self.client.get(url, params=params)
                if response.status_code == 429:
                    self.metrics.rate_limited += 1
                    retry_after = response.headers.get("retry-after", "")
                    # 尊重供应商明确给出的秒数；否则指数退避叠加随机抖动，避免多个 Worker
                    # 在同一时刻再次请求形成“惊群”。等待上限防止单个批次无限挂起。
                    delay = float(retry_after) if retry_after.isdigit() else 2 ** attempt + random.random()
                    logger.warning("Rate limited by %s; retrying in %.1fs", response.url.host, delay)
                    time.sleep(min(delay, 30))
                    continue
                response.raise_for_status()
                # JSON 解码失败与 HTTP 失败走同一重试路径，因为上游网关偶尔会返回 HTML。
                return response.json()
            except (httpx.HTTPError, ValueError) as exc:
                # 异常对象可能携带包含 api_key 的最终 URL；写日志前必须集中脱敏，且只记录
                # 异常类型，不记录响应正文。
                request_url = str(getattr(getattr(exc, "request", None), "url", url))
                logger.warning(
                    "Metadata request failed attempt=%s/%s url=%s error=%s",
                    attempt + 1,
                    self.settings.request_max_attempts,
                    redacted_url(request_url),
                    type(exc).__name__,
                )
                if attempt + 1 < self.settings.request_max_attempts:
                    time.sleep(min(2 ** attempt + random.random(), 15))
        # 返回空对象把“来源不可用”降级为字段缺失，采集主流程可继续入库其他来源的数据。
        self.metrics.failures += 1
        return {}


class CrossrefClient(JsonClient):
    """作为主采集源，按期刊 ISSN 与日期窗口完整游标分页。"""

    base_url = "https://api.crossref.org"

    def __init__(self, settings: Settings) -> None:
        """设置 Crossref 推荐的可联系 User-Agent，以进入礼貌访问池。"""

        mailto = settings.crossref_mailto or "not-configured@example.com"
        super().__init__(
            settings,
            headers={
                "User-Agent": f"lis-frontier/0.1 (mailto:{mailto})",
                "Accept": "application/json",
            },
        )

    def fetch_journal(
        self,
        journal: dict,
        from_date: date,
        to_date: date,
    ) -> list[dict]:
        """抓取单一期刊日期窗口内的研究记录，直到分页结束或达到安全上限。"""

        records: list[dict] = []
        # Crossref 深分页使用不透明 cursor；星号表示第一页，不能用易漂移的 offset 替代。
        cursor = "*"
        max_results = self.settings.max_results_per_journal
        while len(records) < max_results:
            # 最后一页按剩余额度收缩，保证任何情况下返回量不超过单刊安全上限。
            rows = min(self.settings.crossref_page_size, max_results - len(records))
            # 不得携带 sort/order：Crossref 禁止日期类排序与 cursor 深分页组合，否则整页 400；
            # 抓取窗口由 filter 限定且分页遍历到结束，完整性不依赖返回顺序。
            params: dict[str, Any] = {
                "filter": f"from-pub-date:{from_date.isoformat()},until-pub-date:{to_date.isoformat()}",
                "rows": rows,
                "cursor": cursor,
                "mailto": self.settings.crossref_mailto,
            }
            payload = self.get(
                f"{self.base_url}/journals/{quote(journal['issn'], safe='')}/works",
                params=params,
            )
            if not payload:
                # 主来源完全不可用时抛错，让批次状态准确记录失败期刊，而不是误报为零新增。
                raise RuntimeError("Crossref returned no usable response")
            message = payload.get("message") or {}
            items = message.get("items") or []
            if not items:
                break
            for item in items:
                parsed = self._parse_item(item, journal, to_date)
                if parsed is not None:
                    records.append(parsed)
                if len(records) >= max_results:
                    # 显式记录截断，运维可区分“确实只有这些记录”和“触发任务保护上限”。
                    self.metrics.truncated = True
                    break
            next_cursor = message.get("next-cursor")
            # 短页、缺失游标或游标不前进都代表安全终止条件，防止异常响应造成死循环。
            if len(items) < rows or not next_cursor or next_cursor == cursor:
                break
            cursor = next_cursor
        return records

    @staticmethod
    def _parse_item(item: dict, journal: dict, end_date: date) -> dict | None:
        """清洗 Crossref 条目并转换为内部统一记录；非研究或越界记录返回空。"""

        title = strip_markup((item.get("title") or [""])[0])
        if not title or NON_RESEARCH.match(title):
            return None
        publication_date = parse_crossref_date(item, end_date)
        if publication_date is None:
            return None
        # 作者按 given + family 组合且丢弃空项，不反推姓名顺序，避免对多语言姓名做错误猜测。
        authors = []
        for author in item.get("author") or []:
            name = " ".join(part for part in (author.get("given", ""), author.get("family", "")) if part).strip()
            if name:
                authors.append(name)
        doi = normalize_doi(item.get("DOI"))
        # Crossref 摘要常含 JATS 标签和冗余 “Abstract” 前缀，服务端清洗后始终作为纯文本。
        abstract = re.sub(r"^abstract\.?\s*", "", strip_markup(item.get("abstract")), flags=re.IGNORECASE)
        container = strip_markup((item.get("container-title") or [journal["journal"]])[0])
        # raw_sources 保留可审计原始数据，规范字段则供合并与前端使用；字段来源单独记录，
        # 后续 OpenAlex/Semantic Scholar 只补缺而不模糊来源责任。
        return {
            "doi": doi,
            "title": title,
            "abstract": abstract,
            "authors": authors,
            "journal_name": container or journal["journal"],
            "publication_date": publication_date,
            "year": publication_date.year,
            "paper_type": item.get("type") or "journal-article",
            "canonical_url": doi_url(doi) or item.get("URL", ""),
            "pool": journal["pool"],
            "keywords": item.get("subject") or [],
            "citation_count": int(item.get("is-referenced-by-count") or 0),
            "primary_source": "crossref",
            "abstract_source": "crossref" if abstract else "",
            "source_names": ["crossref"],
            "external_ids": {"crossref": doi or item.get("URL", "")},
            "raw_sources": {"crossref": item},
        }


class OpenAlexClient(JsonClient):
    """按 DOI 批量补充摘要、主题、引用量与 OpenAlex 标识符。"""

    base_url = "https://api.openalex.org/works"

    def __init__(self, settings: Settings) -> None:
        """创建 OpenAlex 客户端；API Key 在查询参数中由日志层负责脱敏。"""

        super().__init__(settings, headers={"User-Agent": "lis-frontier/0.1", "Accept": "application/json"})

    @staticmethod
    def reconstruct_abstract(index: dict | None) -> str:
        """按位置索引还原 OpenAlex 倒排摘要。"""

        if not index:
            return ""
        positions: list[tuple[int, str]] = []
        for word, offsets in index.items():
            positions.extend((int(offset), word) for offset in offsets)
        # 同一词可能出现在多个 offset，展开后全局排序才能恢复原始词序。
        return " ".join(word for _, word in sorted(positions))

    def enrich(self, records: list[dict]) -> None:
        """原地补全带 DOI 的记录；未配置 Key 时明确跳过。"""

        if not self.settings.openalex_api_key:
            logger.info("OPENALEX_API_KEY is not configured; skipping OpenAlex enrichment")
            return
        # DOI 映射让返回顺序与请求顺序解耦；无 DOI 记录不能可靠关联，因此不做模糊匹配。
        record_map = {record["doi"]: record for record in records if record.get("doi")}
        for batch in chunks(record_map.keys(), 40):
            # 控制 OR 过滤器长度，避免 URL 过长或上游解析超时。
            doi_filter = "|".join(f"https://doi.org/{doi}" for doi in batch)
            payload = self.get(
                self.base_url,
                params={
                    "filter": f"doi:{doi_filter}",
                    "per-page": 100,
                    "select": "id,doi,abstract_inverted_index,topics,cited_by_count,type,primary_location",
                    "api_key": self.settings.openalex_api_key,
                },
            )
            for work in payload.get("results") or []:
                doi = normalize_doi(work.get("doi"))
                record = record_map.get(doi or "")
                if record is None:
                    continue
                abstract = self.reconstruct_abstract(work.get("abstract_inverted_index"))
                # Crossref 是主来源，已有摘要不覆盖；只有缺失时才采用 OpenAlex 并标记来源。
                if not record.get("abstract") and abstract:
                    record["abstract"] = abstract
                    record["abstract_source"] = "openalex"
                topics = [topic.get("display_name", "") for topic in work.get("topics") or []]
                # dict 保序去重可保留 Crossref 主题在前，同时合并 OpenAlex 的更细粒度 topics。
                record["keywords"] = list(dict.fromkeys([*record.get("keywords", []), *filter(None, topics)]))
                # 引用数取多个来源最大值，避免某一来源更新滞后导致历史数值回退。
                record["citation_count"] = max(record.get("citation_count", 0), int(work.get("cited_by_count") or 0))
                record["openalex_id"] = work.get("id", "")
                record["source_names"] = list(dict.fromkeys([*record.get("source_names", []), "openalex"]))
                record["external_ids"]["openalex"] = work.get("id", "")
                record["raw_sources"]["openalex"] = work


class SemanticScholarClient(JsonClient):
    """作为可选兜底源，仅补充仍缺失摘要的 DOI 文献。"""

    base_url = "https://api.semanticscholar.org/graph/v1/paper"

    def __init__(self, settings: Settings) -> None:
        """仅在配置 Key 时发送认证头；未配置时客户端保持可构造但不会请求。"""

        headers = {"Accept": "application/json"}
        if settings.semantic_scholar_api_key:
            headers["x-api-key"] = settings.semantic_scholar_api_key
        super().__init__(settings, headers=headers)

    def enrich_missing(self, records: list[dict]) -> None:
        """逐篇补全缺失摘要，任何单篇失败都不影响其他记录。"""

        if not self.settings.semantic_scholar_api_key:
            return
        for record in records:
            # 已有摘要遵循来源优先级不再请求；无 DOI 无法构造稳定 Paper ID，也不做标题猜测。
            if record.get("abstract") or not record.get("doi"):
                continue
            payload = self.get(
                f"{self.base_url}/DOI:{quote(record['doi'], safe='')}",
                params={"fields": "paperId,abstract,citationCount,fieldsOfStudy,url"},
            )
            if not payload:
                continue
            abstract = strip_markup(payload.get("abstract"))
            if abstract:
                record["abstract"] = abstract
                record["abstract_source"] = "semantic_scholar"
            # 与 OpenAlex 相同，计数只增不减；其他字段通过有序去重保留既有来源信息。
            record["citation_count"] = max(record.get("citation_count", 0), int(payload.get("citationCount") or 0))
            record["semantic_scholar_id"] = payload.get("paperId", "")
            record["keywords"] = list(
                dict.fromkeys([*record.get("keywords", []), *(payload.get("fieldsOfStudy") or [])])
            )
            record["source_names"] = list(dict.fromkeys([*record.get("source_names", []), "semantic_scholar"]))
            record["external_ids"]["semantic_scholar"] = payload.get("paperId", "")
            record["raw_sources"]["semantic_scholar"] = payload
