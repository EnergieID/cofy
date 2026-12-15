"""dispatch state: twins, leases, overrides, decisions, and the per-community role grants

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-14

Expand: new tables, a sequence and role grants only; the running release ignores them all, so this
is safe to apply while services run. The contract phase (dropping anything) belongs to a later
release.

The roles are created without passwords - the deployment sets those. The contract holds even if one
of the two processes is compromised, in two layers: column-level grants keep the API's role from
touching anything but the override's state, and a trigger keeps each role to its own transitions
(the API may only cancel a requested/active override; the dispatcher may only decide a requested
one). Series grants cover the partitioned table and, through default privileges, the partitions
created later at runtime.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import context, op
from sqlalchemy.dialects import postgresql

from cofy.store.identifiers import validate_schema_name

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def schema() -> str:
    # validated even in offline mode, where the raw option would otherwise be rendered into DDL unvalidated
    return validate_schema_name(context.config.get_main_option("cofy.schema") or "public")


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
    # the API reads everything and writes override requests (INSERT) plus the cancellation columns
    op.execute(f'GRANT SELECT ON "{s}"."twins", "{s}"."overrides", "{s}"."decisions", "{s}"."series" TO "{api_role}"')
    op.execute(f'GRANT INSERT ON "{s}"."overrides" TO "{api_role}"')
    op.execute(f'GRANT UPDATE (state, decided_at, decided_reason) ON "{s}"."overrides" TO "{api_role}"')
    # the API process also writes series (forecast ingest, recording)
    op.execute(f'GRANT SELECT, INSERT, UPDATE ON "{s}"."series" TO "{api_role}"')
    # the dispatcher writes twins, leases and decisions, reads overrides and series, and decides overrides
    op.execute(f'GRANT SELECT, INSERT, UPDATE ON "{s}"."twins" TO "{dispatcher_role}"')
    op.execute(f'GRANT SELECT, INSERT ON "{s}"."leases" TO "{dispatcher_role}"')
    op.execute(f'GRANT SELECT, INSERT ON "{s}"."decisions" TO "{dispatcher_role}"')
    op.execute(f'GRANT SELECT ON "{s}"."overrides", "{s}"."series" TO "{dispatcher_role}"')
    op.execute(f'GRANT UPDATE (state, decided_at, decided_reason) ON "{s}"."overrides" TO "{dispatcher_role}"')
    op.execute(f'GRANT USAGE, SELECT ON SEQUENCE "{s}"."lease_seq" TO "{dispatcher_role}"')
    # the trigger that keeps each role to its own override transitions, whatever the grants above
    op.execute(
        f"""
        CREATE OR REPLACE FUNCTION "{s}"."check_override_transition"() RETURNS trigger AS $$
        BEGIN
            IF current_user = '{dispatcher_role}' THEN
                IF OLD.state <> 'requested' OR NEW.state NOT IN ('active', 'rejected') THEN
                    RAISE EXCEPTION 'only the dispatcher may decide a requested override, not % -> %', OLD.state, NEW.state;
                END IF;
            ELSIF current_user = '{api_role}' THEN
                IF OLD.state NOT IN ('requested', 'active') OR NEW.state <> 'cancelled' THEN
                    RAISE EXCEPTION 'only the API may cancel a requested or active override, not % -> %', OLD.state, NEW.state;
                END IF;
            ELSIF (SELECT rolsuper FROM pg_roles WHERE rolname = current_user) THEN
                NULL;  -- the migration/deployment identity may do anything
            ELSE
                RAISE EXCEPTION 'role % may not update overrides', current_user;
            END IF;
            RETURN NEW;
        END $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        f'CREATE TRIGGER "check_override_transition" BEFORE UPDATE ON "{s}"."overrides" '
        f'FOR EACH ROW EXECUTE FUNCTION "{s}"."check_override_transition"()'
    )
    # series is partitioned and partitions are created at runtime, by whichever role writes first:
    # default privileges make the grants propagate to those future partitions
    for creator in (api_role, dispatcher_role):
        op.execute(
            f'ALTER DEFAULT PRIVILEGES FOR ROLE "{creator}" IN SCHEMA "{s}" '
            f'GRANT SELECT, INSERT, UPDATE ON TABLES TO "{api_role}"'
        )
        op.execute(
            f'ALTER DEFAULT PRIVILEGES FOR ROLE "{creator}" IN SCHEMA "{s}" GRANT SELECT ON TABLES TO "{dispatcher_role}"'
        )


def downgrade() -> None:
    s = schema()
    api_role = f"cofy_{s}_api"
    dispatcher_role = f"cofy_{s}_dispatcher"
    op.execute(f'DROP TRIGGER IF EXISTS "check_override_transition" ON "{s}"."overrides"')
    op.execute(f'DROP FUNCTION IF EXISTS "{s}"."check_override_transition"()')
    op.drop_table("decisions", schema=s)
    op.drop_table("overrides", schema=s)
    op.drop_table("leases", schema=s)
    op.drop_table("twins", schema=s)
    op.execute(f'DROP SEQUENCE IF EXISTS "{s}"."lease_seq"')
    op.execute(f'DROP OWNED BY "{api_role}", "{dispatcher_role}"')
    op.execute(f'DROP ROLE IF EXISTS "{api_role}"')
    op.execute(f'DROP ROLE IF EXISTS "{dispatcher_role}"')
