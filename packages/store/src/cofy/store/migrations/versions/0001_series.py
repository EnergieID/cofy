"""series: any source's output, wide, with issue time

Revision ID: 0001
Revises:
Create Date: 2026-12-08

Expand: a new table; the running release ignores it, so this is safe to apply while services run.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import context, op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def schema() -> str:
    return context.config.get_main_option("cofy.schema") or "public"


def upgrade() -> None:
    op.create_table(
        "series",
        sa.Column("series_id", sa.Text(), primary_key=True),
        sa.Column("timestamp", sa.DateTime(timezone=True), primary_key=True),
        sa.Column("issued_at", sa.DateTime(timezone=True), primary_key=True),
        sa.Column("columns", postgresql.JSONB(), nullable=False),
        schema=schema(),
        postgresql_partition_by="RANGE (timestamp)",
    )


def downgrade() -> None:
    op.drop_table("series", schema=schema())
