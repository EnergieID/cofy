from datetime import datetime
from typing import Literal, TypeVar

from pydantic import BaseModel

from cofy.api.directive_steps import DIRECTIVE_STEPS, DirectiveSteps  # noqa: F401  (re-exported)
from cofy.modules.timeseries import BaseJSONFormat, TimeseriesFormatSettings

from ..format import DirectiveSeriesFormat

MetadataType = TypeVar("MetadataType", bound=BaseModel)


class DirectiveRecord(BaseModel):
    timestamp: datetime
    value: DirectiveSteps


class DirectiveFormatSettings(TimeseriesFormatSettings):
    type: Literal["directive"] = "directive"


class DirectiveFormat(
    BaseJSONFormat[DirectiveRecord, MetadataType], DirectiveSeriesFormat, settings=DirectiveFormatSettings
):
    """Directives as JSON, a step from -- to ++ per timestamp."""

    def __init__(self, MT: type[MetadataType] | None = None):
        super().__init__(DT=DirectiveRecord, MT=MT)
