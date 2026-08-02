"""Add network-analysis method tags.

Revision ID: 0002
Revises: 0001
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _has_column(name: str) -> bool:
    inspector = sa.inspect(op.get_bind())
    return name in {column["name"] for column in inspector.get_columns("papers")}


def _has_index(name: str) -> bool:
    inspector = sa.inspect(op.get_bind())
    return name in {index["name"] for index in inspector.get_indexes("papers")}


def upgrade() -> None:
    if not _has_column("method_tags"):
        op.add_column(
            "papers",
            sa.Column("method_tags", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        )
    additions = [
        sa.Column("method_tag_status", sa.String(length=24), nullable=False, server_default="not-applicable"),
        sa.Column("method_tag_confidence", sa.Float(), nullable=False, server_default="0"),
        sa.Column("method_tag_reasons", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("method_tag_source", sa.String(length=32), nullable=False, server_default=""),
        sa.Column("method_tag_model", sa.String(length=80), nullable=False, server_default=""),
        sa.Column("method_tag_input_hash", sa.String(length=64), nullable=False, server_default=""),
    ]
    for column in additions:
        if not _has_column(column.name):
            op.add_column("papers", column)
    if not _has_index("ix_papers_method_tag_status"):
        op.create_index("ix_papers_method_tag_status", "papers", ["method_tag_status"], unique=False)
    if not _has_index("ix_papers_method_tag_input_hash"):
        op.create_index("ix_papers_method_tag_input_hash", "papers", ["method_tag_input_hash"], unique=False)


def downgrade() -> None:
    if _has_index("ix_papers_method_tag_status"):
        op.drop_index("ix_papers_method_tag_status", table_name="papers")
    if _has_index("ix_papers_method_tag_input_hash"):
        op.drop_index("ix_papers_method_tag_input_hash", table_name="papers")
    for name in (
        "method_tag_input_hash",
        "method_tag_model",
        "method_tag_source",
        "method_tag_reasons",
        "method_tag_confidence",
        "method_tag_status",
        "method_tags",
    ):
        if _has_column(name):
            op.drop_column("papers", name)
