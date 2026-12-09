"""Elia's imbalance price sources: the quarter-hour settlement price and the per-minute price while the market runs."""

import datetime as dt
from functools import partial
from unittest.mock import patch

import httpx
import pytest

from cofy.api import ValidationFailedError
from cofy.integrations.elia import (
    EliaImbalancePricePerMinuteSource,
    EliaImbalancePriceSource,
)
from cofy.modules.timeseries import TimeseriesSource
from tests.cofy.integrations_context import with_integrations

MODULE = "cofy.integrations.elia.elia_imbalance_price"
QUARTER_HOUR = dt.timedelta(minutes=15)
START = dt.datetime(2026, 12, 8, 10, tzinfo=dt.UTC)


def record(timestamp: str, price: float | None) -> dict:
    return {"datetime": timestamp, "imbalanceprice": price}


def elia_datasets(responses: dict[str, list[dict]], requests: dict[str, httpx.Request]):
    """Replaces Elia Open Data with `responses` by dataset, recording the last request to each in `requests`."""

    def handler(request: httpx.Request) -> httpx.Response:
        dataset = request.url.path.split("/")[-3]
        requests[dataset] = request
        return httpx.Response(200, json=responses[dataset])

    return patch(f"{MODULE}.httpx.AsyncClient", partial(httpx.AsyncClient, transport=httpx.MockTransport(handler)))


def test_build_frame_leaves_out_rows_without_a_price():
    frame = EliaImbalancePriceSource()._build_frame(
        [record("2026-12-08T10:00:00+00:00", 100.0), record("2026-12-08T10:15:00+00:00", None)], QUARTER_HOUR
    )

    assert frame["value"].to_list() == [100.0]


def test_build_frame_aggregates_to_hours():
    records = [
        record(f"2026-12-08T10:{m:02d}:00+00:00", v) for m, v in zip((0, 15, 30, 45), (100, 200, 300, 400), strict=True)
    ]
    records.append(record("2026-12-08T11:00:00+00:00", 500))

    frame = EliaImbalancePriceSource()._build_frame(records, dt.timedelta(hours=1))

    assert frame["value"].to_list() == [250.0, 500.0]


def test_build_frame_empty_at_the_native_resolution():
    frame = EliaImbalancePriceSource()._build_frame([], QUARTER_HOUR)

    assert frame.is_empty()


@pytest.mark.asyncio
async def test_fetch_merges_the_quarter_datasets_keeping_the_near_real_time_one():
    responses = {
        "ods162": [record("2026-12-08T10:15:00+00:00", 120.0)],
        "ods134": [
            record("2026-12-08T10:00:00+00:00", 100.0),
            record("2026-12-08T10:15:00+00:00", 1.0),
        ],
    }
    requests: dict[str, httpx.Request] = {}

    with elia_datasets(responses, requests):
        timeseries = await EliaImbalancePriceSource().fetch_timeseries(START, START + 2 * QUARTER_HOUR, QUARTER_HOUR)

    assert timeseries.frame["value"].to_list() == [100.0, 120.0]
    assert timeseries.metadata["unit"] == "EUR/MWh"
    assert requests.keys() == {"ods162", "ods134"}
    for dataset in requests.values():
        assert dataset.url.params["where"] == (
            f'datetime>="{START.isoformat()}" and datetime<"{(START + 2 * QUARTER_HOUR).isoformat()}"'
        )
        assert dataset.url.params["select"] == "datetime,imbalanceprice"
        assert dataset.url.params["order_by"] == "datetime"


@pytest.mark.asyncio
async def test_the_per_minute_source_reads_the_per_minute_dataset():
    responses = {
        "ods161": [
            record("2026-12-08T10:00:00+00:00", 100.0),
            record("2026-12-08T10:01:00+00:00", 110.0),
        ],
    }
    requests: dict[str, httpx.Request] = {}

    with elia_datasets(responses, requests):
        timeseries = await EliaImbalancePricePerMinuteSource().fetch_timeseries(
            START, START + dt.timedelta(minutes=2), dt.timedelta(minutes=1)
        )

    assert timeseries.frame["value"].to_list() == [100.0, 110.0]
    assert timeseries.metadata["unit"] == "EUR/MWh"
    assert requests.keys() == {"ods161"}


@pytest.mark.asyncio
async def test_fetch_rejects_unsupported_resolution():
    with pytest.raises(ValidationFailedError, match="not supported"):
        await EliaImbalancePriceSource().fetch_timeseries(START, START + QUARTER_HOUR, dt.timedelta(minutes=1))


def test_the_sources_can_be_created_from_settings():
    with with_integrations({"type": "elia"}):
        quarter = TimeseriesSource.create({"type": "elia_imbalance_price"})
        per_minute = TimeseriesSource.create({"type": "elia_imbalance_price_per_minute"})

    assert isinstance(quarter, EliaImbalancePriceSource)
    assert quarter.supported_resolutions == ["PT15M", "PT1H"]
    assert isinstance(per_minute, EliaImbalancePricePerMinuteSource)
    assert per_minute.supported_resolutions == ["PT1M"]


def test_the_dataset_constants_name_the_published_sets():
    assert EliaImbalancePriceSource.DATASETS == ("ods162", "ods134")
    assert EliaImbalancePricePerMinuteSource.DATASETS == ("ods161",)
