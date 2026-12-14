"""Elia's system imbalance forecast: the point forecast and the six probability bands, per forecasted quarter-hour."""

import datetime as dt
from functools import partial
from unittest.mock import patch

import httpx
import polars as pl
import pytest

from cofy.api import ValidationFailedError
from cofy.integrations.elia import EliaSystemImbalanceForecastSource
from cofy.modules.timeseries import TimeseriesSource
from tests.cofy.integrations_context import with_integrations

MODULE = "cofy.integrations.elia.elia_system_imbalance_forecast"
QUARTER_HOUR = dt.timedelta(minutes=15)
START = dt.datetime(2026, 12, 8, 10, tzinfo=dt.UTC)


def record(forecasted: str, predicted: str, value: float | None, **bands: float) -> dict:
    return {
        "predictions_forecastedtimeutc": forecasted,
        "predictiontimeutc": predicted,
        "predictions_silinearregressionforecast": value,
        **bands,
    }


def elia_datasets(responses: dict[str, list[dict]], requests: dict[str, httpx.Request]):
    """Replaces Elia Open Data with `responses` by dataset, recording the last request to each in `requests`."""

    def handler(request: httpx.Request) -> httpx.Response:
        dataset = request.url.path.split("/")[-3]
        requests[dataset] = request
        return httpx.Response(200, json=responses[dataset])

    return patch(f"{MODULE}.httpx.AsyncClient", partial(httpx.AsyncClient, transport=httpx.MockTransport(handler)))


def bands(*values: float) -> dict[str, float]:
    names = (
        "predictions_categoricalsiprediction_from_minus_inf_to_minus_400",
        "predictions_categoricalsiprediction_from_minus_400_to_minus_200",
        "predictions_categoricalsiprediction_from_minus_200_to_0",
        "predictions_categoricalsiprediction_from_0_to_200",
        "predictions_categoricalsiprediction_from_200_to_400",
        "predictions_categoricalsiprediction_from_400_to_inf",
    )
    return dict(zip(names, values, strict=True))


def test_build_frame_serves_the_newest_prediction_of_each_quarter():
    earlier = record(
        "2026-12-08T10:15:00+00:00",
        "2026-12-08T10:02:00+00:00",
        500.0,
        **bands(0.1, 0.1, 0.2, 0.4, 0.1, 0.1),
    )
    later = record(
        "2026-12-08T10:15:00+00:00",
        "2026-12-08T10:05:00+00:00",
        300.0,
        **bands(0.0, 0.1, 0.1, 0.6, 0.1, 0.1),
    )

    frame = EliaSystemImbalanceForecastSource()._build_frame([earlier, later])

    assert frame["value"].to_list() == [300.0]
    assert frame["p_0_200"].to_list() == [0.6]
    assert frame.schema == EliaSystemImbalanceForecastSource()._build_frame([]).schema


def test_build_frame_keeps_each_quarter_from_its_own_prediction():
    next_quarter = record(
        "2026-12-08T10:30:00+00:00",
        "2026-12-08T10:02:00+00:00",
        200.0,
        **bands(0.0, 0.0, 0.5, 0.5, 0.0, 0.0),
    )
    running = record(
        "2026-12-08T10:15:00+00:00",
        "2026-12-08T10:05:00+00:00",
        300.0,
        **bands(0.0, 0.1, 0.1, 0.6, 0.1, 0.1),
    )

    frame = EliaSystemImbalanceForecastSource()._build_frame([next_quarter, running])

    assert frame["timestamp"].to_list() == [START + QUARTER_HOUR, START + 2 * QUARTER_HOUR]
    assert frame["value"].to_list() == [300.0, 200.0]


def test_build_frame_empty():
    frame = EliaSystemImbalanceForecastSource()._build_frame([])

    assert frame.is_empty()
    assert frame.schema == pl.Schema(
        {
            "timestamp": pl.Datetime(time_zone="UTC"),
            "value": pl.Float64,
            **{
                name: pl.Float64
                for name in ("p_below_-400", "p_-400_-200", "p_-200_0", "p_0_200", "p_200_400", "p_above_400")
            },
        }
    )


@pytest.mark.asyncio
async def test_fetch_reads_both_quarter_datasets_and_reports_when_it_was_known():
    responses = {
        "ods136": [
            record(
                "2026-12-08T10:15:00+00:00", "2026-12-08T10:05:00+00:00", 300.0, **bands(0.0, 0.1, 0.1, 0.6, 0.1, 0.1)
            ),
        ],
        "ods147": [
            record(
                "2026-12-08T10:30:00+00:00", "2026-12-08T10:02:00+00:00", 200.0, **bands(0.0, 0.0, 0.5, 0.5, 0.0, 0.0)
            ),
        ],
    }
    requests: dict[str, httpx.Request] = {}

    with elia_datasets(responses, requests):
        timeseries = await EliaSystemImbalanceForecastSource().fetch_timeseries(
            START, START + 2 * QUARTER_HOUR, QUARTER_HOUR
        )

    assert timeseries.frame["value"].to_list() == [300.0, 200.0]
    assert timeseries.metadata["issued_at"] == dt.datetime(2026, 12, 8, 10, 5, tzinfo=dt.UTC)
    assert timeseries.metadata["unit"] == "MW"
    assert requests.keys() == {"ods136", "ods147"}
    for dataset in requests.values():
        assert dataset.url.params["where"] == (
            f'predictions_forecastedtimeutc>="{START.isoformat()}" '
            f'and predictions_forecastedtimeutc<"{(START + 2 * QUARTER_HOUR).isoformat()}"'
        )
        assert dataset.url.params["order_by"] == "predictiontimeutc"
        assert "predictions_silinearregressionforecast" in dataset.url.params["select"]


@pytest.mark.asyncio
async def test_a_quarter_without_a_forecast_is_left_out():
    responses = {"ods136": [], "ods147": []}

    with elia_datasets(responses, {}):
        timeseries = await EliaSystemImbalanceForecastSource().fetch_timeseries(
            START, START + QUARTER_HOUR, QUARTER_HOUR
        )

    assert timeseries.frame.is_empty()
    assert "issued_at" not in timeseries.metadata


@pytest.mark.asyncio
async def test_fetch_rejects_unsupported_resolution():
    with pytest.raises(ValidationFailedError, match="not supported"):
        await EliaSystemImbalanceForecastSource().fetch_timeseries(START, START + QUARTER_HOUR, dt.timedelta(hours=1))


def test_the_source_can_be_created_from_settings():
    with with_integrations({"type": "elia"}):
        source = TimeseriesSource.create({"type": "elia_system_imbalance_forecast"})

    assert isinstance(source, EliaSystemImbalanceForecastSource)
    assert source.supported_resolutions == ["PT15M"]
