from typing import Literal

import httpx
from pydantic import Field

from cofy.api import Integration, IntegrationSettings, Secret, SourceError, SourceUnauthorizedError

NED_BASE_URL = "https://api.ned.nl/v1"
# seconds; without one a hanging NED blocks the request, and the cache lock held for it, indefinitely
NED_TIMEOUT = 30


class NedIntegrationSettings(IntegrationSettings):
    type: Literal["ned"] = "ned"
    api_key: Secret = Field(description="A Nationaal Energie Dashboard API key.")


class NedIntegration(Integration, settings=NedIntegrationSettings):
    """The Nationaal Energie Dashboard, with forecasts of Dutch production."""

    def __init__(self, api_key: str):
        if not api_key:
            raise ValueError("API key must be provided")
        self.api_key = api_key

    def client(self) -> httpx.AsyncClient:
        """A client of NED's API, authenticated with this integration's key."""
        return httpx.AsyncClient(
            base_url=NED_BASE_URL,
            headers={"X-AUTH-TOKEN": self.api_key, "Accept": "application/json"},
            timeout=NED_TIMEOUT,
        )

    async def check(self) -> bool:
        async with self.client() as client:
            try:
                response = await client.get("/utilizations", params={"itemsPerPage": 1})
            except httpx.HTTPError as exc:
                raise SourceError("NED couldn't be reached.") from exc
        # The key is checked before the query is, so any other answer from NED itself means the key works
        if response.status_code in (401, 403):
            raise SourceUnauthorizedError("NED refused the API key.")
        if response.is_server_error:
            raise SourceError(f"NED answered {response.status_code}.")
        return True
