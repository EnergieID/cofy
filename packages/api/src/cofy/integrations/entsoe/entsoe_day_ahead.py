import asyncio
import datetime as dt
from typing import Annotated, Literal, cast

import pandas as pd
import requests
from fastapi.params import Query
from pydantic import Field

from cofy.api import IntegrationRef, ValidationFailedError, integration_field, is_transient, retry
from cofy.modules.tariff import TariffSource, TariffSourceSettings
from cofy.modules.timeseries import CacheSettings, ISODuration, Timeseries, Unit
from entsoe.exceptions import NoMatchingDataError

from .integration import EntsoeIntegration, EntsoeIntegrationSettings

# ENTSO-E answers 5xx or hangs now and then; a failed request is retried this many times, with a delay doubling
# from this many seconds
ENTSOE_ATTEMPTS = 3
ENTSOE_RETRY_DELAY = 2.0


class EntsoeDayAheadTariffSourceSettings(TariffSourceSettings):
    type: Literal["entsoe_day_ahead"] = "entsoe_day_ahead"
    integration: IntegrationRef[EntsoeIntegrationSettings] = integration_field(
        "The ENTSO-E integration to read prices with."
    )
    country_code: str | None = Field(
        None, description="The bidding zone, e.g. BE or NL. When empty, each request picks one, BE by default."
    )


class EntsoeDayAheadTariffSource(TariffSource, settings=EntsoeDayAheadTariffSourceSettings):
    """Day-ahead electricity prices of a bidding zone, from ENTSO-E."""

    def __init__(
        self, integration: EntsoeIntegration, country_code: str | None = None, cache: CacheSettings | None = None
    ):
        super().__init__(cache=cache)
        self.country_code = country_code
        self.client = integration.client

    async def _fetch_timeseries(
        self,
        start: dt.datetime,
        end: dt.datetime,
        resolution: ISODuration = dt.timedelta(minutes=15),
        country_code: str | None = None,
        **kwargs,
    ) -> Timeseries:
        if resolution != dt.timedelta(minutes=15):
            raise ValidationFailedError(
                "Only 15-minute resolution is supported for EntsoeDayAheadTariffSource", loc=("query", "resolution")
            )

        country_code = country_code or self.country_code
        if country_code is None:
            raise ValidationFailedError("country_code must be provided", loc=("query", "country_code"))

        def query() -> pd.Series | pd.DataFrame:
            # entsoe-py raises the HTTP errors of the requests library it uses
            return self.client.query_day_ahead_prices(
                country_code=country_code,
                start=cast(pd.Timestamp, pd.Timestamp(start)),
                end=cast(pd.Timestamp, pd.Timestamp(end)),
            )

        try:
            series = await asyncio.to_thread(
                retry,
                query,
                what=f"ENTSO-E day-ahead prices for {country_code}",
                attempts=ENTSOE_ATTEMPTS,
                base_delay=ENTSOE_RETRY_DELAY,
                retry_on=(requests.RequestException,),
                retry_if=is_transient,
            )
            # older dates may return hourly data, so we need to resample to 15-minute intervals
            series = series.resample("15min").ffill()

        except NoMatchingDataError:
            series = pd.Series(dtype=float)
        df = series.to_frame().reset_index().rename(columns={"index": "timestamp", 0: "value"})
        df["timestamp"] = pd.to_datetime(df["timestamp"])
        return Timeseries(frame=df, metadata={"unit": Unit.EUR_PER_MWH})

    @property
    def supported_resolutions(self) -> list[str]:
        return ["PT15M"]

    @property
    def max_age(self) -> dt.timedelta:
        return dt.timedelta(hours=1)

    @property
    def extra_args(self) -> dict:
        if self.country_code is not None:
            return {}

        return {
            "country_code": Annotated[
                str,
                Field(Query(default="BE", description="Country code for ENTSOE")),
            ]
        }
