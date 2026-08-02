from __future__ import annotations

import json
import logging
from collections.abc import Iterable
from itertools import islice
from typing import Any

import httpx

from app.config import Settings
from app.services.classifier import _keyword_matches, detect_method_tags, load_method_rules
from app.services.normalization import normalize_text

logger = logging.getLogger(__name__)
ALLOWED_TAGS = {"social-network-analysis", "complex-network-analysis"}

SYSTEM_PROMPT = """你是科研方法分类专家。判断每条文献是否真正使用以下研究方法：
1. social-network-analysis：以人、组织、团队、作者等社会行动者及其关系为节点和边，进行社会网络、合作网络、共著网络等结构分析。
2. complex-network-analysis：明确使用复杂网络或网络科学的拓扑、社区、鲁棒性、多层/多重/时序网络等理论或方法。

严格排除：仅提到神经网络、计算机网络、社交媒体平台、知识图谱、一般性的“network”，或只把网络作为背景而没有网络结构分析。
只依据给出的标题、摘要和关键词，不根据期刊或常识猜测。返回 JSON 对象：
{"results":[{"id":"输入ID","tags":[允许的标签],"confidence":0到1,"reasons":["简短证据"]}]}
没有匹配时 tags 为空。confidence 表示对该判定的确信程度。"""


def _chunks(values: Iterable[tuple[str, dict]], size: int) -> Iterable[list[tuple[str, dict]]]:
    iterator = iter(values)
    while chunk := list(islice(iterator, size)):
        yield chunk


def _parse_json(content: str) -> dict[str, Any]:
    rendered = content.strip()
    if rendered.startswith("```"):
        rendered = rendered.split("\n", 1)[-1]
        rendered = rendered.rsplit("```", 1)[0]
    payload = json.loads(rendered)
    return payload if isinstance(payload, dict) else {}


class NetworkMethodTagger:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.rules = load_method_rules(settings.network_methods_path)
        self.client = httpx.Client(
            timeout=max(settings.request_timeout_seconds, 60),
            follow_redirects=True,
        )

    def close(self) -> None:
        self.client.close()

    def _is_candidate(self, record: dict) -> bool:
        text = normalize_text(
            " ".join(
                [
                    record.get("title", ""),
                    record.get("abstract", ""),
                    *(record.get("keywords") or []),
                ]
            )
        )
        terms = self.rules.get("candidate_terms", [])
        return isinstance(terms, list) and any(_keyword_matches(text, term) for term in terms)

    @staticmethod
    def _set_result(
        record: dict,
        *,
        tags: list[str],
        status: str,
        confidence: float,
        reasons: list[str],
        source: str,
        model: str,
    ) -> None:
        record["method_tags"] = tags
        record["method_tag_status"] = status
        record["method_tag_confidence"] = round(max(0.0, min(confidence, 1.0)), 4)
        record["method_tag_reasons"] = reasons[:5]
        record["method_tag_source"] = source
        record["method_tag_model"] = model

    def _fallback(self, record: dict) -> None:
        suggestions = detect_method_tags(
            record.get("title", ""),
            record.get("abstract", ""),
            record.get("keywords") or [],
            self.rules,
        )
        reason = "模型判定失败，需人工复核"
        if suggestions:
            reason += f"；规则候选：{', '.join(suggestions)}"
        self._set_result(
            record,
            tags=[],
            status="review",
            confidence=0.0,
            reasons=[reason],
            source="rules-fallback",
            model=self.settings.deepseek_model,
        )

    def _request(self, batch: list[tuple[str, dict]]) -> dict[str, dict]:
        if not self.settings.deepseek_api_key:
            return {}
        documents = [
            {
                "id": record_id,
                "title": record.get("title", "")[:600],
                "abstract": record.get("abstract", "")[:2400],
                "keywords": (record.get("keywords") or [])[:15],
            }
            for record_id, record in batch
        ]
        request_body: dict[str, Any] = {
            "model": self.settings.deepseek_model,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": json.dumps(documents, ensure_ascii=False)},
            ],
            "response_format": {"type": "json_object"},
        }
        try:
            response = self.client.post(
                f"{self.settings.deepseek_base_url.rstrip('/')}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self.settings.deepseek_api_key}",
                    "Content-Type": "application/json",
                },
                json=request_body,
            )
            if response.status_code == 400:
                request_body.pop("response_format", None)
                response = self.client.post(
                    f"{self.settings.deepseek_base_url.rstrip('/')}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self.settings.deepseek_api_key}",
                        "Content-Type": "application/json",
                    },
                    json=request_body,
                )
            response.raise_for_status()
            content = response.json()["choices"][0]["message"]["content"]
            payload = _parse_json(content)
            results = payload.get("results") or []
            return {
                str(item.get("id")): item
                for item in results
                if isinstance(item, dict) and item.get("id") is not None
            }
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError) as exc:
            logger.warning("DeepSeek method tagging failed error=%s", type(exc).__name__)
            return {}

    def tag_records(self, records: list[dict]) -> None:
        candidates: list[tuple[str, dict]] = []
        for index, record in enumerate(records):
            if record.get("method_tag_cached"):
                continue
            if self._is_candidate(record):
                candidates.append((str(index), record))
            else:
                self._set_result(
                    record,
                    tags=[],
                    status="not-applicable",
                    confidence=1.0,
                    reasons=["未检测到网络分析方法信号"],
                    source="candidate-rules",
                    model="",
                )

        for batch in _chunks(candidates, self.settings.method_tag_batch_size):
            results = self._request(batch)
            for record_id, record in batch:
                item = results.get(record_id)
                if item is None:
                    self._fallback(record)
                    continue
                tags = [
                    str(tag)
                    for tag in item.get("tags", [])
                    if str(tag) in ALLOWED_TAGS
                ]
                try:
                    confidence = float(item.get("confidence", 0))
                except (TypeError, ValueError):
                    confidence = 0.0
                reasons = [str(value) for value in item.get("reasons", []) if value]
                confirmed = confidence >= self.settings.method_tag_min_confidence
                status = "confirmed" if tags and confirmed else (
                    "not-applicable" if not tags and confirmed else "review"
                )
                self._set_result(
                    record,
                    tags=tags if status == "confirmed" else [],
                    status=status,
                    confidence=confidence,
                    reasons=reasons or ["模型未返回判定证据"],
                    source="deepseek",
                    model=self.settings.deepseek_model,
                )
