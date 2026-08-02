from datetime import date

from app.services.normalization import (
    normalize_doi,
    paper_fingerprint,
    parse_crossref_date,
    redacted_url,
    strip_markup,
)


def test_normalize_doi_and_fingerprint_are_stable() -> None:
    assert normalize_doi("https://doi.org/10.1000/ABC.1") == "10.1000/abc.1"
    first = paper_fingerprint("A Study of Science", 2026, ["Kaiyi Chen"])
    second = paper_fingerprint("  A study of science ", 2026, ["KAIYI CHEN"])
    assert first == second


def test_future_crossref_dates_are_rejected() -> None:
    item = {"published-online": {"date-parts": [[2026, 8, 3]]}}
    assert parse_crossref_date(item, date(2026, 8, 2)) is None


def test_markup_is_plain_text_and_keys_are_redacted() -> None:
    assert strip_markup("<jats:p>Hello &amp; world</jats:p>") == "Hello & world"
    rendered = redacted_url("https://api.openalex.org/works?api_key=secret&per-page=10")
    assert "secret" not in rendered
    assert "api_key=%2A%2A%2A" in rendered
