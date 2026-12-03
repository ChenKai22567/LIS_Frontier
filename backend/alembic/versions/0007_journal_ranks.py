"""添加期刊 JCR 和川大社科分区。

Revision ID: 0007_journal_ranks
Revises: 0006
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0007_journal_ranks"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """兼容开发环境已由 ORM 创建表的情形。"""
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("journal_jcr_ranks"):
        op.create_table(
            "journal_jcr_ranks",
            sa.Column("journal_id", sa.Integer(), sa.ForeignKey("journals.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("category", sa.String(255), primary_key=True),
            sa.Column("quartile", sa.Integer(), nullable=False),
            sa.CheckConstraint("quartile BETWEEN 1 AND 4", name="ck_journal_jcr_quartile"),
        )
    if not inspector.has_table("journal_scu_ranks"):
        op.create_table(
            "journal_scu_ranks",
            sa.Column("journal_id", sa.Integer(), sa.ForeignKey("journals.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("tier", sa.String(1), nullable=False),
            sa.CheckConstraint("tier IN ('A', 'B', 'C')", name="ck_journal_scu_tier"),
        )
    if not inspector.has_table("journal_jcr_snapshot"):
        op.create_table(
            "journal_jcr_snapshot",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("data_year", sa.Integer(), nullable=False),
            sa.Column("edition_year", sa.Integer(), nullable=False),
            sa.Column("release_month", sa.Integer(), nullable=False),
            sa.Column("source_url", sa.Text(), nullable=False),
            sa.Column("sha256", sa.String(64), nullable=False),
            sa.Column("imported_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("id = 1", name="ck_journal_jcr_snapshot_singleton"),
            sa.CheckConstraint("data_year = edition_year - 1", name="ck_journal_jcr_snapshot_year"),
            sa.CheckConstraint("release_month BETWEEN 1 AND 12", name="ck_journal_jcr_snapshot_month"),
        )
    if "ix_papers_journal_id" not in {index["name"] for index in inspector.get_indexes("papers")}:
        op.create_index("ix_papers_journal_id", "papers", ["journal_id"])


def downgrade() -> None:
    op.drop_index("ix_papers_journal_id", table_name="papers")
    op.drop_table("journal_jcr_snapshot")
    op.drop_table("journal_scu_ranks")
    op.drop_table("journal_jcr_ranks")
