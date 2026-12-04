import asyncio
from typing import Literal, cast

import pandas as pd
from pydantic import Field

from cofy.api import Integration, IntegrationSettings, Secret, SourceError, SourceUnauthorizedError
from entsoe import EntsoePandasClient
from entsoe.exceptions import NoMatchingDataError


class EntsoeIntegrationSettings(IntegrationSettings):
    type: Literal["entsoe"] = "entsoe"
    api_key: Secret = Field(description="An ENTSO-E Transparency Platform API key.")


class EntsoeIntegration(Integration, settings=EntsoeIntegrationSettings):
    """ENTSO-E's Transparency Platform, with European electricity market data such as day-ahead prices."""

    def __init__(self, api_key: str):
        if not api_key:
            raise ValueError("api_key must be provided")
        self.client = EntsoePandasClient(api_key=api_key)

    async def check(self) -> bool:
        end = cast(pd.Timestamp, pd.Timestamp.now(tz="UTC").floor("D"))
        start = cast(pd.Timestamp, end - pd.Timedelta(days=1))
        try:
            await asyncio.to_thread(self.client.query_day_ahead_prices, country_code="BE", start=start, end=end)
        except NoMatchingDataError:
            return True
        except Exception as exc:
            # entsoe-py raises the HTTP error of the requests library it uses
            if getattr(getattr(exc, "response", None), "status_code", None) == 401:
                raise SourceUnauthorizedError("ENTSO-E refused the API key.") from exc
            raise SourceError("ENTSO-E couldn't be reached.") from exc
        return True
