import datetime as dt
import math
from typing import Any, Protocol, runtime_checkable

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from .identifiers import validate_schema_name
from .settings import StoreSettings
from .tables import series_table

JsonValue = str | bool | int | float | None


class SeriesRow:
    """One timestamp of one series: its column values, and the moment they were issued.

    `timestamp` and `issued_at` are UTC; a naive datetime is taken as UTC. `columns` holds
    JSON-serialisable scalars only, as the source's frame named them.
    """

    __slots__ = ("timestamp", "issued_at", "columns")

    def __init__(self, timestamp: dt.datetime, issued_at: dt.datetime, columns: dict[str, JsonValue]):
        if not isinstance(timestamp, dt.datetime) or not isinstance(issued_at, dt.datetime):
            raise TypeError("A series row needs datetime `timestamp` and `issued_at`")
        self.timestamp = _to_utc(timestamp)
        self.issued_at = _to_utc(issued_at)
        self.columns = _checked(columns)

    def __eq__(self, other: object) -> bool:
        return (
            isinstance(other, SeriesRow)
            and self.timestamp == other.timestamp
            and self.issued_at == other.issued_at
            and self.columns == other.columns
        )

    def __repr__(self) -> str:
        return f"SeriesRow(timestamp={self.timestamp.isoformat()}, issued_at={self.issued_at.isoformat()}, columns={self.columns!r})"


@runtime_checkable
class SeriesRepository(Protocol):
    """Where series rows are kept, so a decision can be replayed with what was known then."""

    async def save(self, series_id: str, rows: list[SeriesRow]) -> None: ...

    async def read(
        self, series_id: str, start: dt.datetime, end: dt.datetime, *, as_of: dt.datetime | None = None
    ) -> list[SeriesRow]:
        """The rows between start (inclusive) and end (exclusive).

        Several rows per timestamp may exist, one per issue time; this returns the one issued
        last per timestamp - the latest knowledge - or, with `as_of`, the latest issued at or
        before it: what was known at that moment.
        """
        ...

    async def latest_issue(self, series_id: str) -> dt.datetime | None: ...

    async def latest(self, series_id: str, end: dt.datetime) -> SeriesRow | None:
        """The row with the newest timestamp before *end* (exclusive), at its latest issue time - or None."""
        ...


