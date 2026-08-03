"""执行可解释的 LIS 相关性分级，并提供网络分析候选词规则。"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from app.services.normalization import normalize_text

# 综合高影响力与 AI 使用行为期刊主题跨度更大，单个弱关键词容易产生大量误报，因此需要
# 更高的共同出现门槛；专业 LIS 期刊则可利用期刊范围作为额外先验。
STRICT_POOLS = {"comprehensive-high-impact", "ai-usage-behavior"}


@dataclass(frozen=True)
class ClassificationResult:
    """保存最终相关性等级及可展示、可审计的命中依据。"""

    tier: str
    reasons: list[str]


def load_profile(path: Path) -> dict[str, list[str]]:
    """读取 core/proxy/eco 词表，并预先规范化以匹配入库文本。"""

    payload = json.loads(path.read_text(encoding="utf-8"))
    # 在加载时统一大小写、Unicode 与标点处理，避免每篇文献重复规范化静态规则。
    return {
        "core": [normalize_text(value) for value in payload.get("core", []) if value],
        "proxy": [normalize_text(value) for value in payload.get("proxy", []) if value],
        "eco": [normalize_text(value) for value in payload.get("eco", []) if value],
    }


def load_method_rules(path: Path) -> dict[str, object]:
    """加载网络方法候选词和细分类标签规则。"""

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
    """短词按词边界匹配，长短语按子串匹配，以降低缩写误报。"""

    # 如 SNA 之类短缩写若直接使用 ``in``，会命中其他单词内部；含空格的短语和较长术语
    # 边界歧义较小，子串匹配还能覆盖常见的复合变体。
    if len(keyword) <= 4 and " " not in keyword:
        return re.search(rf"(?<!\w){re.escape(keyword)}(?!\w)", text) is not None
    return keyword in text


def detect_method_tags(
    title: str,
    abstract: str,
    keywords: list[str],
    rules: dict[str, object],
) -> list[str]:
    """依据确定性关键词规则返回网络分析标签候选。"""

    # 标题、摘要和作者关键词合并判断，是因为任一字段都可能承载方法信息；该结果仅用于
    # 模型失败时提示人工复核，不会凭弱规则直接发布为已确认标签。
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
    """按配置顺序返回全部命中词，便于稳定地生成分类理由。"""

    return [keyword for keyword in keywords if keyword and keyword in text]


def classify(title: str, abstract: str, pool: str, profile: dict[str, list[str]]) -> ClassificationResult:
    """结合文本命中和期刊池先验，将文献分为 core/proxy/eco/other。"""

    text = normalize_text(f"{title} {abstract}")
    core_hits = _hits(text, profile["core"])
    proxy_hits = _hits(text, profile["proxy"])
    eco_hits = _hits(text, profile["eco"])
    strict = pool in STRICT_POOLS

    # 分级有意采用逐层降级，而不是简单“最高命中即最高等级”：严格池需要多个同层证据，
    # 专业池则允许跨层证据互相印证，从而兼顾召回率与首页核心文献的准确性。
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

    # 每层最多保留五项，足以解释判定又不会让高频术语文献膨胀数据库和接口响应。
    reasons = [
        *(f"core:{value}" for value in core_hits[:5]),
        *(f"proxy:{value}" for value in proxy_hits[:5]),
        *(f"eco:{value}" for value in eco_hits[:5]),
    ]
    return ClassificationResult(tier=tier, reasons=reasons)
