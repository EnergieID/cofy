import datetime as dt

import narwhals as nw
import pytest

from cofy.store import SeriesRecorder, SeriesRow

ISSUED = dt.datetime(2026, 12, 8, 9, tzinfo=dt.UTC)
START = dt.datetime(2026, 12, 8, 10, tzinfo=dt.UTC)


class MemoryRepository:
    """The protocol's shape in memory, for testing the recorder's frame handling."""

    def __init__(self):
        self.rows: dict[str, list[SeriesRow]] = {}

    async def save(self, series_id: str, rows: list[SeriesRow]) -> None:
        self.rows.setdefault(series_id, []).extend(rows)

    async def read(self, series_id, start, end, *, as_of=None):
        known = [row for row in self.rows.get(series_id, []) if start <= row.timestamp < end]
        if as_of is not None:
            known = [row for row in known if row.issued_at <= as_of]
        latest: dict[dt.datetime, SeriesRow] = {}
        for row in known:
            if row.timestamp not in latest or row.issued_at > latest[row.timestamp].issued_at:
                latest[row.timestamp] = row
        return [latest[timestamp] for timestamp in sorted(latest)]

    async def latest_issue(self, series_id):
        issues = [row.issued_at for row in self.rows.get(series_id, [])]
        return max(issues) if issues else None

    async def latest(self, series_id, end):
        rows = [row for row in self.rows.get(series_id, []) if row.timestamp < end]
        return max(rows, key=lambda row: (row.timestamp, row.issued_at)) if rows else None


def frame(data: dict) -> nw.DataFrame:
    return nw.from_dict(data, backend="polars")


@pytest.mark.asyncio
async def test_save_needs_a_timestamp_column():
    with pytest.raises(ValueError):
        await SeriesRecorder(MemoryRepository()).save("elia/ods162", frame({"value": [1.0]}), ISSUED)


@pytest.mark.asyncio
async def test_save_converts_the_frame_to_rows_with_issue_time():
    repo = MemoryRepository()
    recorder = SeriesRecorder(repo)

    written = await recorder.save(
        "elia/ods162", frame({"timestamp": [START, START + dt.timedelta(minutes=15)], "value": [21.0, 22.0]}), ISSUED
    )

    assert written == 2
    [first, second] = repo.rows["elia/ods162"]
    assert first == SeriesRow(START, ISSUED, {"value": 21.0})
    assert second == SeriesRow(START + dt.timedelta(minutes=15), ISSUED, {"value": 22.0})


@pytest.mark.asyncio
async def test_a_naive_issue_time_is_taken_as_utc():
    repo = MemoryRepository()
    recorder = SeriesRecorder(repo)

    await recorder.save("s", frame({"timestamp": [START], "value": [21.0]}), dt.datetime(2026, 12, 8, 9))

    assert repo.rows["s"][0].issued_at.tzinfo == dt.UTC


@pytest.mark.asyncio
async def test_read_returns_one_frame_with_every_column_name_the_rows_used():
    repo = MemoryRepository()
    recorder = SeriesRecorder(repo)
    # the second timestamp was recorded by a partial revision that only knew `value`
    await recorder.save(
        "elia/ods162",
        frame({"timestamp": [START, START + dt.timedelta(minutes=15)], "value": [21.0, 22.0], "p10": [19.0, 20.0]}),
        ISSUED,
    )
    await recorder.save(
        "elia/ods162",
        frame({"timestamp": [START + dt.timedelta(minutes=15)], "value": [23.0]}),
        ISSUED + dt.timedelta(minutes=5),
    )

    result = await recorder.read("elia/ods162", START, START + dt.timedelta(minutes=30))

    assert result.columns == ["timestamp", "value", "p10"]
    assert result["value"].to_list() == [21.0, 23.0]
    assert result["p10"].to_list() == [19.0, None]


@pytest.mark.asyncio
async def test_quantile_columns_are_ordinary_columns():
    repo = MemoryRepository()
    recorder = SeriesRecorder(repo)

    await recorder.save(
        "elia/ods162",
        frame(
            {
                "timestamp": [START],
                "value": [21.0],
                "p10": [19.0],
                "p50": [21.0],
                "p90": [23.0],
            }
        ),
        ISSUED,
    )

    result = await recorder.read("elia/ods162", START, START + dt.timedelta(minutes=15))
    assert set(result.columns) == {"timestamp", "value", "p10", "p50", "p90"}
