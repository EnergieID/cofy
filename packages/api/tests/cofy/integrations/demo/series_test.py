import datetime as dt

import pytest

from cofy.integrations.demo import DemoEnergyBalanceSource, DemoProductionSource, DemoTariffSource
from cofy.integrations.demo.demo_tariff import TARIFFS
from cofy.modules.simultaneity import RatioSource
from cofy.modules.tariff import TariffSource
from cofy.modules.timeseries import TimeseriesSource
from tests.cofy.integrations_context import with_integrations

START = dt.datetime(2026, 3, 2, tzinfo=dt.UTC)
HOUR = dt.timedelta(hours=1)
QUARTER = dt.timedelta(minutes=15)


async def values(source, start=START, end=START + dt.timedelta(days=1), resolution=HOUR) -> list[float]:
    timeseries = await source.fetch_timeseries(start, end, resolution)
    return timeseries.frame["value"].to_list()


@pytest.mark.asyncio
async def test_repeats_the_pattern_over_each_period():
    assert await values(DemoTariffSource()) == TARIFFS
    assert await values(DemoTariffSource([1, 2]), resolution=QUARTER) == [1.0] * 48 + [2.0] * 48


@pytest.mark.asyncio
async def test_a_timestamp_has_the_same_value_whatever_the_start():
    source = DemoTariffSource(noise=0.2)
    day = await values(source)
    assert await values(source, start=START + 5 * HOUR, end=START + 7 * HOUR) == day[5:7]


@pytest.mark.asyncio
async def test_noise_varies_each_value_by_at_most_its_fraction():
    noisy = await values(DemoTariffSource([100.0], noise=0.1))
    assert all(90 <= value <= 110 for value in noisy)
    assert len(set(noisy)) > 1


@pytest.mark.asyncio
async def test_reports_its_unit():
    timeseries = await DemoProductionSource().fetch_timeseries(START, START + HOUR, HOUR)
    assert timeseries.metadata["unit"] == "kWh"


@pytest.mark.parametrize(
    ("family", "type_"),
    [
        (TariffSource, "demo_tariff"),
        (TimeseriesSource, "demo_production"),
        (RatioSource, "demo_ratio"),
    ],
)
@pytest.mark.asyncio
async def test_each_family_has_one_with_example_values(family, type_):
    with with_integrations({"type": "demo"}):
        source = family.create({"type": type_})
    assert len(await values(source)) == 24


@pytest.mark.asyncio
async def test_the_energy_balance_consumes_or_injects_its_pattern():
    timeseries = await DemoEnergyBalanceSource([0.5, -1.0]).fetch_timeseries(START, START + dt.timedelta(days=1), HOUR)

    rows = timeseries.to_arr()
    assert (rows[0]["consumption.total"], rows[0]["injection.total"]) == (0.5, 0.0)
    assert (rows[12]["consumption.total"], rows[12]["injection.total"]) == (0.0, 1.0)
    assert timeseries.metadata["unit"] == "kWh"
