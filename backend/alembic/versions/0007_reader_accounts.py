"""Reader accounts and private paper favorites."""

import sqlalchemy as sa

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade():
    existing = set(sa.inspect(op.get_bind()).get_table_names())
    # 0001 creates the current metadata on fresh installations.
    if "readers" not in existing:
        op.create_table(
            "readers",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("email", sa.String(320), nullable=False, unique=True),
            sa.Column("password_hash", sa.String(255), nullable=False),
        )
    if "reader_sessions" not in existing:
        op.create_table(
            "reader_sessions",
            sa.Column("digest", sa.String(64), primary_key=True),
            sa.Column(
                "reader_id",
                sa.String(36),
                sa.ForeignKey("readers.id", ondelete="CASCADE"),
                nullable=False,
                index=True,
            ),
            sa.Column("expires", sa.Integer(), nullable=False, index=True),
        )
    if "email_challenges" not in existing:
        op.create_table(
            "email_challenges",
            sa.Column("email", sa.String(320), primary_key=True),
            sa.Column("purpose", sa.String(12), primary_key=True),
            sa.Column("digest", sa.String(64), nullable=False),
            sa.Column("sent", sa.Integer(), nullable=False),
            sa.Column("expires", sa.Integer(), nullable=False, index=True),
            sa.Column("attempts", sa.Integer(), nullable=False),
            sa.Column("grant_hash", sa.String(64)),
        )
    if "auth_rates" not in existing:
        op.create_table(
            "auth_rates",
            sa.Column("bucket", sa.String(100), primary_key=True),
            sa.Column("expires", sa.Integer(), nullable=False, index=True),
            sa.Column("count", sa.Integer(), nullable=False),
        )
    if "reader_favorites" not in existing:
        op.create_table(
            "reader_favorites",
            sa.Column(
                "reader_id",
                sa.String(36),
                sa.ForeignKey("readers.id", ondelete="CASCADE"),
                primary_key=True,
            ),
            sa.Column(
                "paper_id",
                sa.String(36),
                sa.ForeignKey("papers.id", deferrable=True, initially="DEFERRED"),
                primary_key=True,
            ),
        )


def downgrade():
    for table in (
        "reader_favorites",
        "auth_rates",
        "email_challenges",
        "reader_sessions",
        "readers",
    ):
        op.drop_table(table)
