import datetime as dt
from typing import Any, Literal

import narwhals as nw

from .repository import SeriesRepository, SeriesRow

TIMESTAMP = "timestamp"
JsonValue = str | bool | int | float | None
Backend = Literal["polars", "pandas", "pyarrow"]


class SeriesRecorder:
    """Records any source's output: a narwhals frame with a `timestamp` column, plus issue time.

    The frame is what a source fetched, wide as the source named its columns; issue time is when
    the values were issued, which the source knows. Quantile columns (`p10`, `p50`, `p90`) are
    ordinary columns: nothing here treats them differently. Reads come back in `backend`
    (narwhals needs a concrete one; polars because that is what cofy's sources use).
    """

    def __init__(self, repository: SeriesRepository, backend: Backend = "polars"):
        self._repository = repository
        self._backend = backend

    async def save(self, series_id: str, frame: nw.DataFrame, issued_at: dt.datetime) -> int:
        """Store the frame's rows under `series_id`; returns how many rows were written."""
        if issued_at.tzinfo is None:
            issued_at = issued_at.replace(tzinfo=dt.UTC)
        if TIMESTAMP not in frame.columns:
            raise ValueError("A frame needs a `timestamp` column to be recorded")
        names = [name for name in frame.columns if name != TIMESTAMP]
        rows = [
            SeriesRow(timestamp=row[TIMESTAMP], issued_at=issued_at, columns={name: row[name] for name in names})
            for row in frame.iter_rows(named=True)
        ]
        await self._repository.save(series_id, rows)
        return len(rows)

    async def read(
        self, series_id: str, start: dt.datetime, end: dt.datetime, *, as_of: dt.datetime | None = None
    ) -> nw.DataFrame:
        """The recorded values between start and end, latest issue per timestamp (or as of `as_of`).

        The frame carries every column name the returned revisions used; a revision that did
        not name one reads as None.
        """
        rows = await self._repository.read(series_id, start, end, as_of=as_of)
        names: list[str] = []
        for row in rows:
            for name in row.columns:
                if name not in names:
                    names.append(name)
        data: dict[str, list[Any]] = {TIMESTAMP: [row.timestamp for row in rows]}
        for name in names:
            data[name] = [row.columns.get(name) for row in rows]
        return nw.from_dict(data, backend=self._backend)

    async def latest_issue(self, series_id: str) -> dt.datetime | None:
        return await self._repository.latest_issue(series_id)
