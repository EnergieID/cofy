from typing import Literal

import httpx

from cofy.api import Integration, IntegrationSettings, SourceError

ELIA_BASE_URL = "https://opendata.elia.be/api/explore/v2.1/catalog/datasets"
# seconds; without one a hanging Elia blocks the request, and the cache lock held for it, indefinitely
ELIA_TIMEOUT = 30


class EliaIntegrationSettings(IntegrationSettings):
    type: Literal["elia"] = "elia"


class EliaIntegration(Integration, settings=EliaIntegrationSettings):
    """Elia's open data, with forecasts for the Belgian grid. It needs no account."""

    def client(self) -> httpx.AsyncClient:
        """A client of Elia's open data API."""
        return httpx.AsyncClient(base_url=ELIA_BASE_URL, timeout=ELIA_TIMEOUT)

    @staticmethod
    async def export(client: httpx.AsyncClient, dataset: str, **params) -> list[dict]:
        """One dataset's export API, as its rows."""
        response = await client.get(f"/{dataset}/exports/json", params=params)
        response.raise_for_status()
        return response.json()

    async def check(self) -> bool:
        async with self.client() as client:
            try:
                response = await client.get("/ods210")
                response.raise_for_status()
            except httpx.HTTPError as exc:
                raise SourceError("Elia's open data couldn't be reached.") from exc
        return True
