"""Validate and refresh the journal-level ranking snapshots used by the paper API."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import re
import sys
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx
from pypdf import PdfReader
from pypdf.errors import PdfReadError
from sqlalchemy import delete, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import Journal, JournalJcrRank, JournalJcrSnapshot, JournalScuRank, utcnow
from app.services.normalization import strip_markup

JCR_INDEX_URL = "https://uefiscdi.gov.ro/scientometrie-reviste-0"
MAX_PDF_BYTES = 20 * 1024 * 1024
MONTHS = {
    name: month
    for month, name in enumerate(
        "ianuarie februarie martie aprilie mai iunie iulie august septembrie octombrie noiembrie decembrie".split(),
        start=1,
    )
}
MONTH_PATTERN = "|".join(MONTHS)
LINK_PATTERN = re.compile(
    r"""<a\b[^>]*\bhref\s*=\s*(["'])(?P<href>[^"']+)\1[^>]*>(?P<label>.*?)</a\s*>(?P<context>[^<]*)""",
    re.IGNORECASE | re.DOTALL,
)
LISTING_VERSION = re.compile(
    rf"\bJCR\s+(20\d{{2}})\s*,\s*edi[țţt]ia\s+(?:\d{{1,2}}\s+)?({MONTH_PATTERN})\s+(20\d{{2}})\b",
    re.IGNORECASE,
)
PDF_TITLE_VERSION = re.compile(
    rf"\bJCR[\s._-]+(20\d{{2}})[\s._-]+({MONTH_PATTERN})[\s._-]*(20\d{{2}})\b",
    re.IGNORECASE,
)
ISSN_FIELD = r"(?:[0-9]{4}-[0-9]{3}[0-9Xx]|N/A)"
EDITION_FIELD = r"(?:SCIE|SSCI|AHCI|ESCI)"
QUARTILE_FIELD = r"(?:Q[1-4]|N/A)"
RANK_FIELDS = rf"{EDITION_FIELD}(?:\s*,\s*{EDITION_FIELD})*\s+({QUARTILE_FIELD})\s+{QUARTILE_FIELD}(?=\s|$)"
PDF_RANK_FIELDS = re.compile(rf"(?<!\S){RANK_FIELDS}")
PDF_RANK = re.compile(
    rf"(?<!\S)({ISSN_FIELD})\s+({ISSN_FIELD})\s+(?!{ISSN_FIELD}\s)"
    rf"((?:(?!{ISSN_FIELD}\s+{ISSN_FIELD}).){{1,255}}?)\s+{RANK_FIELDS}",
    re.DOTALL,
)
PDF_HEADER = "Journal name ISSN eISSN Category Edition JIF Quartile AIS Quartile"
PDF_FOOTER = re.compile(r"\b(\d+)\s+din\s+(\d+)\s*$")


class ImportValidationError(ValueError):
    """The input cannot safely replace the active rankings."""


@dataclass(frozen=True, order=True)
class JcrVersion:
    data_year: int
    edition_year: int
    release_month: int

    @classmethod
    def from_match(cls, match: re.Match[str]) -> JcrVersion:
        data_year, month, edition_year = match.groups()
        version = cls(int(data_year), int(edition_year), MONTHS[month.lower()])
        if version.data_year != version.edition_year - 1:
            raise ImportValidationError("JCR data year and release year are inconsistent")
        return version


@dataclass(frozen=True)
class JcrSource:
    version: JcrVersion
    url: str


@dataclass(frozen=True)
class JcrReport:
    source: JcrSource
    sha256: str
    ranks_by_issn: dict[str, dict[str, int]]


def discover_jcr_source(html: str) -> JcrSource:
    """Read version and link from the same JIF table reference on the publisher's index."""
    sources: list[JcrSource] = []
    for link in LINK_PATTERN.finditer(html):
        if strip_markup(link["label"]).casefold() != "cuartilele":
            continue
        description = strip_markup(link["context"])
        version = LISTING_VERSION.search(description)
        if "JIF Quartile" not in description or version is None:
            continue
        url = urljoin(JCR_INDEX_URL, link["href"])
        target = urlsplit(url)
        if target.scheme != "https" or target.netloc != "uefiscdi.gov.ro" or not re.fullmatch(
            r"/resource-[\w.-]+\.pdf", target.path
        ) or target.query or target.fragment:
            raise ImportValidationError("Unexpected JCR PDF link")
        sources.append(JcrSource(JcrVersion.from_match(version), url))
    if not sources:
        raise ImportValidationError("No versioned JIF quartile table found on the index")
    newest = max(source.version for source in sources)
    candidates = {source for source in sources if source.version == newest}
    if len(candidates) != 1:
        raise ImportValidationError("More than one JCR PDF found for the latest version")
    return candidates.pop()


def _download(client: httpx.Client, url: str, limit: int) -> bytes:
    data = bytearray()
    with client.stream("GET", url) as response:
        response.raise_for_status()
        for chunk in response.iter_bytes():
            data.extend(chunk)
            if len(data) > limit:
                raise ImportValidationError("JCR source exceeds the allowed download size")
    return bytes(data)


def parse_jcr_report(content: bytes, source: JcrSource | None = None) -> JcrReport:
    if not content.startswith(b"%PDF-") or len(content) > MAX_PDF_BYTES:
        raise ImportValidationError("Expected a JCR PDF within the allowed input size")
    reader = PdfReader(io.BytesIO(content))
    metadata_title = reader.metadata.title if reader.metadata else None
    version_match = PDF_TITLE_VERSION.search(metadata_title or "")
    if version_match is None:
        raise ImportValidationError("JCR PDF lacks a supported versioned report title")
    version = JcrVersion.from_match(version_match)
    if source is not None and source.version != version:
        raise ImportValidationError("JCR PDF version differs from the index")
    source = source or JcrSource(version, JCR_INDEX_URL)

    ranks: dict[str, dict[str, int]] = defaultdict(dict)
    category_names: set[str] = set()
    row_count = 0
    for number, page in enumerate(reader.pages, start=1):
        page_text = page.extract_text()
        footer = PDF_FOOTER.search(page_text)
        matches = list(PDF_RANK.finditer(page_text))
        if (
            PDF_HEADER not in " ".join(page_text.split())
            or not footer
            or (int(footer[1]), int(footer[2])) != (number, len(reader.pages))
            or not matches
            or len(matches) != len(PDF_RANK_FIELDS.findall(page_text))
        ):
            raise ImportValidationError(f"Unrecognized or missing JCR data on page {number}")
        row_count += len(matches)
        for print_issn, online_issn, category, quartile in (match.groups() for match in matches):
            category = " ".join(category.split())
            category_names.add(category)
            if quartile == "N/A":
                continue
            rank = int(quartile[1:])
            for value in {print_issn, online_issn} - {"N/A"}:
                value = value.upper()
                if ranks[value].setdefault(category, rank) != rank:
                    raise ImportValidationError(f"Conflicting JIF quartiles for ISSN {value} in {category}")
    # A valid publication is the full report, not a subset with the same PDF header.
    if row_count < 20_000 or not 200 <= len(category_names) <= 400 or len(ranks) < 15_000:
        raise ImportValidationError("JCR PDF does not contain the expected full report")
    return JcrReport(source, hashlib.sha256(content).hexdigest(), dict(ranks))


def _title(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _issn(value: str) -> str:
    return unicodedata.normalize("NFKC", value).strip().upper()


def _valid_issn(value: str) -> bool:
    if re.fullmatch(r"\d{4}-\d{3}[\dX]", value, flags=re.ASCII) is None:
        return False
    digits = [10 if char == "X" else int(char) for char in value.replace("-", "")]
    return sum(digit * weight for digit, weight in zip(digits, range(8, 0, -1), strict=True)) % 11 == 0


def scu_matches(source: Path, journals: list[Journal]) -> dict[int, str]:
    by_issn: dict[str, set[tuple[str, str]]] = defaultdict(set)
    by_title: dict[str, set[str]] = defaultdict(set)
    with source.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file, strict=True)
        if reader.fieldnames is None or not {"分区", "期刊名称", "ISSN"}.issubset(reader.fieldnames):
            raise ImportValidationError("SCU CSV is missing 分区, 期刊名称 or ISSN")
        for row in reader:
            if None in row or None in row.values():
                raise ImportValidationError(f"Invalid SCU CSV row {reader.line_num}")
            name = _title(row["期刊名称"])
            tier = unicodedata.normalize("NFKC", row["分区"]).strip().upper()
            issn = _issn(row["ISSN"])
            if not name or tier not in {"A", "B", "C"} or (issn and not _valid_issn(issn)):
                raise ImportValidationError(f"Invalid title, tier or ISSN on SCU CSV row {reader.line_num}")
            if issn:
                by_issn[issn].add((name, tier))
            else:
                by_title[name].add(tier)

    result: dict[int, str] = {}
    for journal in journals:
        name = _title(journal.name)
        candidates = by_issn.get(_issn(journal.issn), set())
        if len(candidates) == 1:
            _, tier = next(iter(candidates))
            result[journal.id] = tier
            continue
        tiers = {tier for title, tier in candidates if title == name} if candidates else by_title.get(name, set())
        if len(tiers) > 1 or (candidates and not tiers):
            raise ImportValidationError(f"Ambiguous SCU title or ISSN for {journal.name}")
        if tiers:
            result[journal.id] = next(iter(tiers))
    if not result:
        raise ImportValidationError("SCU CSV matched no configured journals")
    return result


def _lock_snapshot_write(session: Session, table: str) -> None:
    # Serialize writers before they read the active snapshot, including the initial empty state.
    dialect = session.get_bind().dialect.name
    if dialect == "sqlite":
        session.connection().exec_driver_sql("BEGIN IMMEDIATE")
    elif dialect == "postgresql":
        session.connection().exec_driver_sql(f"LOCK TABLE {table} IN SHARE ROW EXCLUSIVE MODE")


def replace_jcr(
    session: Session,
    report: JcrReport,
    expected_sha256: str | None,
    *,
    dry_run: bool = False,
    allow_coverage_drop: bool = False,
) -> tuple[int, int, bool]:
    if not dry_run:
        _lock_snapshot_write(session, JournalJcrSnapshot.__tablename__)
    version = report.source.version
    current = session.get(JournalJcrSnapshot, 1)
    if current is not None:
        previous = JcrVersion(current.data_year, current.edition_year, current.release_month)
        if version < previous:
            raise ImportValidationError("JCR report is older than the active snapshot")
        if version == previous and current.sha256 not in {report.sha256, expected_sha256}:
            raise ImportValidationError("JCR snapshot changed while refreshing; retry against the current snapshot")

    journals = session.scalars(select(Journal)).all()
    rows = {
        (journal.id, category): quartile
        for journal in journals
        for category, quartile in report.ranks_by_issn.get(_issn(journal.issn), {}).items()
    }
    if not rows:
        raise ImportValidationError("JCR PDF matched no configured journals with a JIF quartile")
    previous_ranks = {
        (row.journal_id, row.category): row.quartile for row in session.scalars(select(JournalJcrRank))
    }
    matched_ids = {journal_id for journal_id, _ in rows}
    previously_matched = {journal_id for journal_id, _ in previous_ranks} & {journal.id for journal in journals}
    retained = len(previously_matched & matched_ids)
    if retained * 2 < len(previously_matched) and not allow_coverage_drop:
        raise ImportValidationError(
            f"JCR report retained only {retained} of {len(previously_matched)} previously matched journals"
        )
    changed = current is None or current.sha256 != report.sha256 or previous_ranks != rows
    if not dry_run and changed:
        session.execute(delete(JournalJcrRank))
        session.add_all(
            JournalJcrRank(journal_id=journal_id, category=category, quartile=quartile)
            for (journal_id, category), quartile in rows.items()
        )
        session.merge(JournalJcrSnapshot(
            id=1,
            data_year=version.data_year,
            edition_year=version.edition_year,
            release_month=version.release_month,
            source_url=report.source.url,
            sha256=report.sha256,
            imported_at=utcnow(),
        ))
    return len(matched_ids), len(rows), changed


def replace_scu(session: Session, source: Path, *, dry_run: bool = False) -> int:
    if not dry_run:
        _lock_snapshot_write(session, JournalScuRank.__tablename__)
    rows = scu_matches(source, list(session.scalars(select(Journal))))
    previous = {row.journal_id: row.tier for row in session.scalars(select(JournalScuRank))}
    if not dry_run and rows != previous:
        session.execute(delete(JournalScuRank))
        session.add_all(JournalScuRank(journal_id=journal_id, tier=tier) for journal_id, tier in rows.items())
    return len(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    refresh = commands.add_parser("refresh-jcr", help="Refresh the JIF quartile snapshot")
    refresh.add_argument("--pdf", type=Path, help="Read a locally saved copy of the same versioned source PDF")
    refresh.add_argument("--dry-run", action="store_true")
    refresh.add_argument(
        "--allow-coverage-drop", action="store_true",
        help="Accept a reviewed report that loses more than half of previously matched journals",
    )
    scu = commands.add_parser("import-scu", help="Import the Sichuan University social sciences journal tiers")
    scu.add_argument("--csv", type=Path, required=True)
    scu.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    try:
        if args.action == "refresh-jcr":
            with SessionLocal() as session:
                current = session.get(JournalJcrSnapshot, 1)
                expected_sha256 = current.sha256 if current else None
            if args.pdf is not None:
                with args.pdf.open("rb") as file:
                    report = parse_jcr_report(file.read(MAX_PDF_BYTES + 1))
            else:
                with httpx.Client(timeout=60, headers={"User-Agent": "LIS-Frontier/journal-rankings"}) as client:
                    index = _download(client, JCR_INDEX_URL, 4 * 1024 * 1024).decode("utf-8")
                    source = discover_jcr_source(index)
                    report = parse_jcr_report(_download(client, source.url, MAX_PDF_BYTES), source)
            with SessionLocal.begin() as session:
                journals, ranks, changed = replace_jcr(
                    session, report, expected_sha256,
                    dry_run=args.dry_run, allow_coverage_drop=args.allow_coverage_drop,
                )
            version = report.source.version
            result = "validated" if args.dry_run else "updated" if changed else "unchanged"
            print(f"JCR {result}: {version.edition_year}-{version.release_month:02d} ({version.data_year} data), "
                  f"{journals} journals, {ranks} subject ranks, SHA-256 {report.sha256}")
        else:
            with SessionLocal.begin() as session:
                count = replace_scu(session, args.csv, dry_run=args.dry_run)
            print(f"SCU {'validated' if args.dry_run else 'imported'}: {count} journals")
    except (OSError, ValueError, PdfReadError, httpx.HTTPError, SQLAlchemyError, csv.Error) as error:
        print(f"Journal rankings import failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
