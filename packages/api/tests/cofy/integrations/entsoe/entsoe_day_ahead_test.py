import datetime as dt
from importlib import import_module, resources
from unittest.mock import MagicMock

import narwhals as nw
import pandas as pd
import pytest
import requests
from entsoe.exceptions import NoMatchingDataError

from cofy.api import SourceError, SourceUnauthorizedError
from cofy.api.retry import DEFAULT_ATTEMPTS
from cofy.integrations.entsoe import EntsoeDayAheadTariffSource, EntsoeIntegration
from cofy.modules.timeseries import Timeseries

EXAMPLE_CSV_NAME = "entsoe_day_ahead_example.csv"
EXAMPLE_CSV_PATH = resources.files("tests.cofy.integrations.entsoe").joinpath(EXAMPLE_CSV_NAME)


def test_init_valid():
    src = EntsoeDayAheadTariffSource(EntsoeIntegration("key"), "DE")
    assert src.country_code == "DE"
    assert hasattr(src, "client")


def test_supported_resolutions():
    src = EntsoeDayAheadTariffSource(EntsoeIntegration("key"), "DE")
    assert src.supported_resolutions == ["PT15M"]


def test_extra_args_empty_when_country_code_set():
    src = EntsoeDayAheadTariffSource(EntsoeIntegration("key"), "DE")
    assert src.extra_args == {}


@pytest.mark.parametrize(
    "api_key, country_code, error_msg",
    [
        (None, "DE", "api_key must be provided"),
        ("", "DE", "api_key must be provided"),
    ],
)
def test_init_invalid(api_key, country_code, error_msg):
    with pytest.raises(ValueError, match=error_msg):
        EntsoeIntegration(api_key)


@pytest.mark.asyncio
async def test_fetch_timeseries_no_country_code():
    src = EntsoeDayAheadTariffSource(EntsoeIntegration("key"))
    with pytest.raises(ValueError, match="country_code must be provided"):
        await src.fetch_timeseries(
            start=dt.datetime(2026, 1, 21),
            end=dt.datetime(2026, 1, 22),
            resolution=dt.timedelta(minutes=15),
        )


@pytest.mark.asyncio
async def test_resolution_should_be_15_minutes():
    src = EntsoeDayAheadTariffSource(EntsoeIntegration("key"), "DE")
    with pytest.raises(ValueError):
        await src.fetch_timeseries(
            start=dt.datetime(2026, 1, 21),
            end=dt.datetime(2026, 1, 22),
            resolution=dt.timedelta(minutes=30),
        )


@pytest.mark.asyncio
async def test_fetch_timeseries():
    src = EntsoeDayAheadTariffSource(EntsoeIntegration("key"), "BE")
    src.client = MagicMock()
    src.client.query_day_ahead_prices.return_value = (
        pd.read_csv(
            str(EXAMPLE_CSV_PATH),
            index_col=0,
            parse_dates=True,
        )
        .squeeze()
        .rename(0)  # ty: ignore[missing-union-attribute, no-matching-overload]
    )

    start = dt.datetime(2026, 1, 21)
    end = dt.datetime(2026, 1, 22)
    result = await src.fetch_timeseries(start, end, dt.timedelta(minutes=15))
    assert isinstance(result, Timeseries)
    assert result.metadata["unit"] == "EUR/MWh"
    assert result.frame.schema == {
        "value": nw.Float64,
        "timestamp": nw.Datetime,
    }

    # Check specific tariff value
    ts = pd.Timestamp("2026-01-21 16:45:00+01:00")
    filtered = result.frame.filter(nw.col("timestamp") == ts)
    first = list(filtered.iter_rows(named=True))[0]
    assert first["value"] == 111.45


@pytest.mark.asyncio
async def test_returns_empty_when_no_data():
    src = EntsoeDayAheadTariffSource(EntsoeIntegration("key"), "BE")
    src.client = MagicMock()
    src.client.query_day_ahead_prices.side_effect = NoMatchingDataError("No data")

    start = dt.datetime(2026, 1, 21)
    end = dt.datetime(2026, 1, 22)
    result = await src.fetch_timeseries(start, end, dt.timedelta(minutes=15))
    assert isinstance(result, Timeseries)
    assert result.frame.is_empty()


def test_max_age():
    assert EntsoeDayAheadTariffSource(EntsoeIntegration("key")).max_age == dt.timedelta(hours=1)


ENTSOE_MODULE = "cofy.integrations.entsoe.entsoe_day_ahead"


def example_series() -> pd.Series:
    return (
        pd.read_csv(str(EXAMPLE_CSV_PATH), index_col=0, parse_dates=True).squeeze().rename(0)  # ty: ignore[missing-union-attribute, no-matching-overload]
    )


def http_error(status: int) -> requests.HTTPError:
    return requests.HTTPError(response=MagicMock(status_code=status))


@pytest.mark.asyncio
async def test_a_5xx_answer_is_retried(monkeypatch):
    monkeypatch.setattr(import_module("cofy.api.retry"), "_backoff", lambda *args: 0.0)  # no waiting in tests
    src = EntsoeDayAheadTariffSource(EntsoeIntegration("key"), "BE")
    src.client = MagicMock()
    src.client.query_day_ahead_prices.side_effect = [http_error(599), example_series()]

    start = dt.datetime(2026, 1, 21)
    end = dt.datetime(2026, 1, 22)
    result = await src.fetch_timeseries(start, end, dt.timedelta(minutes=15))

    assert src.client.query_day_ahead_prices.call_count == 2
    assert not result.frame.is_empty()


@pytest.mark.asyncio
async def test_a_4xx_answer_is_not_retried():
    src = EntsoeDayAheadTariffSource(EntsoeIntegration("key"), "BE")
    src.client = MagicMock()
    src.client.query_day_ahead_prices.side_effect = http_error(401)

    with pytest.raises(SourceUnauthorizedError):
        await src.fetch_timeseries(dt.datetime(2026, 1, 21), dt.datetime(2026, 1, 22), dt.timedelta(minutes=15))
    assert src.client.query_day_ahead_prices.call_count == 1


@pytest.mark.asyncio
async def test_no_matching_data_is_not_retried():
    src = EntsoeDayAheadTariffSource(EntsoeIntegration("key"), "BE")
    src.client = MagicMock()
    src.client.query_day_ahead_prices.side_effect = NoMatchingDataError("No data")

    result = await src.fetch_timeseries(dt.datetime(2026, 1, 21), dt.datetime(2026, 1, 22), dt.timedelta(minutes=15))

    assert result.frame.is_empty()
    assert src.client.query_day_ahead_prices.call_count == 1


@pytest.mark.asyncio
async def test_giving_up_after_the_attempts_raises(monkeypatch):
    monkeypatch.setattr(import_module("cofy.api.retry"), "_backoff", lambda *args: 0.0)
    src = EntsoeDayAheadTariffSource(EntsoeIntegration("key"), "BE")
    src.client = MagicMock()
    src.client.query_day_ahead_prices.side_effect = http_error(503)

    with pytest.raises(SourceError):
        await src.fetch_timeseries(dt.datetime(2026, 1, 21), dt.datetime(2026, 1, 22), dt.timedelta(minutes=15))
    assert src.client.query_day_ahead_prices.call_count == DEFAULT_ATTEMPTS
