import asyncio
import datetime as dt
import json
from functools import cached_property
from typing import Literal
from urllib.parse import urljoin

import polars as pl
import requests
from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.service_account import IDTokenCredentials
from pydantic import BaseModel, Field

from cofy.api import IntegrationRef, SourceUnauthorizedError, integration_field
from cofy.modules.simultaneity import NetVolumeSource, NetVolumeSourceSettings
from cofy.modules.timeseries import CacheSettings, ISODuration, Timeseries

from .integration import AccIntegration, AccIntegrationSettings

ACC_TARGET_AUDIENCE = "connection-usage"
# seconds; without one a hanging EvO service blocks the request, and the cache lock held for it, indefinitely
ACC_TIMEOUT = 30


class AccForecastSettings(NetVolumeSourceSettings):
    type: Literal["acc_forecast"] = "acc_forecast"
    ean: str = Field(description="The EAN code of the connection to forecast.")
    integration: IntegrationRef[AccIntegrationSettings] = integration_field(
        "The ACC integration to read forecasts with."
    )


class AccForecast(BaseModel):
    delivery_start: dt.datetime
    amount_kwh: float


class AccForecastPage(BaseModel):
    data: list[AccForecast]
    next: str | None = None


class AccForecastSource(NetVolumeSource, settings=AccForecastSettings):
    """Forecast net volumes of a connection, from the EvO (Energie van Ons) forecast API."""

    def __init__(self, ean: str, integration: AccIntegration, cache: CacheSettings | None = None) -> None:
        """Net forecasted consumption (positive) or production (negative) in kWh per quarter-hour for one EAN, from EvO's Connection Usage Service.

        Args:
            ean: EAN18 code of the connection.
            integration: The ACC integration, with the service account EvO provided.
            cache: Cache what this source fetches, see `TimeseriesSource`.
        """
        super().__init__(cache=cache)
        if not ean:
            raise ValueError("EAN must be provided")

        self.ean = ean
        self.base_url = integration.base_url.rstrip("/")
        self._service_account = integration.credentials

    @cached_property
    def credentials(self) -> IDTokenCredentials:
        # built on first use, so a misconfigured source fails its requests rather than app startup
        try:
            return IDTokenCredentials.from_service_account_info(
                json.loads(self._service_account), target_audience=ACC_TARGET_AUDIENCE
            )
        except ValueError as exc:
            raise SourceUnauthorizedError("The service account key for EvO isn't a valid one.") from exc

    def _get(self, url: str, params: dict | None = None) -> AccForecastPage:
        if not self.credentials.valid:
            try:
                self.credentials.refresh(Request())
            except RefreshError as exc:
                # one that can't be retried is the key being refused, not the token service being unreachable
                if exc.retryable:
                    raise
                raise SourceUnauthorizedError("The service account key for EvO was refused.") from exc

        response = requests.get(
            url,
            params=params,
            headers={"Authorization": f"Bearer {self.credentials.token}"},
            timeout=ACC_TIMEOUT,
        )
        response.raise_for_status()
        return AccForecastPage.model_validate(response.json())

    def _fetch_all(self, start: dt.datetime, end: dt.datetime) -> list[AccForecast]:
        page = self._get(
            f"{self.base_url}/v1/connections/{self.ean}/forecasts",
            {"from_dt": start.isoformat(), "to_dt": end.isoformat()},
        )
        forecasts = list(page.data)
        while page.next:
            page = self._get(urljoin(self.base_url, page.next))
            forecasts.extend(page.data)
        return forecasts

    async def _fetch_timeseries(
        self,
        start: dt.datetime,
        end: dt.datetime,
        resolution: ISODuration,
        **kwargs,
    ) -> Timeseries:
        forecasts = await asyncio.to_thread(self._fetch_all, start, end)
        frame = pl.DataFrame(
            {
                "timestamp": [f.delivery_start for f in forecasts],
                "value": [f.amount_kwh for f in forecasts],
            },
            schema={"timestamp": pl.Datetime(time_zone="UTC"), "value": pl.Float64},
        )
        return Timeseries(frame=frame, metadata={"unit": "kWh"})

    @property
    def supported_resolutions(self) -> list[str]:
        return ["PT15M"]
