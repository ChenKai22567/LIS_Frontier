from __future__ import annotations

import httpx

from app.config import Settings
from app.services.translation import TranslationService


def test_deepseek_uses_configured_compatible_endpoint_and_model(tmp_path):
    glossary = tmp_path / "glossary.json"
    glossary.write_text("{}", encoding="utf-8")
    observed: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        observed["url"] = str(request.url)
        observed["payload"] = request.read().decode("utf-8")
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "测试译文"}}]},
        )

    settings = Settings(
        deepseek_base_url="https://example.invalid/compatible-mode/v1/",
        deepseek_api_key="test-key",
        deepseek_model="test-model",
        glossary_path=glossary,
    )
    service = TranslationService(settings)
    service.client.close()
    service.client = httpx.Client(transport=httpx.MockTransport(handler))
    try:
        result = service.translate("Test source")
    finally:
        service.close()

    assert result is not None
    assert result.content == "测试译文"
    assert result.model == "test-model"
    assert observed["url"] == "https://example.invalid/compatible-mode/v1/chat/completions"
    assert '"model":"test-model"' in str(observed["payload"])
