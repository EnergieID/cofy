from typing import Literal

from cofy.modules.timeseries import Aggregation, NumericSource, NumericSourceSettings, TimeseriesKind, Unit


class TariffSourceSettings(NumericSourceSettings):
    type: Literal["tariff_source"] = "tariff_source"


class TariffSource(NumericSource, settings=TariffSourceSettings, abstract=True):
    """A source of tariffs, in EUR/MWh."""

    kind: TimeseriesKind = TimeseriesKind.TARIFF
    unit = Unit.EUR_PER_MWH
    aggregation = Aggregation.MEAN
