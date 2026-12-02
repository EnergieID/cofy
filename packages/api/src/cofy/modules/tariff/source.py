from typing import Literal

from cofy.modules.timeseries import NumericSource, NumericSourceSettings, TimeseriesKind


class TariffSourceSettings(NumericSourceSettings):
    type: Literal["tariff_source"] = "tariff_source"


class TariffSource(NumericSource, settings=TariffSourceSettings, abstract=True):
    """A source of tariffs, in EUR/MWh."""

    kind: TimeseriesKind = TimeseriesKind.TARIFF

    @property
    def units(self) -> dict[str, str]:
        return {"value": "EUR/MWh"}
