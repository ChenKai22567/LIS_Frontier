"""在数据库实现之间传输业务数据，并生成一致、可校验的 SQLite 快照。

通用归档采用逐行 JSON + gzip，便于从 SQLite 迁移到 PostgreSQL；SQLite 快照则使用原生
backup API，面向同构备份和快速恢复。两条路径用途不同，均在交付前校验完整性。
"""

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

# 文件头中的名称和版本用于拒绝未知格式；显式版本比“尽量解析”更安全，因为数据库恢复
# 一旦误读字段，可能直到上线后才发现静默数据损坏。
FORMAT_NAME = "lis-frontier-transfer"
FORMAT_VERSION = 1
# 表顺序遵循父表到子表，导入时可满足外键；清空时反转该顺序，先删依赖记录。
TABLES = (
    Journal.__table__,
    Paper.__table__,
    PaperSource.__table__,
    Translation.__table__,
    IngestionRun.__table__,
)
TABLE_BY_NAME = {table.name: table for table in TABLES}


def _serialize(value: Any) -> Any:
    """把 JSON 不支持的日期类型转换为无时区歧义的 ISO 8601 字符串。"""

    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


def _deserialize_row(table, payload: dict[str, Any]) -> dict[str, Any]:
    """依据目标表列类型还原日期值，并忽略归档中目标模式不存在的字段。"""

    rendered: dict[str, Any] = {}
    for column in table.columns:
        # 按目标表列迭代可防止任意归档键直接进入 INSERT，同时允许未来归档缺少带默认值的列。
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
    """导出可跨数据库导入的 gzip JSONL 归档，并返回各表行数。"""

    path.parent.mkdir(parents=True, exist_ok=True)
    with source_engine.connect() as connection:
        # 先记录期望行数，导入端可在提交前核对，避免截断归档被当作成功备份。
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
                    # 稳定排序让相同数据库生成的归档更易比较，也便于定位首次差异。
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
    """创建事务一致的 SQLite 快照，并可按目标后缀压缩为 gzip。"""

    if source_engine.dialect.name != "sqlite":
        raise RuntimeError("SQLite snapshots require a SQLite source database")
    path.parent.mkdir(parents=True, exist_ok=True)
    # 原生 backup 先写入同目录临时文件；只有校验和压缩都成功后目标文件才可见，避免备份
    # 脚本把半成品误判为可恢复快照。
    descriptor, temporary_name = tempfile.mkstemp(suffix=".db", dir=path.parent)
    os.close(descriptor)
    temporary_path = Path(temporary_name)
    raw_connection = source_engine.raw_connection()
    try:
        destination = sqlite3.connect(temporary_path)
        try:
            # 直接复制主 .db 文件会遗漏 WAL 中尚未检查点的数据；backup API 会在一致视图中
            # 合并主库与 WAL，因此可在在线服务持续写入时安全执行。
            raw_connection.driver_connection.backup(destination)
            result = destination.execute("PRAGMA quick_check").fetchone()
            if not result or result[0] != "ok":
                raise RuntimeError(f"SQLite snapshot integrity check failed: {result}")
        finally:
            destination.close()

        if path.suffix == ".gz":
            # 流式复制限制内存占用，适用于数据量增长后的服务器定时备份。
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
        # 任意异常都关闭源连接并移除临时库，不让失败任务留下可能被人工误用的文件。
        raw_connection.close()
        temporary_path.unlink(missing_ok=True)


def _reset_postgres_sequences(connection) -> None:
    """把 PostgreSQL 自增序列推进到已导入主键之后；其他数据库无需处理。"""

    if connection.dialect.name != "postgresql":
        return
    # 显式导入 id 不会自动更新 sequence；若不修正，下一次新增记录可能撞上已有主键。
    for table_name in ("journals", "paper_sources", "translations"):
        connection.exec_driver_sql(
            "SELECT setval("
            f"pg_get_serial_sequence('{table_name}', 'id'), "
            f"COALESCE((SELECT MAX(id) FROM {table_name}), 1), "
            f"EXISTS(SELECT 1 FROM {table_name}))"
        )


def import_archive(path: Path, *, replace: bool = False, target_engine: Engine = engine) -> dict[str, int]:
    """在单个事务中导入归档，校验格式、目标状态和最终行数。"""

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
            # 期刊种子可能在空库启动时已写入，因此只用文献相关表判断目标是否已有业务数据。
            existing_payload = sum(existing[name] for name in existing if name != "journals")
            if existing_payload and not replace:
                raise RuntimeError(
                    "Target database already contains literature data; create a backup and rerun with --replace"
                )

            # 即使 replace=False 且目标仅有期刊种子，也要清空后按归档恢复，确保期刊主键与
            # 文献外键严格对应；整个操作位于事务内，任何失败都会回滚。
            for table in reversed(TABLES):
                connection.execute(delete(table))

            inserted = {table.name: 0 for table in TABLES}
            batches: dict[str, list[dict[str, Any]]] = {table.name: [] for table in TABLES}

            def flush(table_name: str) -> None:
                """批量写入单表缓存，控制内存并减少数据库往返。"""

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
                # 500 行在 SQL 参数数量、事务吞吐和内存之间取得保守平衡，且不依赖数据库
                # 特有的 COPY 语法，因此 SQLite 与 PostgreSQL 共用同一路径。
                if len(batches[table_name]) >= 500:
                    flush(table_name)

            for table in TABLES:
                flush(table.name)
            _reset_postgres_sequences(connection)

            actual = {
                table.name: int(connection.scalar(select(func.count()).select_from(table)) or 0)
                for table in TABLES
            }
            # 在事务提交前核对文件头声明的数量；压缩流中途截断或缺表时不会留下部分数据。
            if any(actual.get(name) != count for name, count in expected.items()):
                raise RuntimeError(f"Imported row counts do not match archive: expected={expected} actual={actual}")
    return actual


def main() -> None:
    """解析 export、snapshot、import 子命令，并以机器可读 JSON 输出结果。"""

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

    # 每个命令都返回同构的表计数，部署脚本可直接对结果归档或做恢复验收。
    if args.command == "export":
        result = export_archive(args.path)
    elif args.command == "snapshot":
        result = snapshot_sqlite(args.path)
    else:
        result = import_archive(args.path, replace=args.replace)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
