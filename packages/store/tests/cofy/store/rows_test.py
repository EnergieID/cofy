import datetime as dt

import pytest

from cofy.store import SeriesRow


def test_naive_datetimes_are_taken_as_utc():
    row = SeriesRow(dt.datetime(2026, 12, 8, 10), dt.datetime(2026, 12, 8, 9), {"value": 1.0})

    assert row.timestamp.tzinfo == dt.UTC
    assert row.issued_at == dt.datetime(2026, 12, 8, 9, tzinfo=dt.UTC)


def test_other_timezones_are_normalised_to_utc():
    row = SeriesRow(
        dt.datetime(2026, 12, 8, 12, tzinfo=dt.timezone(dt.timedelta(hours=2))),
        dt.datetime(2026, 12, 8, 12, tzinfo=dt.UTC),
        {},
    )

    assert row.timestamp == dt.datetime(2026, 12, 8, 10, tzinfo=dt.UTC)


def test_rejects_non_scalar_column_values():
    with pytest.raises(TypeError):
        SeriesRow(dt.datetime(2026, 12, 8, tzinfo=dt.UTC), dt.datetime(2026, 12, 8, tzinfo=dt.UTC), {"value": [1, 2]})  # ty: ignore[invalid-argument-type]


def test_rejects_non_string_column_names():
    with pytest.raises(TypeError):
        SeriesRow(dt.datetime(2026, 12, 8, tzinfo=dt.UTC), dt.datetime(2026, 12, 8, tzinfo=dt.UTC), {1: 1.0})  # ty: ignore[invalid-argument-type]


def test_rejects_non_datetime_timestamp():
    with pytest.raises(TypeError):
        SeriesRow("2026-12-08", dt.datetime(2026, 12, 8, tzinfo=dt.UTC), {})  # ty: ignore[invalid-argument-type]


def test_rejects_non_finite_floats():
    with pytest.raises(TypeError):
        SeriesRow(
            dt.datetime(2026, 12, 8, tzinfo=dt.UTC), dt.datetime(2026, 12, 8, tzinfo=dt.UTC), {"value": float("nan")}
        )

    with pytest.raises(TypeError):
        SeriesRow(
            dt.datetime(2026, 12, 8, tzinfo=dt.UTC), dt.datetime(2026, 12, 8, tzinfo=dt.UTC), {"value": float("inf")}
        )


def test_rows_with_the_same_content_are_equal():
    a = SeriesRow(
        dt.datetime(2026, 12, 8, 10, tzinfo=dt.UTC), dt.datetime(2026, 12, 8, 9, tzinfo=dt.UTC), {"value": 1.0}
    )
    b = SeriesRow(
        dt.datetime(2026, 12, 8, 10, tzinfo=dt.UTC), dt.datetime(2026, 12, 8, 9, tzinfo=dt.UTC), {"value": 1.0}
    )

    assert a == b
