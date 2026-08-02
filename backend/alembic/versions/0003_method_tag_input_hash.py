"""Add input hash for network-method assessment cache.

Revision ID: 0003
Revises: 0002
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _columns() -> set[str]:
    return {column["name"] for column in sa.inspect(op.get_bind()).get_columns("papers")}


def _indexes() -> set[str]:
    return {index["name"] for index in sa.inspect(op.get_bind()).get_indexes("papers")}


def upgrade() -> None:
    if "method_tag_input_hash" not in _columns():
        op.add_column(
            "papers",
            sa.Column(
                "method_tag_input_hash",
                sa.String(length=64),
                nullable=False,
                server_default="",
            ),
        )
    if "ix_papers_method_tag_input_hash" not in _indexes():
        op.create_index(
            "ix_papers_method_tag_input_hash",
            "papers",
            ["method_tag_input_hash"],
            unique=False,
        )


def downgrade() -> None:
    if "ix_papers_method_tag_input_hash" in _indexes():
        op.drop_index("ix_papers_method_tag_input_hash", table_name="papers")
    if "method_tag_input_hash" in _columns():
        op.drop_column("papers", "method_tag_input_hash")
