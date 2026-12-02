from typing import Literal

from cofy.modules.timeseries import NumericSource, NumericSourceSettings, TimeseriesKind


class NetVolumeSourceSettings(NumericSourceSettings):
    type: Literal["net_volume_source"] = "net_volume_source"


class NetVolumeSource(NumericSource, settings=NetVolumeSourceSettings, abstract=True):
    """A source of net volumes in kWh, positive for consumption and negative for production."""

    kind: TimeseriesKind = TimeseriesKind.NET_VOLUME

    @property
    def units(self) -> dict[str, str]:
        return {"value": "kWh"}


class RatioSourceSettings(NumericSourceSettings):
    type: Literal["ratio_source"] = "ratio_source"


class RatioSource(NumericSource, settings=RatioSourceSettings, abstract=True):
    """A source of ratios, as percentages."""

    kind: TimeseriesKind = TimeseriesKind.SIMULTANEITY

    @property
    def units(self) -> dict[str, str]:
        return {"value": "%"}
