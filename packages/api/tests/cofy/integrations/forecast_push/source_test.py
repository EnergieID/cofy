"""The pushed_forecast source: what the store holds, as of now and as it was known at any earlier moment."""

import datetime as dt

import pytest
from cofy.store import SeriesRow

from cofy.api import SourceError, ValidationFailedError
from cofy.integrations.forecast_push import ForecastPushIntegration, PushedForecastSource
from cofy.modules.timeseries import TimeseriesSource
from tests.cofy.integrations_context import with_integrations
from tests.mocks.series_repository import MemorySeriesRepository

NOW = dt.datetime.now(dt.UTC)
QUARTER = dt.timedelta(minutes=15)
START = NOW.replace(second=0, microsecond=0)


def series_id() -> str:
    return "forecast_push/ecopower"


def row(timestamp: dt.datetime, issued_at: dt.datetime, columns: dict) -> SeriesRow:
    return SeriesRow(timestamp=timestamp, issued_at=issued_at, columns=columns)


def source(repository: MemorySeriesRepository, **settings) -> PushedForecastSource:
    integration = ForecastPushIntegration(ingest_key="k", repository=repository)
    # the API names a built integration after its settings (resolve()); the series ids use it
    integration.name = "forecast_push"
    return PushedForecastSource(series="ecopower", integration=integration, **settings)


@pytest.mark.asyncio
async def test_the_newest_issue_of_each_timestamp_is_served():
    repository = MemorySeriesRepository()
    repository.rows[series_id()] = [
        row(START, START - dt.timedelta(hours=1), {"value": 10.0, "unit": "EUR/MWh"}),
        row(START, START - dt.timedelta(minutes=5), {"value": 12.0, "unit": "EUR/MWh"}),
        row(START + QUARTER, START - dt.timedelta(minutes=5), {"value": 14.0, "unit": "EUR/MWh"}),
    ]

    timeseries = await source(repository).fetch_timeseries(START, START + 2 * QUARTER, QUARTER)

    assert timeseries.frame["value"].to_list() == [12.0, 14.0]
    assert timeseries.metadata["issued_at"] == START - dt.timedelta(minutes=5)


@pytest.mark.asyncio
async def test_a_median_is_read_as_the_value_when_no_value_was_pushed():
    repository = MemorySeriesRepository()
    repository.rows[series_id()] = [row(START, START - dt.timedelta(minutes=5), {"p10": 8.0, "p50": 10.0, "p90": 12.0})]

    timeseries = await source(repository).fetch_timeseries(START, START + QUARTER, QUARTER)

    assert timeseries.frame["value"].to_list() == [10.0]
    assert timeseries.frame["p10"].to_list() == [8.0]
    assert timeseries.frame["p90"].to_list() == [12.0]


@pytest.mark.asyncio
async def test_as_of_answers_what_was_known_then():
    repository = MemorySeriesRepository()
    repository.rows[series_id()] = [
        row(START, START - dt.timedelta(hours=1), {"value": 10.0}),
        row(START, START - dt.timedelta(minutes=5), {"value": 12.0}),
        row(START + QUARTER, START - dt.timedelta(minutes=5), {"value": 14.0}),
    ]

    timeseries = await source(repository).fetch_timeseries(
        START, START + 2 * QUARTER, QUARTER, as_of=START - dt.timedelta(minutes=30)
    )

    assert timeseries.frame["value"].to_list() == [10.0]


@pytest.mark.asyncio
async def test_a_timestamp_issued_after_as_of_is_left_out():
    repository = MemorySeriesRepository()
    repository.rows[series_id()] = [
        row(START, START - dt.timedelta(minutes=5), {"value": 12.0}),
        row(START + QUARTER, START + dt.timedelta(minutes=10), {"value": 14.0}),
    ]

    timeseries = await source(repository).fetch_timeseries(START, START + 2 * QUARTER, QUARTER, as_of=START)

    assert timeseries.frame["value"].to_list() == [12.0]


@pytest.mark.asyncio
async def test_the_configured_unit_is_reported():
    repository = MemorySeriesRepository()
    repository.rows[series_id()] = [row(START, START - dt.timedelta(minutes=5), {"value": 42.0})]

    timeseries = await source(repository, unit="EUR/MWh").fetch_timeseries(START, START + QUARTER, QUARTER)

    assert timeseries.metadata["unit"] == "EUR/MWh"


@pytest.mark.asyncio
async def test_without_a_configured_unit_the_newest_push_carries_it():
    repository = MemorySeriesRepository()
    repository.rows[series_id()] = [
        row(START, START - dt.timedelta(hours=1), {"value": 1.0, "unit": "kWh"}),
        row(START, START - dt.timedelta(minutes=5), {"value": 42.0, "unit": "EUR/MWh"}),
        row(START + QUARTER, START - dt.timedelta(minutes=5), {"value": 14.0}),
    ]

    timeseries = await source(repository).fetch_timeseries(START, START + 2 * QUARTER, QUARTER)

    assert timeseries.metadata["unit"] == "EUR/MWh"


@pytest.mark.asyncio
async def test_the_source_names_how_long_its_reads_may_be_cached():
    assert source(MemorySeriesRepository()).max_age == dt.timedelta(minutes=1)


@pytest.mark.asyncio
async def test_another_resolution_than_the_pushes_come_at_is_refused():
    with pytest.raises(ValidationFailedError, match="resolution"):
        await source(MemorySeriesRepository()).fetch_timeseries(START, START + QUARTER, dt.timedelta(hours=1))


@pytest.mark.asyncio
async def test_reading_before_the_integration_started_is_refused():
    integration = ForecastPushIntegration(ingest_key="k")
    source_not_started = PushedForecastSource(series="ecopower", integration=integration)

    with pytest.raises(SourceError, match="has not started"):
        await source_not_started.fetch_timeseries(START, START + QUARTER, QUARTER)


def test_the_source_can_be_created_from_settings():
    with with_integrations({"type": "forecast_push", "ingest_key": {"value": "k"}}):
        created = TimeseriesSource.create({"type": "pushed_forecast", "series": "ecopower", "unit": "EUR/MWh"})

    assert isinstance(created, PushedForecastSource)
    assert created.series == "ecopower"
    assert created.resolution == dt.timedelta(minutes=15)
    assert "as_of" in created.extra_args


def test_the_series_name_must_be_a_name():
    with with_integrations({"type": "forecast_push", "ingest_key": {"value": "k"}}), pytest.raises(ValueError):
        TimeseriesSource.create({"type": "pushed_forecast", "series": "with spaces"})
