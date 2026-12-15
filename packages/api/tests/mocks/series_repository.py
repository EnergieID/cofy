import datetime as dt

from cofy.store import SeriesRow


class MemorySeriesRepository:
    """An in-memory stand-in for a `SeriesRepository`: rows kept per series id, the newest issue per timestamp on read."""

    def __init__(self):
        self.rows: dict[str, list[SeriesRow]] = {}
        self.saved: list[tuple[str, list[SeriesRow]]] = []

    async def save(self, series_id: str, rows: list[SeriesRow]) -> None:
        self.saved.append((series_id, rows))
        self.rows.setdefault(series_id, []).extend(rows)

    async def read(
        self, series_id: str, start: dt.datetime, end: dt.datetime, *, as_of: dt.datetime | None = None
    ) -> list[SeriesRow]:
        candidates = [
            row
            for row in self.rows.get(series_id, [])
            if start <= row.timestamp < end and (as_of is None or row.issued_at <= as_of)
        ]
        newest: dict[dt.datetime, SeriesRow] = {}
        for row in sorted(candidates, key=lambda row: row.issued_at):
            newest[row.timestamp] = row
        return [newest[timestamp] for timestamp in sorted(newest)]

    async def latest_issue(self, series_id: str) -> dt.datetime | None:
        rows = self.rows.get(series_id, [])
        return max((row.issued_at for row in rows), default=None)

    async def latest(self, series_id: str, end: dt.datetime) -> SeriesRow | None:
        rows = [row for row in self.rows.get(series_id, []) if row.timestamp < end]
        if not rows:
            return None
        return max(rows, key=lambda row: (row.timestamp, row.issued_at))
