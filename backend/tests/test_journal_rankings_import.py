from __future__ import annotations

import io
from pathlib import Path

import pytest
from pypdf import PdfWriter
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.journal_rankings import (
    PDF_RANK,
    ImportValidationError,
    JcrReport,
    JcrSource,
    JcrVersion,
    discover_jcr_source,
    parse_jcr_report,
    replace_jcr,
    replace_scu,
)
from app.models import Journal, JournalJcrRank, JournalJcrSnapshot, JournalScuRank


@pytest.fixture()
def sessions():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    with factory.begin() as session:
        session.add_all([
            Journal(id=1, issn="2330-1635", name="Recognized English Journal", pool="core"),
            Journal(id=2, issn="0138-9130", name="图书馆论坛", pool="core"),
        ])
    yield factory
    engine.dispose()


def test_discover_latest_version_and_keep_pdf_on_expected_host() -> None:
    listing = """
    <a href="/resource-832709-JCR-2025.iunie-2026.site.pdf">Cuartilele</a>, (JIF Quartile)
    conform Journal Citation Reports-JCR 2025, ediția iunie 2026.
    <a href="/resource-456-older.pdf">Cuartilele</a>, (JIF Quartile)
    conform Journal Citation Reports-JCR 2024, ediția iunie 2025.
    """
    source = discover_jcr_source(listing)
    assert source.version == JcrVersion(2025, 2026, 6)
    assert source.url == "https://uefiscdi.gov.ro/resource-832709-JCR-2025.iunie-2026.site.pdf"
    with pytest.raises(ImportValidationError, match="Unexpected JCR PDF link"):
        discover_jcr_source(listing.replace('href="/resource-832709', 'href="https://example.org/resource-832709'))


def test_jcr_pdf_row_reads_jif_and_preserves_wrapped_category() -> None:
    source = (
        "Journal 2330-1635 2330-1643 COMPUTER SCIENCE,\n"
        "INTERDISCIPLINARY APPLICATIONS SCIE,\nSSCI Q2 Q1\n"
        "Journal 2330-1635 2330-1643 INFORMATION SCIENCE & LIBRARY SCIENCE SSCI Q1 Q3\n"
        "Another Journal N/A 0138-9130 EDUCATION ESCI N/A Q4\n"
        "STUDIES IN ENGLISH LITERATURE 1500-1900 0039-3657 1522-9270 LITERATURE, BRITISH ISLES AHCI N/A Q2\n"
    )
    assert PDF_RANK.findall(source) == [
        ("2330-1635", "2330-1643", "COMPUTER SCIENCE,\nINTERDISCIPLINARY APPLICATIONS", "Q2"),
        ("2330-1635", "2330-1643", "INFORMATION SCIENCE & LIBRARY SCIENCE", "Q1"),
        ("N/A", "0138-9130", "EDUCATION", "N/A"),
        ("0039-3657", "1522-9270", "LITERATURE, BRITISH ISLES", "N/A"),
    ]


def test_jcr_pdf_version_mismatch_is_rejected() -> None:
    writer = PdfWriter()
    writer.add_metadata({"/Title": "JCR 2024.iunie 2025.xlsx"})
    writer.add_blank_page(width=100, height=100)
    data = io.BytesIO()
    writer.write(data)
    with pytest.raises(ImportValidationError, match="version differs"):
        parse_jcr_report(data.getvalue(), JcrSource(JcrVersion(2025, 2026, 6), "https://uefiscdi.gov.ro/"))


def _report(version: JcrVersion, sha: str, ranks: dict[str, dict[str, int]]) -> JcrReport:
    return JcrReport(JcrSource(version, "https://uefiscdi.gov.ro/resource-123.pdf"), sha, ranks)


def test_jcr_update_keeps_same_year_corrections_and_preserves_data_on_failure(sessions) -> None:
    edition = JcrVersion(2025, 2026, 6)
    old = _report(edition, "a" * 64, {"2330-1635": {"Category 1": 1, "Category 2": 3}})
    revised = _report(edition, "b" * 64, {"2330-1635": {"Category 1": 2}, "0138-9130": {"Category 3": 4}})
    with sessions.begin() as session:
        assert replace_jcr(session, old, None, dry_run=True) == (1, 2, True)
    with sessions.begin() as session:
        assert session.get(JournalJcrSnapshot, 1) is None
        assert replace_jcr(session, old, None) == (1, 2, True)
    with sessions.begin() as session:
        assert replace_jcr(session, old, old.sha256) == (1, 2, False)
    with sessions.begin() as session:
        assert replace_jcr(session, revised, old.sha256) == (2, 2, True)
    with pytest.raises(ImportValidationError, match="snapshot changed"), sessions.begin() as session:
        replace_jcr(session, old, old.sha256)
    invalid = _report(JcrVersion(2026, 2027, 6), "c" * 64, {"1234-5678": {"Category 4": 1}})
    with pytest.raises(ImportValidationError, match="matched no configured journals"), sessions.begin() as session:
        replace_jcr(session, invalid, revised.sha256)
    with sessions() as session:
        assert session.get(JournalJcrSnapshot, 1).sha256 == revised.sha256
        rows = session.scalars(select(JournalJcrRank).order_by(JournalJcrRank.journal_id)).all()
        assert [(row.journal_id, row.category, row.quartile) for row in rows] == [
            (1, "Category 1", 2), (2, "Category 3", 4),
        ]


def test_jcr_rejects_major_loss_of_previously_matched_journals(sessions) -> None:
    with sessions.begin() as session:
        session.add(Journal(id=3, issn="0028-0836", name="Nature", pool="core"))
    old = _report(JcrVersion(2025, 2026, 6), "a" * 64, {
        "2330-1635": {"Information science": 1},
        "0138-9130": {"Information science": 2},
        "0028-0836": {"Multidisciplinary sciences": 1},
    })
    new = _report(JcrVersion(2026, 2027, 6), "b" * 64, {"0028-0836": {"Multidisciplinary sciences": 1}})
    with sessions.begin() as session:
        assert replace_jcr(session, old, None) == (3, 3, True)
    with pytest.raises(ImportValidationError, match="only 1 of 3"), sessions.begin() as session:
        replace_jcr(session, new, old.sha256)
    with sessions.begin() as session:
        assert session.get(JournalJcrSnapshot, 1).sha256 == old.sha256
        assert len(session.scalars(select(JournalJcrRank)).all()) == 3
        assert replace_jcr(session, new, old.sha256, allow_coverage_drop=True) == (1, 1, True)


def test_scu_import_prefers_issn_and_requires_exact_title_when_issn_is_empty(sessions, tmp_path: Path) -> None:
    source = tmp_path / "tiers.csv"
    source.write_text(
        "期刊名称,分区,ISSN\n"
        "Recognized English Journal,A,2330-1635\n"
        "recognized english journal,A,2330-1635\n"
        "Different Journal,C,2330-1635\n"
        "图书馆论坛,B,\n"
        "图书馆论坛扩刊,C,\n",
        encoding="utf-8-sig",
    )
    with sessions.begin() as session:
        assert replace_scu(session, source) == 2
    source.write_text("期刊名称,分区,ISSN\n图书馆论坛,D,\n", encoding="utf-8")
    with pytest.raises(ImportValidationError, match="Invalid title, tier or ISSN"), sessions.begin() as session:
        replace_scu(session, source)
    with sessions() as session:
        rows = session.scalars(select(JournalScuRank).order_by(JournalScuRank.journal_id)).all()
        assert [(row.journal_id, row.tier) for row in rows] == [(1, "A"), (2, "B")]
