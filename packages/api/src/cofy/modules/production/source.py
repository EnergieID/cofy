from typing import Literal

from cofy.modules.timeseries import Aggregation, NumericSource, NumericSourceSettings, TimeseriesKind, Unit


class ProductionSourceSettings(NumericSourceSettings):
    type: Literal["production_source"] = "production_source"


class ProductionSource(NumericSource, settings=ProductionSourceSettings, abstract=True):
    """A source of produced energy, positive in kWh."""

    kind: TimeseriesKind = TimeseriesKind.PRODUCTION
    unit = Unit.KWH
    aggregation = Aggregation.SUM
