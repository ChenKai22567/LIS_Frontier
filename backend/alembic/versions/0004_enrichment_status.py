"""Track asynchronous enrichment state.

Revision ID: 0004
Revises: 0003
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _columns() -> set[str]:
    return {column["name"] for column in sa.inspect(op.get_bind()).get_columns("papers")}


def _indexes() -> set[str]:
    return {index["name"] for index in sa.inspect(op.get_bind()).get_indexes("papers")}


def upgrade() -> None:
    if "enrichment_status" not in _columns():
        op.add_column(
            "papers",
            sa.Column("enrichment_status", sa.String(length=24), nullable=False, server_default="pending"),
        )
    if "enriched_at" not in _columns():
        op.add_column("papers", sa.Column("enriched_at", sa.DateTime(timezone=True), nullable=True))
    if "ix_papers_enrichment_status" not in _indexes():
        op.create_index("ix_papers_enrichment_status", "papers", ["enrichment_status"], unique=False)


def downgrade() -> None:
    if "ix_papers_enrichment_status" in _indexes():
        op.drop_index("ix_papers_enrichment_status", table_name="papers")
    columns = _columns()
    if "enriched_at" in columns:
        op.drop_column("papers", "enriched_at")
    if "enrichment_status" in columns:
        op.drop_column("papers", "enrichment_status")
