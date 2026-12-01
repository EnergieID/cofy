from abc import ABC, abstractmethod
from typing import Literal

from fastapi import Response
from fastapi.responses import JSONResponse

from cofy.api import BaseSettingsModel, FromSettingsMixin

from .model import Timeseries


class TimeseriesFormatSettings(BaseSettingsModel):
    type: Literal["timeseries"] = "timeseries"


class TimeseriesFormat(FromSettingsMixin, ABC, settings=TimeseriesFormatSettings, abstract=True):
    @abstractmethod
    def format(self, timeseries: Timeseries) -> object:
        """Format the timeseries data into a Response object."""

    @property
    @abstractmethod
    def ReturnType(self) -> type:
        """Return the Response type for this format."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Return the name of the format."""

    @property
    def responses(self) -> dict:
        """Return the OpenAPI response schema for this format."""
        return {
            200: {
                "model": self.ReturnType,
                "description": f"Timeseries data in {self.name} format",
            }
        }

    @property
    def response_class(self) -> type[Response]:
        """Return the response class for this format."""
        return JSONResponse


class GenericTimeseriesFormatSettings(TimeseriesFormatSettings):
    type: Literal["generic_timeseries_format"] = "generic_timeseries_format"


class GenericTimeseriesFormat(TimeseriesFormat, ABC, settings=GenericTimeseriesFormatSettings, abstract=True):
    """A format that fits any timeseries."""

    def for_columns(self, columns: dict[str, str], units: dict[str, str] | None = None) -> "GenericTimeseriesFormat":
        """This format for a timeseries with these columns next to `timestamp`, each with a description and unit."""
        return self
