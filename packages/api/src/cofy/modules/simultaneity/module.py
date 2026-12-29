from typing import TYPE_CHECKING, Annotated, Literal

from pydantic import Field

from cofy.api import Referable
from cofy.modules.timeseries import TimeseriesModule
from cofy.modules.timeseries.module import TimeseriesModuleSettings

from .source import RatioSource, RatioSourceSettings

if TYPE_CHECKING:
    # Published at runtime by finalize(); the base class is the static stand-in.
    AnyRatioSourceSettings = RatioSourceSettings


class SimultaneityModuleSettings(TimeseriesModuleSettings):
    type: Literal["simultaneity"] = "simultaneity"
    source: Annotated["AnyRatioSourceSettings", Referable("source", family=RatioSourceSettings)] = Field(
        description="Where the simultaneity comes from."
    )


class SimultaneityModule(TimeseriesModule[RatioSource], settings=SimultaneityModuleSettings):
    type: str = "simultaneity"
    type_description: str = "Serves production as a percentage of consumption at the same time, as a time series."