class PostgresSeriesRepository:
    """The Postgres implementation, one community schema per repository."""

    def __init__(self, engine: AsyncEngine, schema: str = "public"):
        self._schema = validate_schema_name(schema)
        self._engine = engine
        self._table = series_table(schema)
        self._known_partitions: set[tuple[int, int]] = set()

    @classmethod
    def from_settings(cls, settings: StoreSettings, engine: AsyncEngine) -> "PostgresSeriesRepository":
        return cls(engine, settings.schema)

    async def save(self, series_id: str, rows: list[SeriesRow]) -> None:
        """Insert the rows, or replace those already stored with the same timestamp and issue time.

        A duplicate (timestamp, issued_at) inside one call keeps the last row.
        """
        if not rows:
            return
        deduped = list({(row.timestamp, row.issued_at): row for row in rows}.values())
        await self._ensure_partitions({(row.timestamp.year, row.timestamp.month) for row in deduped})
        async with self._engine.begin() as conn:
            await conn.execute(
                pg_insert(self._table)
                .values(
                    [
                        {
                            "series_id": series_id,
                            "timestamp": row.timestamp,
                            "issued_at": row.issued_at,
                            "columns": row.columns,
                        }
                        for row in deduped
                    ]
                )
                .on_conflict_do_update(
                    index_elements=["series_id", "timestamp", "issued_at"],
                    # item access: the column is literally named "columns", which attribute
                    # access on `excluded` would not resolve to
                    set_={"columns": pg_insert(self._table).excluded["columns"]},
                )
            )

    async def read(
        self, series_id: str, start: dt.datetime, end: dt.datetime, *, as_of: dt.datetime | None = None
    ) -> list[SeriesRow]:
        statement = (
            sa.select(self._table.c.timestamp, self._table.c.issued_at, self._table.c.columns)
            .where(
                self._table.c.series_id == series_id,
                self._table.c.timestamp >= _to_utc(start),
                self._table.c.timestamp < _to_utc(end),
                sa.true() if as_of is None else self._table.c.issued_at <= _to_utc(as_of),
            )
            .order_by(self._table.c.timestamp, self._table.c.issued_at.desc())
            .ext(distinct_on(self._table.c.timestamp))
        )
        async with self._engine.connect() as conn:
            result = await conn.execute(statement)
            return [SeriesRow(timestamp, issued_at, columns) for timestamp, issued_at, columns in result.all()]

    async def latest_issue(self, series_id: str) -> dt.datetime | None:
        async with self._engine.connect() as conn:
            return await conn.scalar(
                sa.select(sa.func.max(self._table.c.issued_at)).where(self._table.c.series_id == series_id)
            )

    async def latest(self, series_id: str, end: dt.datetime) -> SeriesRow | None:
        statement = (
            sa.select(self._table.c.timestamp, self._table.c.issued_at, self._table.c.columns)
            .where(self._table.c.series_id == series_id, self._table.c.timestamp < _to_utc(end))
            .order_by(self._table.c.timestamp.desc(), self._table.c.issued_at.desc())
            .limit(1)
        )
        async with self._engine.connect() as conn:
            row = (await conn.execute(statement)).first()
            return SeriesRow(row[0], row[1], row[2]) if row else None

    async def close(self) -> None:
        await self._engine.dispose()

    async def _ensure_partitions(self, months: set[tuple[int, int]]) -> None:
        """The months' partitions, created on demand; retention later drops these whole."""
        todo = sorted(month for month in months if month not in self._known_partitions)
        if not todo:
            return
        # the DDL runs on its own autocommit connection, outside save's transaction: a
        # CREATE that loses a race against another writer's identical one must not abort
        # the insert it is a preparation for - standalone it only means "already exists"
        async with self._engine.connect() as conn:
            await conn.execution_options(isolation_level="AUTOCOMMIT")
            for year, month in todo:
                await self._create_partition(conn, year, month)
                self._known_partitions.add((year, month))

    async def _create_partition(self, conn: AsyncConnection, year: int, month: int) -> None:
        name = f"series_{year}_{month:02d}"
        start = dt.datetime(year, month, 1, tzinfo=dt.UTC)
        end = dt.datetime(year + (month == 12), (month % 12) + 1, 1, tzinfo=dt.UTC)
        try:
            await conn.execute(
                sa.text(
                    f'CREATE TABLE IF NOT EXISTS "{self._schema}"."{name}" '
                    f'PARTITION OF "{self._schema}"."series" '
                    f"FOR VALUES FROM ('{start.isoformat()}') TO ('{end.isoformat()}')"
                )
            )
        except ProgrammingError as exc:
            # two writers racing on the same new partition: `IF NOT EXISTS` does not cover
            # this one, but the partition existing is the outcome both were after
            if getattr(getattr(exc, "orig", None), "sqlstate", None) != "42P07":
                raise


def _to_utc(value: dt.datetime) -> dt.datetime:
    return value.replace(tzinfo=dt.UTC) if value.tzinfo is None else value.astimezone(dt.UTC)


def _checked(columns: dict[str, Any]) -> dict[str, JsonValue]:
    for name, value in columns.items():
        if not isinstance(name, str) or not isinstance(value, str | bool | int | float | type(None)):
            raise TypeError(f"A series column must be a JSON-serialisable scalar: {name!r} is {type(value).__name__}")
        # NaN and infinities are not valid JSON; Postgres would reject them with an obscure error
        if isinstance(value, float) and not math.isfinite(value):
            raise TypeError(f"A series column must be a finite number: {name!r} is {value!r}")
    return columns
