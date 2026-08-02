"""Initial LIS Frontier schema.

Revision ID: 0001
Revises:
"""
from collections.abc import Sequence

from alembic import op

from app.database import Base


revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    Base.metadata.create_all(bind=bind)
    if bind.dialect.name == "postgresql":
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_papers_search_trgm "
            "ON papers USING gin (search_text gin_trgm_ops)"
        )


def downgrade() -> None:
    Base.metadata.drop_all(bind=op.get_bind())
