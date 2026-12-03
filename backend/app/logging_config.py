"""配置统一日志格式，并在任何日志写出前移除常见凭据。"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable

from app.config import Settings

# 两类正则分别覆盖 URL 查询参数与 Authorization 文本；此外过滤器还会按配置中的真实
# 密钥做精确替换，从而兼顾常见格式和供应商自定义字段。
QUERY_SECRET = re.compile(r"(?i)((?:api[_-]?key|access[_-]?token|token|key)=)[^&\s\"']+")
BEARER_SECRET = re.compile(r"(?i)(bearer\s+)[a-z0-9._~-]+")


class SecretRedactionFilter(logging.Filter):
    """在日志记录进入处理器时就地脱敏，并始终允许记录继续输出。"""

    def __init__(self, secrets: Iterable[str] = ()) -> None:
        """保存非空密钥，避免空字符串替换破坏整条日志。"""

        super().__init__()
        self.secrets = tuple(secret for secret in secrets if secret)

    def filter(self, record: logging.LogRecord) -> bool:
        """把格式化后的消息脱敏，再清空参数以防处理器重新拼回原始敏感值。"""

        message = record.getMessage()
        for secret in self.secrets:
            message = message.replace(secret, "***")
        message = QUERY_SECRET.sub(r"\1***", message)
        message = BEARER_SECRET.sub(r"\1***", message)
        record.msg = message
        record.args = ()
        return True


def configure_logging(settings: Settings) -> None:
    """初始化根日志器，并把同一个脱敏过滤器安装到所有根处理器。"""

    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    redaction_filter = SecretRedactionFilter(
        (
            settings.openalex_api_key,
            settings.semantic_scholar_api_key,
            settings.deepseek_api_key,
            settings.smtp_password,
            settings.auth_code_secret,
        )
    )
    root_logger = logging.getLogger()
    for handler in root_logger.handlers:
        # configure_logging 可能被脚本入口和应用入口重复调用；检查类型可保持安装幂等，
        # 避免同一条消息被多次扫描，也避免处理器积累无用过滤器。
        if not any(isinstance(item, SecretRedactionFilter) for item in handler.filters):
            handler.addFilter(redaction_filter)

    # httpx 在 INFO 级别输出完整请求 URL，其中可能含查询参数凭据；应用自身的警告会通过
    # redacted_url 显式脱敏，因此把底层客户端提高到 WARNING 不会损失关键失败信息。
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
