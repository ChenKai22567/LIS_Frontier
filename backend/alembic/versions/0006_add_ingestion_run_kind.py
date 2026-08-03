"""区分定时、手工与回溯采集批次。

Revision ID: 0006
Revises: 0005

历史批次无法可靠反推出触发方式，因此统一标记为 legacy。API 只在尚无新式自动
批次时回退读取 legacy，保证升级当天仍能显示最近一次已知采集时间。
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _columns() -> set[str]:
    """读取真实表结构，使重复部署迁移时仍保持幂等。"""
    return {column["name"] for column in sa.inspect(op.get_bind()).get_columns("ingestion_runs")}


def upgrade() -> None:
    """为既有记录写入 legacy，并为查询自动批次建立索引。"""
    if "run_kind" not in _columns():
        op.add_column(
            "ingestion_runs",
            sa.Column("run_kind", sa.String(length=24), nullable=False, server_default="legacy"),
        )
        op.create_index("ix_ingestion_runs_run_kind", "ingestion_runs", ["run_kind"])


def downgrade() -> None:
    """按索引后字段的顺序回滚，兼容 PostgreSQL 与 SQLite 批处理。"""
    if "run_kind" in _columns():
        op.drop_index("ix_ingestion_runs_run_kind", table_name="ingestion_runs")
        op.drop_column("ingestion_runs", "run_kind")
