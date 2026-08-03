"""以“规则召回候选、模型严格确认”的两阶段流程标记网络分析方法。"""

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
# 对模型输出执行白名单约束，避免提示词偏离或供应商模型更新后把任意新标签写入公开筛选项。
ALLOWED_TAGS = {"social-network-analysis", "complex-network-analysis"}

# 提示词强调“实际使用方法”而非主题提及，并列出典型反例；这是降低神经网络、计算机网络
# 等词义混淆误报的主要语义约束。JSON 契约则让结果可逐条映射和审计。
SYSTEM_PROMPT = """你是科研方法分类专家。判断每条文献是否真正使用以下研究方法：
1. social-network-analysis：以人、组织、团队、作者等社会行动者及其关系为节点和边，进行社会网络、合作网络、共著网络等结构分析。
2. complex-network-analysis：明确使用复杂网络或网络科学的拓扑、社区、鲁棒性、多层/多重/时序网络等理论或方法。

严格排除：仅提到神经网络、计算机网络、社交媒体平台、知识图谱、一般性的“network”，或只把网络作为背景而没有网络结构分析。
只依据给出的标题、摘要和关键词，不根据期刊或常识猜测。返回 JSON 对象：
{"results":[{"id":"输入ID","tags":[允许的标签],"confidence":0到1,"reasons":["简短证据"]}]}
没有匹配时 tags 为空。confidence 表示对该判定的确信程度。"""


def _chunks(values: Iterable[tuple[str, dict]], size: int) -> Iterable[list[tuple[str, dict]]]:
    """惰性切分候选记录，避免为大队列额外复制完整列表。"""

    iterator = iter(values)
    while chunk := list(islice(iterator, size)):
        yield chunk


def _parse_json(content: str) -> dict[str, Any]:
    """兼容纯 JSON 与模型常见的 Markdown 代码块包装。"""

    rendered = content.strip()
    if rendered.startswith("```"):
        rendered = rendered.split("\n", 1)[-1]
        rendered = rendered.rsplit("```", 1)[0]
    # 根节点不是对象时返回空结果，由上层进入保守的人工复核路径，而非猜测数组语义。
    payload = json.loads(rendered)
    return payload if isinstance(payload, dict) else {}


class NetworkMethodTagger:
    """批量判定社会网络分析与复杂网络分析标签。"""

    def __init__(self, settings: Settings) -> None:
        """加载规则并创建可复用的同步 HTTP 客户端。"""

        self.settings = settings
        self.rules = load_method_rules(settings.network_methods_path)
        # 模型推理通常慢于元数据 API，超时至少放宽到 60 秒；复用客户端连接可降低批量请求
        # 的 TLS 建连成本。
        self.client = httpx.Client(
            timeout=max(settings.request_timeout_seconds, 60),
            follow_redirects=True,
        )

    def close(self) -> None:
        """释放模型服务连接池。"""

        self.client.close()

    def _is_candidate(self, record: dict) -> bool:
        """用高召回词表判断记录是否值得发送给付费模型。"""

        text = normalize_text(
            " ".join(
                [
                    record.get("title", ""),
                    record.get("abstract", ""),
                    *(record.get("keywords") or []),
                ]
            )
        )
        # 候选规则只承担“不要漏掉可能相关记录”，最终发布标签仍由模型与置信度门槛决定。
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
        """规范化并集中写入判定字段，保证各种分支使用相同数据契约。"""

        record["method_tags"] = tags
        # 即使供应商返回越界浮点值也钳制到合法概率区间，并限制理由数量控制响应体积。
        record["method_tag_status"] = status
        record["method_tag_confidence"] = round(max(0.0, min(confidence, 1.0)), 4)
        record["method_tag_reasons"] = reasons[:5]
        record["method_tag_source"] = source
        record["method_tag_model"] = model

    def _fallback(self, record: dict) -> None:
        """模型不可用时只标记待复核，不把关键词候选误当作已确认标签。"""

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
        """请求兼容 Chat Completions 的模型，并按输入 ID 索引返回项。"""

        if not self.settings.deepseek_api_key:
            # 缺少密钥等价于无模型结果，交由 fallback 进入 review，而不是阻塞文献入库。
            return {}
        documents = [
            {
                "id": record_id,
                # 截断上限控制单批 token 成本；标题完整度优先，摘要仍保留足够的方法段信息。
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
                # 部分 OpenAI 兼容端点不支持 response_format；仅在明确的请求格式错误时移除
                # 该可选参数重试，其他状态继续走统一错误处理，避免隐藏认证或限流问题。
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
            # ID 映射防止模型调整返回顺序后把标签写到错误文献；缺失 ID 会单独回退复核。
            return {
                str(item.get("id")): item
                for item in results
                if isinstance(item, dict) and item.get("id") is not None
            }
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError) as exc:
            # 不记录响应正文和完整请求，既避免元数据污染日志，也防止供应商错误页回显凭据。
            logger.warning("DeepSeek method tagging failed error=%s", type(exc).__name__)
            return {}

    def tag_records(self, records: list[dict]) -> None:
        """为记录批量写入网络方法判定，缓存命中和非候选不调用模型。"""

        candidates: list[tuple[str, dict]] = []
        for index, record in enumerate(records):
            if record.get("method_tag_cached"):
                # 缓存键由文本内容和模型版本决定，命中时复用可保证跨批次结果稳定并节省调用。
                continue
            if self._is_candidate(record):
                candidates.append((str(index), record))
            else:
                # 无候选信号是确定性规则结论，标为 not-applicable；它与“模型失败”的 review
                # 明确区分，便于后台只重试真正未完成的记录。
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
                # 白名单清洗发生在置信度判断之前；未知标签即使置信度很高也不会进入数据库。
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
                # 有标签且过阈值才发布；高置信度空标签代表明确不适用；所有低置信度结果都
                # 留在 review，宁可少标也不以可点击筛选标签误导用户。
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
