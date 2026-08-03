"""按 DeepSeek → Ollama 的降级顺序翻译文献，并以原文哈希缓存结果。"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import Paper, Translation
from app.services.normalization import text_hash

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TranslationResult:
    """携带译文及生成它的供应商、模型，支持审计和缓存版本识别。"""

    content: str
    provider: str
    model: str


class TranslationService:
    """管理术语表、翻译供应商连接与数据库缓存。"""

    def __init__(self, settings: Settings) -> None:
        """加载版本化术语表，并创建供两个供应商复用的 HTTP 客户端。"""

        self.settings = settings
        self.glossary: dict[str, str] = json.loads(settings.glossary_path.read_text(encoding="utf-8"))
        # None 表示尚未探测，空字符串表示已探测但不可用；二者必须区分，否则无 Ollama 时
        # 每篇文献都会重复访问 /api/tags。
        self._ollama_model: str | None = None
        # 模型生成可能慢于元数据请求，因此最小超时设为 60 秒；连接复用降低批量翻译开销。
        self.client = httpx.Client(timeout=max(settings.request_timeout_seconds, 60), follow_redirects=True)

    def close(self) -> None:
        """释放远程模型与本地 Ollama 共用的 HTTP 连接池。"""

        self.client.close()

    def _apply_glossary(self, text: str) -> str:
        """在模型译文上应用确定性术语替换，优先处理较长词组。"""

        rendered = text
        # 长词先替换可避免短词提前破坏复合术语；同时覆盖原样和标题式大小写，不执行
        # 全文模糊匹配，以免误改普通词。
        for source, target in sorted(self.glossary.items(), key=lambda item: -len(item[0])):
            rendered = rendered.replace(source, target).replace(source.title(), target)
        return rendered

    def _deepseek(self, text: str) -> TranslationResult | None:
        """调用首选的 OpenAI 兼容翻译端点；失败返回空以触发本地降级。"""

        if not self.settings.deepseek_api_key:
            return None
        model = self.settings.deepseek_model
        try:
            response = self.client.post(
                f"{self.settings.deepseek_base_url.rstrip('/')}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self.settings.deepseek_api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": model,
                    # 低温度降低同一学术文本多次翻译的措辞漂移，有利于缓存和术语一致性。
                    "temperature": 0.1,
                    "messages": [
                        {
                            "role": "system",
                            "content": (
                                "将英文学术文本准确翻译为简体中文。保留 DOI、缩写、专有名词、数字和引用；"
                                "只输出译文，不解释。"
                            ),
                        },
                        {"role": "user", "content": text},
                    ],
                },
            )
            response.raise_for_status()
            content = response.json()["choices"][0]["message"]["content"].strip()
            # 空响应不作为成功缓存，否则后续补全将永远无法重试该字段。
            return TranslationResult(self._apply_glossary(content), "deepseek", model) if content else None
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
            # 只记录异常类型，不记录原文、响应正文或认证头；翻译失败不阻塞文献入库。
            logger.warning("DeepSeek translation failed error=%s", type(exc).__name__)
            return None

    def _detect_ollama_model(self) -> str | None:
        """解析显式配置或一次性探测可用 Ollama 模型，并缓存探测结论。"""

        if self._ollama_model is not None:
            return self._ollama_model or None
        # 显式模型优先，保证检测模型与实际调用模型完全一致，避免环境中首个模型改变行为。
        if self.settings.ollama_model:
            self._ollama_model = self.settings.ollama_model
            return self._ollama_model
        try:
            response = self.client.get(f"{self.settings.ollama_base_url.rstrip('/')}/api/tags", timeout=3)
            response.raise_for_status()
            models = [item.get("name", "") for item in response.json().get("models", [])]
            # 未配置时优先选择中文能力较稳定的 Qwen；没有则使用服务返回的首个模型。
            preferred = next((model for model in models if "qwen" in model.lower()), None)
            self._ollama_model = preferred or (models[0] if models else "")
        except (httpx.HTTPError, ValueError):
            # 将失败缓存为空字符串，避免未部署 Ollama 的服务器在每篇文献上产生连接超时。
            self._ollama_model = ""
        return self._ollama_model or None

    def _ollama(self, text: str) -> TranslationResult | None:
        """通过本地 Ollama 执行兜底翻译；不可用或失败时返回空。"""

        model = self._detect_ollama_model()
        if not model:
            return None
        try:
            response = self.client.post(
                f"{self.settings.ollama_base_url.rstrip('/')}/api/generate",
                json={
                    "model": model,
                    # 关闭流式响应便于在单个 JSON 中校验完整译文，并与远程供应商返回契约统一。
                    "stream": False,
                    "prompt": (
                        "将下面英文学术文本翻译为简体中文。保留专有名词、缩写和数字，只输出译文：\n\n"
                        f"{text}"
                    ),
                },
            )
            response.raise_for_status()
            content = response.json().get("response", "").strip()
            return TranslationResult(self._apply_glossary(content), "ollama", model) if content else None
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("Ollama translation failed model=%s error=%s", model, type(exc).__name__)
            return None

    def translate(self, text: str) -> TranslationResult | None:
        """按远程首选、本地兜底的固定顺序翻译；两者失败时保留原文字段。"""

        return self._deepseek(text) or self._ollama(text)

    def translate_field(self, session: Session, paper: Paper, field: str, text: str) -> str:
        """复用相同原文的成功缓存，否则翻译并把供应商信息加入当前事务。"""

        if not text:
            return ""
        # 缓存键包含 paper、字段和原文哈希；上游修订标题或摘要后哈希改变，会自然重新翻译，
        # 而旧记录仍保留作为历史审计信息。
        source_hash = text_hash(text)
        cached = session.scalar(
            select(Translation)
            .where(
                Translation.paper_id == paper.id,
                Translation.field == field,
                Translation.source_hash == source_hash,
                Translation.status == "success",
            )
            .order_by(Translation.updated_at.desc())
            .limit(1)
        )
        if cached:
            return cached.content
        result = self.translate(text)
        if result is None:
            return ""
        # 这里只 add 不 commit，由调用方与文献字段、搜索文本一起原子提交。
        session.add(
            Translation(
                paper_id=paper.id,
                field=field,
                source_hash=source_hash,
                provider=result.provider,
                model=result.model,
                content=result.content,
                status="success",
            )
        )
        return result.content

    def translate_paper(self, session: Session, paper: Paper) -> None:
        """翻译非 other 文献的标题与可用摘要，失败时保留已有译文。"""

        # other 数量最大且相关性最低，跳过可显著控制调用成本；后续等级提升时会再次进入
        # 补全队列并获得译文。
        if paper.tier == "other":
            return
        # ``or paper.title_zh`` 确保临时供应商故障不会用空字符串覆盖之前成功的译文。
        paper.title_zh = self.translate_field(session, paper, "title", paper.title) or paper.title_zh
        if paper.abstract:
            paper.abstract_zh = (
                self.translate_field(session, paper, "abstract", paper.abstract) or paper.abstract_zh
            )
