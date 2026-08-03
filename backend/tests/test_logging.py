# 日志安全测试：保证 URL 查询密钥、Bearer 令牌和配置中的字面密钥统一脱敏，
# 同时验证过滤器可继续放行日志记录，而不是通过丢弃日志来隐藏敏感信息。
import logging

from app.logging_config import SecretRedactionFilter


def test_secret_redaction_filter_masks_query_and_bearer_values() -> None:
    # 前置条件：同一日志消息包含三种常见泄密形式，并保留一个普通查询参数作对照。
    record = logging.LogRecord(
        "test",
        logging.INFO,
        __file__,
        1,
        "url=https://example.test?api_key=visible&x=1 auth=Bearer token.value literal-secret",
        (),
        None,
    )
    # 动作：运行生产日志过滤器；预期返回真，表示记录仍应进入后续日志处理器。
    assert SecretRedactionFilter(("literal-secret",)).filter(record)
    rendered = record.getMessage()
    # 预期：三类原始秘密均不可见，且恰好各替换为一个统一掩码，避免漏脱敏或过度替换。
    assert "visible" not in rendered
    assert "token.value" not in rendered
    assert "literal-secret" not in rendered
    assert rendered.count("***") == 3
