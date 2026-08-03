from __future__ import annotations

# 翻译服务测试：使用内存 HTTP 传输验证自定义 OpenAI 兼容端点的 URL 拼接、
# 配置模型透传、响应解析和结果审计字段，不依赖真实密钥或外部网络。
import httpx

from app.config import Settings
from app.services.translation import TranslationService


def test_deepseek_uses_configured_compatible_endpoint_and_model(tmp_path):
    # 前置条件：创建空术语表，避免本机配置影响提示词；observed 用于捕获实际请求。
    glossary = tmp_path / "glossary.json"
    glossary.write_text("{}", encoding="utf-8")
    observed: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        # 记录完整目标 URL 与 JSON 请求体，并返回兼容 chat/completions 的最小成功响应。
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
    # 将服务内部真实客户端替换为 MockTransport，确保不会把测试密钥发送到网络。
    service = TranslationService(settings)
    service.client.close()
    service.client = httpx.Client(transport=httpx.MockTransport(handler))
    try:
        # 动作：通过生产 translate 入口翻译一段英文源文本。
        result = service.translate("Test source")
    finally:
        service.close()

    # 预期：兼容响应被解析为译文对象，配置模型写入审计信息。
    assert result is not None
    assert result.content == "测试译文"
    assert result.model == "test-model"
    # 预期：基础 URL 末尾斜杠不会导致双斜杠，且请求体准确使用配置模型。
    assert observed["url"] == "https://example.invalid/compatible-mode/v1/chat/completions"
    assert '"model":"test-model"' in str(observed["payload"])
