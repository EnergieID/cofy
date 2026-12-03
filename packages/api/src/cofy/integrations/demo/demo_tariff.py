from typing import Literal

from cofy.modules.tariff import TariffSource, TariffSourceSettings
from cofy.modules.timeseries import Unit

from .series import DemoSeries, DemoSeriesSettings, pattern_field

# Hourly over a day, in UTC.
TARIFFS: list[float] = [
    85,
    80,
    76,
    74,
    75,
    82,
    98,
    118,
    115,
    95,
    72,
    55,
    45,
    42,
    50,
    68,
    92,
    125,
    140,
    128,
    110,
    98,
    92,
    88,
]


class DemoTariffSourceSettings(TariffSourceSettings, DemoSeriesSettings):
    type: Literal["demo_tariff"] = "demo_tariff"
    pattern: list[float] = pattern_field(TARIFFS)


class DemoTariffSource(DemoSeries, TariffSource, settings=DemoTariffSourceSettings):
    """Generated day-ahead tariffs, for demos."""

    default_pattern = TARIFFS
    unit = Unit.EUR_PER_MWH
