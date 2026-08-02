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
    content: str
    provider: str
    model: str


class TranslationService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.glossary: dict[str, str] = json.loads(settings.glossary_path.read_text(encoding="utf-8"))
        self._ollama_model: str | None = None
        self.client = httpx.Client(timeout=max(settings.request_timeout_seconds, 60), follow_redirects=True)

    def close(self) -> None:
        self.client.close()

    def _apply_glossary(self, text: str) -> str:
        rendered = text
        for source, target in sorted(self.glossary.items(), key=lambda item: -len(item[0])):
            rendered = rendered.replace(source, target).replace(source.title(), target)
        return rendered

    def _deepseek(self, text: str) -> TranslationResult | None:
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
            return TranslationResult(self._apply_glossary(content), "deepseek", model) if content else None
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
            logger.warning("DeepSeek translation failed error=%s", type(exc).__name__)
            return None

    def _detect_ollama_model(self) -> str | None:
        if self._ollama_model is not None:
            return self._ollama_model or None
        if self.settings.ollama_model:
            self._ollama_model = self.settings.ollama_model
            return self._ollama_model
        try:
            response = self.client.get(f"{self.settings.ollama_base_url.rstrip('/')}/api/tags", timeout=3)
            response.raise_for_status()
            models = [item.get("name", "") for item in response.json().get("models", [])]
            preferred = next((model for model in models if "qwen" in model.lower()), None)
            self._ollama_model = preferred or (models[0] if models else "")
        except (httpx.HTTPError, ValueError):
            self._ollama_model = ""
        return self._ollama_model or None

    def _ollama(self, text: str) -> TranslationResult | None:
        model = self._detect_ollama_model()
        if not model:
            return None
        try:
            response = self.client.post(
                f"{self.settings.ollama_base_url.rstrip('/')}/api/generate",
                json={
                    "model": model,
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
        return self._deepseek(text) or self._ollama(text)

    def translate_field(self, session: Session, paper: Paper, field: str, text: str) -> str:
        if not text:
            return ""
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
        if paper.tier == "other":
            return
        paper.title_zh = self.translate_field(session, paper, "title", paper.title) or paper.title_zh
        if paper.abstract:
            paper.abstract_zh = (
                self.translate_field(session, paper, "abstract", paper.abstract) or paper.abstract_zh
            )
