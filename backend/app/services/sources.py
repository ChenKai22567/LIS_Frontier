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
    rate_limited: int = 0
    truncated: bool = False
    requests: int = 0
    failures: int = 0


def chunks(values: Iterable[str], size: int) -> Iterable[list[str]]:
    iterator = iter(values)
    while chunk := list(islice(iterator, size)):
        yield chunk


class JsonClient:
    def __init__(self, settings: Settings, headers: dict[str, str] | None = None) -> None:
        self.settings = settings
        self.metrics = SourceMetrics()
        self.client = httpx.Client(
            timeout=settings.request_timeout_seconds,
            follow_redirects=True,
            headers=headers,
        )

    def close(self) -> None:
        self.client.close()

    def get(self, url: str, *, params: dict[str, Any] | None = None) -> dict:
        for attempt in range(self.settings.request_max_attempts):
            self.metrics.requests += 1
            try:
                response = self.client.get(url, params=params)
                if response.status_code == 429:
                    self.metrics.rate_limited += 1
                    retry_after = response.headers.get("retry-after", "")
                    delay = float(retry_after) if retry_after.isdigit() else 2 ** attempt + random.random()
                    logger.warning("Rate limited by %s; retrying in %.1fs", response.url.host, delay)
                    time.sleep(min(delay, 30))
                    continue
                response.raise_for_status()
                return response.json()
            except (httpx.HTTPError, ValueError) as exc:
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
        self.metrics.failures += 1
        return {}


class CrossrefClient(JsonClient):
    base_url = "https://api.crossref.org"

    def __init__(self, settings: Settings) -> None:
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
        records: list[dict] = []
        cursor = "*"
        max_results = self.settings.max_results_per_journal
        while len(records) < max_results:
            rows = min(self.settings.crossref_page_size, max_results - len(records))
            params: dict[str, Any] = {
                "filter": f"from-pub-date:{from_date.isoformat()},until-pub-date:{to_date.isoformat()}",
                "rows": rows,
                "cursor": cursor,
                "sort": "published",
                "order": "desc",
                "mailto": self.settings.crossref_mailto,
            }
            payload = self.get(
                f"{self.base_url}/journals/{quote(journal['issn'], safe='')}/works",
                params=params,
            )
            if not payload:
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
                    self.metrics.truncated = True
                    break
            next_cursor = message.get("next-cursor")
            if len(items) < rows or not next_cursor or next_cursor == cursor:
                break
            cursor = next_cursor
        return records

    @staticmethod
    def _parse_item(item: dict, journal: dict, end_date: date) -> dict | None:
        title = strip_markup((item.get("title") or [""])[0])
        if not title or NON_RESEARCH.match(title):
            return None
        publication_date = parse_crossref_date(item, end_date)
        if publication_date is None:
            return None
        authors = []
        for author in item.get("author") or []:
            name = " ".join(part for part in (author.get("given", ""), author.get("family", "")) if part).strip()
            if name:
                authors.append(name)
        doi = normalize_doi(item.get("DOI"))
        abstract = re.sub(r"^abstract\.?\s*", "", strip_markup(item.get("abstract")), flags=re.IGNORECASE)
        container = strip_markup((item.get("container-title") or [journal["journal"]])[0])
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
    base_url = "https://api.openalex.org/works"

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings, headers={"User-Agent": "lis-frontier/0.1", "Accept": "application/json"})

    @staticmethod
    def reconstruct_abstract(index: dict | None) -> str:
        if not index:
            return ""
        positions: list[tuple[int, str]] = []
        for word, offsets in index.items():
            positions.extend((int(offset), word) for offset in offsets)
        return " ".join(word for _, word in sorted(positions))

    def enrich(self, records: list[dict]) -> None:
        if not self.settings.openalex_api_key:
            logger.info("OPENALEX_API_KEY is not configured; skipping OpenAlex enrichment")
            return
        record_map = {record["doi"]: record for record in records if record.get("doi")}
        for batch in chunks(record_map.keys(), 40):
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
                if not record.get("abstract") and abstract:
                    record["abstract"] = abstract
                    record["abstract_source"] = "openalex"
                topics = [topic.get("display_name", "") for topic in work.get("topics") or []]
                record["keywords"] = list(dict.fromkeys([*record.get("keywords", []), *filter(None, topics)]))
                record["citation_count"] = max(record.get("citation_count", 0), int(work.get("cited_by_count") or 0))
                record["openalex_id"] = work.get("id", "")
                record["source_names"] = list(dict.fromkeys([*record.get("source_names", []), "openalex"]))
                record["external_ids"]["openalex"] = work.get("id", "")
                record["raw_sources"]["openalex"] = work


class SemanticScholarClient(JsonClient):
    base_url = "https://api.semanticscholar.org/graph/v1/paper"

    def __init__(self, settings: Settings) -> None:
        headers = {"Accept": "application/json"}
        if settings.semantic_scholar_api_key:
            headers["x-api-key"] = settings.semantic_scholar_api_key
        super().__init__(settings, headers=headers)

    def enrich_missing(self, records: list[dict]) -> None:
        if not self.settings.semantic_scholar_api_key:
            return
        for record in records:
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
            record["citation_count"] = max(record.get("citation_count", 0), int(payload.get("citationCount") or 0))
            record["semantic_scholar_id"] = payload.get("paperId", "")
            record["keywords"] = list(
                dict.fromkeys([*record.get("keywords", []), *(payload.get("fieldsOfStudy") or [])])
            )
            record["source_names"] = list(dict.fromkeys([*record.get("source_names", []), "semantic_scholar"]))
            record["external_ids"]["semantic_scholar"] = payload.get("paperId", "")
            record["raw_sources"]["semantic_scholar"] = payload
