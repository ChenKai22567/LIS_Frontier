import logging

from app.logging_config import SecretRedactionFilter


def test_secret_redaction_filter_masks_query_and_bearer_values() -> None:
    record = logging.LogRecord(
        "test",
        logging.INFO,
        __file__,
        1,
        "url=https://example.test?api_key=visible&x=1 auth=Bearer token.value literal-secret",
        (),
        None,
    )
    assert SecretRedactionFilter(("literal-secret",)).filter(record)
    rendered = record.getMessage()
    assert "visible" not in rendered
    assert "token.value" not in rendered
    assert "literal-secret" not in rendered
    assert rendered.count("***") == 3
