"""Record incomplete papers requeued by each ingestion run.

Revision ID: 0005
Revises: 0004
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _columns() -> set[str]:
    return {column["name"] for column in sa.inspect(op.get_bind()).get_columns("ingestion_runs")}


def upgrade() -> None:
    if "requeued_for_enrichment" not in _columns():
        op.add_column(
            "ingestion_runs",
            sa.Column("requeued_for_enrichment", sa.Integer(), nullable=False, server_default="0"),
        )


def downgrade() -> None:
    if "requeued_for_enrichment" in _columns():
        op.drop_column("ingestion_runs", "requeued_for_enrichment")
