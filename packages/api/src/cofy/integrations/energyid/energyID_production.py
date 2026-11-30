import asyncio
import datetime as dt
from typing import Literal

import polars as pl
import requests
from isodate import strftime
from pydantic import BaseModel, Field

from cofy.api import IntegrationRef, ValidationFailedError, integration_field
from cofy.modules.production import ProductionSource, ProductionSourceSettings
from cofy.modules.timeseries import CacheSettings, ISODuration, Timeseries

from .integration import EnergyIDIntegration, EnergyIDIntegrationSettings


class EnergyIDProductionSettings(ProductionSourceSettings):
    type: Literal["energyid_production"] = "energyid_production"
    integration: IntegrationRef[EnergyIDIntegrationSettings] = integration_field(
        "The EnergyID integration to read the record with."
    )
    record_id: str = Field(description="The ID of the EnergyID record whose production to serve.")


class EnergyIDDataPoint(BaseModel):
    timestamp: str
    total: float


class EnergyIDValueEntry(BaseModel):
    data: list[EnergyIDDataPoint]
    unit: str = "unknown"


class EnergyIDResponse(BaseModel):
    value: list[EnergyIDValueEntry]


class EnergyIDProduction(ProductionSource, settings=EnergyIDProductionSettings):
    """Production of a meter, from an EnergyID record."""

    SUPPORTED_RESOLUTIONS: list[str] = ["PT5M", "PT15M", "PT1H", "P1D", "P7D", "P1M", "P1Y"]

    def __init__(self, integration: EnergyIDIntegration, record_id: str, cache: CacheSettings | None = None) -> None:
        super().__init__(cache=cache)
        if not record_id:
            raise ValueError("Record ID must be provided")

        self.headers = integration.headers
        self.record_id = record_id

    async def _fetch_timeseries(
        self,
        start: dt.datetime,
        end: dt.datetime,
        resolution: ISODuration,
        **kwargs,
    ) -> Timeseries:
        start_date = start.date().isoformat()
        end_date = end.date().isoformat()
        resolution_iso = strftime(resolution, format="P%P")

        if resolution_iso not in self.SUPPORTED_RESOLUTIONS:
            raise ValidationFailedError(
                f"Resolution {resolution_iso} is not supported. "
                f"Supported resolutions are: {', '.join(self.SUPPORTED_RESOLUTIONS)}",
                loc=("query", "resolution"),
            )

        respone = await asyncio.to_thread(
            requests.get,
            f"https://api.energyid.eu/api/v1/records/{self.record_id}/data/energyProduction?start={start_date}&end={end_date}&interval={resolution_iso}",
            headers=self.headers,
        )
        respone.raise_for_status()

        parsed = EnergyIDResponse.model_validate(respone.json())
        entry = parsed.value[0]

        data = [
            {
                "timestamp": dt.datetime.fromisoformat(point.timestamp),
                "value": point.total,
            }
            for point in entry.data
        ]
        return Timeseries(
            frame=pl.DataFrame(data),
            metadata={"unit": entry.unit},
        )

    @property
    def supported_resolutions(self) -> list[str]:
        return self.SUPPORTED_RESOLUTIONS
