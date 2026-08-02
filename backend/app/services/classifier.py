from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from app.services.normalization import normalize_text

STRICT_POOLS = {"comprehensive-high-impact", "ai-usage-behavior"}


@dataclass(frozen=True)
class ClassificationResult:
    tier: str
    reasons: list[str]


def load_profile(path: Path) -> dict[str, list[str]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return {
        "core": [normalize_text(value) for value in payload.get("core", []) if value],
        "proxy": [normalize_text(value) for value in payload.get("proxy", []) if value],
        "eco": [normalize_text(value) for value in payload.get("eco", []) if value],
    }


def load_method_rules(path: Path) -> dict[str, object]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return {
        "candidate_terms": [
            normalize_text(value) for value in payload.get("candidate_terms", []) if value
        ],
        "tags": {
            tag: [normalize_text(value) for value in keywords if value]
            for tag, keywords in payload.get("tags", {}).items()
        },
    }


def _keyword_matches(text: str, keyword: str) -> bool:
    if len(keyword) <= 4 and " " not in keyword:
        return re.search(rf"(?<!\w){re.escape(keyword)}(?!\w)", text) is not None
    return keyword in text


def detect_method_tags(
    title: str,
    abstract: str,
    keywords: list[str],
    rules: dict[str, object],
) -> list[str]:
    text = normalize_text(" ".join([title, abstract, *keywords]))
    tag_rules = rules.get("tags", {})
    if not isinstance(tag_rules, dict):
        return []
    return [
        tag
        for tag, terms in tag_rules.items()
        if isinstance(terms, list)
        if any(_keyword_matches(text, term) for term in terms)
    ]


def _hits(text: str, keywords: list[str]) -> list[str]:
    return [keyword for keyword in keywords if keyword and keyword in text]


def classify(title: str, abstract: str, pool: str, profile: dict[str, list[str]]) -> ClassificationResult:
    text = normalize_text(f"{title} {abstract}")
    core_hits = _hits(text, profile["core"])
    proxy_hits = _hits(text, profile["proxy"])
    eco_hits = _hits(text, profile["eco"])
    strict = pool in STRICT_POOLS

    if core_hits:
        tier = "core" if (len(core_hits) >= 2 or (not strict and (proxy_hits or eco_hits))) else "proxy"
    elif proxy_hits:
        tier = "proxy" if (len(proxy_hits) >= 2 or (not strict and eco_hits)) else (
            "other" if strict else "eco"
        )
    elif eco_hits:
        tier = "eco" if (not strict or len(eco_hits) >= 3) else "other"
    else:
        tier = "other"

    reasons = [
        *(f"core:{value}" for value in core_hits[:5]),
        *(f"proxy:{value}" for value in proxy_hits[:5]),
        *(f"eco:{value}" for value in eco_hits[:5]),
    ]
    return ClassificationResult(tier=tier, reasons=reasons)
