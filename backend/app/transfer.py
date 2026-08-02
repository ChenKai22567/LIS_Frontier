from __future__ import annotations

import argparse
import gzip
import json
import os
import shutil
import sqlite3
import tempfile
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import Date, DateTime, Engine, delete, func, select

from app.database import engine
from app.models import IngestionRun, Journal, Paper, PaperSource, Translation

FORMAT_NAME = "lis-frontier-transfer"
FORMAT_VERSION = 1
TABLES = (
    Journal.__table__,
    Paper.__table__,
    PaperSource.__table__,
    Translation.__table__,
    IngestionRun.__table__,
)
TABLE_BY_NAME = {table.name: table for table in TABLES}


def _serialize(value: Any) -> Any:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


def _deserialize_row(table, payload: dict[str, Any]) -> dict[str, Any]:
    rendered: dict[str, Any] = {}
    for column in table.columns:
        if column.name not in payload:
            continue
        value = payload[column.name]
        if value is not None and isinstance(column.type, DateTime):
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        elif value is not None and isinstance(column.type, Date):
            value = date.fromisoformat(value)
        rendered[column.name] = value
    return rendered


def export_archive(path: Path, source_engine: Engine = engine) -> dict[str, int]:
    path.parent.mkdir(parents=True, exist_ok=True)
    with source_engine.connect() as connection:
        counts = {
            table.name: int(connection.scalar(select(func.count()).select_from(table)) or 0)
            for table in TABLES
        }
        with gzip.open(path, "wt", encoding="utf-8", newline="\n", compresslevel=6) as stream:
            stream.write(
                json.dumps(
                    {
                        "format": FORMAT_NAME,
                        "version": FORMAT_VERSION,
                        "exported_at": datetime.now(UTC).isoformat(),
                        "counts": counts,
                    },
                    ensure_ascii=False,
                    separators=(",", ":"),
                )
                + "\n"
            )
            for table in TABLES:
                primary_keys = list(table.primary_key.columns)
                statement = select(table)
                if primary_keys:
                    statement = statement.order_by(*primary_keys)
                for row in connection.execute(statement).mappings():
                    stream.write(
                        json.dumps(
                            {
                                "table": table.name,
                                "data": {key: _serialize(value) for key, value in row.items()},
                            },
                            ensure_ascii=False,
                            separators=(",", ":"),
                        )
                        + "\n"
                    )
    return counts


def snapshot_sqlite(path: Path, source_engine: Engine = engine) -> dict[str, int]:
    """Create a transactionally consistent SQLite snapshot, optionally gzip-compressed."""
    if source_engine.dialect.name != "sqlite":
        raise RuntimeError("SQLite snapshots require a SQLite source database")
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(suffix=".db", dir=path.parent)
    os.close(descriptor)
    temporary_path = Path(temporary_name)
    raw_connection = source_engine.raw_connection()
    try:
        destination = sqlite3.connect(temporary_path)
        try:
            raw_connection.driver_connection.backup(destination)
            result = destination.execute("PRAGMA quick_check").fetchone()
            if not result or result[0] != "ok":
                raise RuntimeError(f"SQLite snapshot integrity check failed: {result}")
        finally:
            destination.close()

        if path.suffix == ".gz":
            with temporary_path.open("rb") as source, gzip.open(path, "wb", compresslevel=6) as target:
                shutil.copyfileobj(source, target, length=1024 * 1024)
        else:
            os.replace(temporary_path, path)
        with source_engine.connect() as connection:
            return {
                table.name: int(connection.scalar(select(func.count()).select_from(table)) or 0)
                for table in TABLES
            }
    finally:
        raw_connection.close()
        temporary_path.unlink(missing_ok=True)


def _reset_postgres_sequences(connection) -> None:
    if connection.dialect.name != "postgresql":
        return
    for table_name in ("journals", "paper_sources", "translations"):
        connection.exec_driver_sql(
            "SELECT setval("
            f"pg_get_serial_sequence('{table_name}', 'id'), "
            f"COALESCE((SELECT MAX(id) FROM {table_name}), 1), "
            f"EXISTS(SELECT 1 FROM {table_name}))"
        )


def import_archive(path: Path, *, replace: bool = False, target_engine: Engine = engine) -> dict[str, int]:
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        first_line = stream.readline()
        if not first_line:
            raise ValueError("Transfer archive is empty")
        metadata = json.loads(first_line)
        if metadata.get("format") != FORMAT_NAME or metadata.get("version") != FORMAT_VERSION:
            raise ValueError("Unsupported transfer archive format")
        expected = {str(key): int(value) for key, value in (metadata.get("counts") or {}).items()}

        with target_engine.begin() as connection:
            existing = {
                table.name: int(connection.scalar(select(func.count()).select_from(table)) or 0)
                for table in TABLES
            }
            existing_payload = sum(existing[name] for name in existing if name != "journals")
            if existing_payload and not replace:
                raise RuntimeError(
                    "Target database already contains literature data; create a backup and rerun with --replace"
                )

            for table in reversed(TABLES):
                connection.execute(delete(table))

            inserted = {table.name: 0 for table in TABLES}
            batches: dict[str, list[dict[str, Any]]] = {table.name: [] for table in TABLES}

            def flush(table_name: str) -> None:
                rows = batches[table_name]
                if not rows:
                    return
                connection.execute(TABLE_BY_NAME[table_name].insert(), rows)
                inserted[table_name] += len(rows)
                rows.clear()

            for line_number, line in enumerate(stream, start=2):
                if not line.strip():
                    continue
                item = json.loads(line)
                table_name = item.get("table")
                table = TABLE_BY_NAME.get(table_name)
                if table is None:
                    raise ValueError(f"Unknown table at line {line_number}: {table_name}")
                batches[table_name].append(_deserialize_row(table, item.get("data") or {}))
                if len(batches[table_name]) >= 500:
                    flush(table_name)

            for table in TABLES:
                flush(table.name)
            _reset_postgres_sequences(connection)

            actual = {
                table.name: int(connection.scalar(select(func.count()).select_from(table)) or 0)
                for table in TABLES
            }
            if any(actual.get(name) != count for name, count in expected.items()):
                raise RuntimeError(f"Imported row counts do not match archive: expected={expected} actual={actual}")
    return actual


def main() -> None:
    parser = argparse.ArgumentParser(description="Export or import a LIS Frontier database transfer archive")
    commands = parser.add_subparsers(dest="command", required=True)
    export_parser = commands.add_parser("export", help="Export the configured database")
    export_parser.add_argument("path", type=Path)
    snapshot_parser = commands.add_parser("snapshot", help="Create a consistent SQLite .db or .db.gz snapshot")
    snapshot_parser.add_argument("path", type=Path)
    import_parser = commands.add_parser("import", help="Import into the configured database")
    import_parser.add_argument("path", type=Path)
    import_parser.add_argument("--replace", action="store_true", help="Replace existing literature data")
    args = parser.parse_args()

    if args.command == "export":
        result = export_archive(args.path)
    elif args.command == "snapshot":
        result = snapshot_sqlite(args.path)
    else:
        result = import_archive(args.path, replace=args.replace)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
