from __future__ import annotations

import logging
import re
from collections.abc import Iterable

from app.config import Settings

QUERY_SECRET = re.compile(r"(?i)((?:api[_-]?key|access[_-]?token|token|key)=)[^&\s\"']+")
BEARER_SECRET = re.compile(r"(?i)(bearer\s+)[a-z0-9._~-]+")


class SecretRedactionFilter(logging.Filter):
    def __init__(self, secrets: Iterable[str] = ()) -> None:
        super().__init__()
        self.secrets = tuple(secret for secret in secrets if secret)

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        for secret in self.secrets:
            message = message.replace(secret, "***")
        message = QUERY_SECRET.sub(r"\1***", message)
        message = BEARER_SECRET.sub(r"\1***", message)
        record.msg = message
        record.args = ()
        return True


def configure_logging(settings: Settings) -> None:
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    redaction_filter = SecretRedactionFilter(
        (
            settings.openalex_api_key,
            settings.semantic_scholar_api_key,
            settings.deepseek_api_key,
        )
    )
    root_logger = logging.getLogger()
    for handler in root_logger.handlers:
        if not any(isinstance(item, SecretRedactionFilter) for item in handler.filters):
            handler.addFilter(redaction_filter)

    # httpx emits the complete request URL at INFO, including query credentials.
    # Application warnings use the explicitly redacted URL helper instead.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
