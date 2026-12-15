import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP


def series_table(schema: str) -> sa.Table:
    """The `series` table: any source's output, wide, with issue time.

    One row per timestamp: its columns as JSON, and the moment the values were issued - two
    rows for the same timestamp issued at different times are both kept, so a decision can be
    replayed with what was known then. Partitioned by month on `timestamp`, so retention is
    dropping whole partitions; the partitions themselves the repository creates on demand.
    """
    return sa.Table(
        "series",
        sa.MetaData(),
        sa.Column("series_id", sa.Text, primary_key=True),
        sa.Column("timestamp", TIMESTAMP(timezone=True), primary_key=True),
        sa.Column("issued_at", TIMESTAMP(timezone=True), primary_key=True),
        sa.Column("columns", JSONB, nullable=False),
        schema=schema,
        postgresql_partition_by="RANGE (timestamp)",
    )


def twins_table(schema: str) -> sa.Table:
    """The `twins` table: one row per asset, upserted by the dispatcher, read by the API."""
    return sa.Table(
        "twins",
        sa.MetaData(),
        sa.Column("asset_id", sa.Text, primary_key=True),
        sa.Column("desired", JSONB),
        sa.Column("desired_layer", sa.Text),
        sa.Column("desired_reason", sa.Text),
        sa.Column("desired_at", TIMESTAMP(timezone=True)),
        sa.Column("reported", JSONB),
        sa.Column("reported_at", TIMESTAMP(timezone=True)),
        sa.Column("online", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("verdict", sa.Text),
        sa.Column("lease_seq", sa.BigInteger),
        sa.Column("lease_until", TIMESTAMP(timezone=True)),
        schema=schema,
    )


def leases_table(schema: str) -> sa.Table:
    """The `leases` table: append-only command history; `seq` comes from the schema's sequence."""
    return sa.Table(
        "leases",
        sa.MetaData(),
        sa.Column("asset_id", sa.Text, primary_key=True),
        sa.Column("seq", sa.BigInteger, primary_key=True),
        sa.Column("target", JSONB, nullable=False),
        sa.Column("until", TIMESTAMP(timezone=True), nullable=False),
        sa.Column("issued_at", TIMESTAMP(timezone=True), nullable=False),
        sa.Column("reason", sa.Text, nullable=False, server_default=""),
        schema=schema,
    )


def overrides_table(schema: str) -> sa.Table:
    """The `overrides` table: requested by the API, decided (active/rejected) by the dispatcher."""
    return sa.Table(
        "overrides",
        sa.MetaData(),
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("scope", JSONB, nullable=False),
        sa.Column("layer", sa.Text, nullable=False),
        sa.Column("target", JSONB),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("state", sa.Text, nullable=False),
        sa.Column("requested_by", sa.Text),
        sa.Column("requested_at", TIMESTAMP(timezone=True), nullable=False),
        sa.Column("end_at", TIMESTAMP(timezone=True), nullable=False),
        sa.Column("decided_at", TIMESTAMP(timezone=True)),
        sa.Column("decided_reason", sa.Text),
        schema=schema,
    )


def decisions_table(schema: str) -> sa.Table:
    """The `decisions` table: one tick's inputs and outputs, append-only, for the audit trail."""
    return sa.Table(
        "decisions",
        sa.MetaData(),
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("at", TIMESTAMP(timezone=True), nullable=False),
        sa.Column("group", sa.Text, nullable=False),
        sa.Column("inputs", JSONB, nullable=False),
        sa.Column("outputs", JSONB, nullable=False),
        sa.Column("version", sa.Text, nullable=False),
        schema=schema,
    )
