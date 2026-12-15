"""dispatch state: twins, leases, overrides, decisions, and the per-community role grants

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-14

Expand: new tables, a sequence and role grants only; the running release ignores them all, so this
is safe to apply while services run. The contract phase (dropping anything) belongs to a later
release. The roles are created without passwords - the deployment sets those - and get table-level
grants only: the community API's role writes override requests and reads twins and decisions, the
dispatcher's role writes twins, leases and decisions and decides overrides. The contract holds even
if one of the two processes is compromised.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import context, op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def schema() -> str:
    return context.config.get_main_option("cofy.schema") or "public"


def upgrade() -> None:
    s = schema()
    op.create_table(
        "twins",
        sa.Column("asset_id", sa.Text(), primary_key=True),
        sa.Column("desired", postgresql.JSONB()),
        sa.Column("desired_layer", sa.Text()),
        sa.Column("desired_reason", sa.Text()),
        sa.Column("desired_at", sa.DateTime(timezone=True)),
        sa.Column("reported", postgresql.JSONB()),
        sa.Column("reported_at", sa.DateTime(timezone=True)),
        sa.Column("online", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("verdict", sa.Text()),
        sa.Column("lease_seq", sa.BigInteger()),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
        schema=s,
    )
    op.create_table(
        "leases",
        sa.Column("asset_id", sa.Text(), primary_key=True),
        sa.Column("seq", sa.BigInteger(), primary_key=True),
        sa.Column("target", postgresql.JSONB(), nullable=False),
        sa.Column("until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False, server_default=""),
        schema=s,
    )
    op.create_table(
        "overrides",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("scope", postgresql.JSONB(), nullable=False),
        sa.Column("layer", sa.Text(), nullable=False),
        sa.Column("target", postgresql.JSONB()),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("requested_by", sa.Text()),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column("decided_reason", sa.Text()),
        schema=s,
    )
    op.create_table(
        "decisions",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("group", sa.Text(), nullable=False),
        sa.Column("inputs", postgresql.JSONB(), nullable=False),
        sa.Column("outputs", postgresql.JSONB(), nullable=False),
        sa.Column("version", sa.Text(), nullable=False),
        schema=s,
    )
    # the lease fence: one sequence per community schema, allocated by the store, monotonic
    op.execute(f'CREATE SEQUENCE IF NOT EXISTS "{s}"."lease_seq" START 1')
    api_role = f"cofy_{s}_api"
    dispatcher_role = f"cofy_{s}_dispatcher"
    op.execute(
        f"""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{api_role}') THEN
                CREATE ROLE "{api_role}" LOGIN;
            END IF;
            IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{dispatcher_role}') THEN
                CREATE ROLE "{dispatcher_role}" LOGIN;
            END IF;
        END $$;
        """
    )
    op.execute(f'GRANT USAGE ON SCHEMA "{s}" TO "{api_role}", "{dispatcher_role}"')
    op.execute(f'GRANT SELECT ON "{s}"."twins", "{s}"."overrides", "{s}"."decisions", "{s}"."series" TO "{api_role}"')
    op.execute(f'GRANT INSERT, UPDATE ON "{s}"."overrides" TO "{api_role}"')
    op.execute(f'GRANT SELECT, INSERT, UPDATE ON "{s}"."twins" TO "{dispatcher_role}"')
    op.execute(f'GRANT SELECT, INSERT ON "{s}"."leases" TO "{dispatcher_role}"')
    op.execute(f'GRANT SELECT, INSERT ON "{s}"."decisions" TO "{dispatcher_role}"')
    op.execute(f'GRANT SELECT, UPDATE ON "{s}"."overrides" TO "{dispatcher_role}"')
    op.execute(f'GRANT SELECT, INSERT ON "{s}"."series" TO "{dispatcher_role}"')
    op.execute(f'GRANT USAGE, SELECT ON SEQUENCE "{s}"."lease_seq" TO "{dispatcher_role}"')


def downgrade() -> None:
    s = schema()
    op.drop_table("decisions", schema=s)
    op.drop_table("overrides", schema=s)
    op.drop_table("leases", schema=s)
    op.drop_table("twins", schema=s)
    op.execute(f'DROP SEQUENCE IF EXISTS "{s}"."lease_seq"')
