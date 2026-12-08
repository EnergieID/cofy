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
