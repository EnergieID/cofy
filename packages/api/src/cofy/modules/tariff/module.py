import datetime as dt
from typing import TYPE_CHECKING, Literal

from pydantic import Field

from cofy.modules.timeseries import (
    TimeseriesModule,
    TimeseriesModuleSettings,
    floor_datetime,
)

from .source import PriceSource, PriceSourceSettings

if TYPE_CHECKING:
    # Published at runtime by finalize(); the base classes are the static stand-ins.
    AnyPriceSourceSettings = PriceSourceSettings


class TariffModuleSettings(TimeseriesModuleSettings):
    type: Literal["tariff"] = "tariff"
    source: "AnyPriceSourceSettings" = Field(description="Where the prices come from.")


class TariffModule(TimeseriesModule[PriceSource], settings=TariffModuleSettings):
    type: str = "tariff"
    type_description: str = "Serves energy prices as a time series."

    @property
    def default_args(self):
        return {
            "start": lambda: floor_datetime(dt.datetime.now(dt.UTC), dt.timedelta(minutes=15)),
            "end": lambda: None,
            "offset": 0,
            "limit": 288,
            "resolution": "PT15M",
        }
