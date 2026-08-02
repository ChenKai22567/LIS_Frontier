from __future__ import annotations

import hashlib
import html
import json
import re
import unicodedata
from datetime import date
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

DOI_PREFIXES = (
    "https://doi.org/",
    "http://doi.org/",
    "https://dx.doi.org/",
    "http://dx.doi.org/",
    "doi:",
)


def strip_markup(value: str | None) -> str:
    if not value:
        return ""
    text = re.sub(r"<[^>]*>", " ", value)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def normalize_doi(value: str | None) -> str | None:
    if not value:
        return None
    normalized = html.unescape(value).strip().lower()
    for prefix in DOI_PREFIXES:
        if normalized.startswith(prefix):
            normalized = normalized[len(prefix) :]
            break
    normalized = normalized.strip().strip(".").strip()
    return normalized or None


def doi_url(doi: str | None) -> str:
    return f"https://doi.org/{doi}" if doi else ""


def normalize_text(value: str | None) -> str:
    if not value:
        return ""
    text = unicodedata.normalize("NFKC", strip_markup(value)).lower()
    text = re.sub(r"[^\w\u3400-\u9fff]+", " ", text, flags=re.UNICODE)
    return re.sub(r"\s+", " ", text).strip()


def paper_fingerprint(title: str, year: int | None, authors: list[str]) -> str:
    first_author = authors[0] if authors else ""
    payload = "|".join((normalize_text(title), str(year or ""), normalize_text(first_author)))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def text_hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def parse_crossref_date(item: dict, end_date: date) -> date | None:
    candidates = ("published-print", "published-online", "issued", "created")
    for key in candidates:
        parts = ((item.get(key) or {}).get("date-parts") or [[]])[0]
        if not parts:
            continue
        try:
            year = int(parts[0])
            month = int(parts[1]) if len(parts) > 1 else 1
            day = int(parts[2]) if len(parts) > 2 else 1
            parsed = date(year, month, day)
        except (TypeError, ValueError):
            continue
        return parsed if parsed <= end_date else None
    return None


def build_search_text(*parts: object) -> str:
    flattened: list[str] = []
    for part in parts:
        if isinstance(part, list):
            flattened.extend(str(value) for value in part)
        elif part:
            flattened.append(str(part))
    return normalize_text(" ".join(flattened))


def redacted_url(url: str) -> str:
    split = urlsplit(url)
    query = []
    for key, value in parse_qsl(split.query, keep_blank_values=True):
        query.append((key, "***" if key.lower() in {"api_key", "key", "token"} else value))
    return urlunsplit((split.scheme, split.netloc, split.path, urlencode(query), split.fragment))


def make_bibtex(paper: object) -> str:
    title = getattr(paper, "title", "")
    authors = getattr(paper, "authors", []) or []
    year = getattr(paper, "year", None) or ""
    journal = getattr(paper, "journal_name", "")
    doi = getattr(paper, "doi", None) or ""
    first_family = normalize_text(authors[0]).split(" ")[-1] if authors else "paper"
    key = re.sub(r"[^a-z0-9]", "", f"{first_family}{year}") or "paper"
    values = {
        "title": title.replace("{", "").replace("}", ""),
        "author": " and ".join(authors),
        "journal": journal,
        "year": year,
        "doi": doi,
    }
    lines = [f"@article{{{key},"]
    lines.extend(f"  {field} = {{{value}}}," for field, value in values.items() if value)
    lines.append("}")
    return "\n".join(lines)


def compact_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
