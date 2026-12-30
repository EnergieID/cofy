import datetime as dt
from typing import TYPE_CHECKING, Literal

from pydantic import Field

from cofy.modules.timeseries import (
    TimeseriesModule,
    TimeseriesModuleSettings,
    floor_datetime,
)

from .source import TariffSource, TariffSourceSettings

if TYPE_CHECKING:
    # Published at runtime by finalize(); the base classes are the static stand-ins.
    AnyTariffSourceSettings = TariffSourceSettings


class TariffModuleSettings(TimeseriesModuleSettings):
    type: Literal["tariff"] = "tariff"
    source: "AnyTariffSourceSettings" = Field(description="Where the tariffs come from.")


class TariffModule(TimeseriesModule[TariffSource], settings=TariffModuleSettings):
    type: str = "tariff"
    type_description: str = "Serves energy tariffs as a time series."

    @property
    def default_args(self):
        return {
            "start": lambda: floor_datetime(dt.datetime.now(dt.UTC), dt.timedelta(minutes=15)),
            "end": lambda: None,
            "offset": 0,
            "limit": 288,
            "resolution": "PT15M",
        }
