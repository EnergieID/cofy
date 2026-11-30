import asyncio
from typing import Literal

from pydantic import Field

from cofy.api import Integration, IntegrationSettings, Secret, SourceError

from .client import EVO_BASE_URL, EvoClient


class EvoIntegrationSettings(IntegrationSettings):
    type: Literal["evo"] = "evo"
    credentials: Secret = Field(description="The service account key, in JSON, that EvO (Energie van Ons) provided.")
    base_url: str = Field(
        EVO_BASE_URL,
        description="The address of EvO's Connection Usage Service. Only change it to use another environment.",
        json_schema_extra={"x-advanced": True},
    )


class EvoIntegration(Integration, settings=EvoIntegrationSettings):
    """EvO (Energie van Ons), with the measured and forecast energy of its connections."""

    def __init__(self, credentials: str, base_url: str = EVO_BASE_URL):
        # One client for every source reading from this account, so they share its token.
        self.client = EvoClient(credentials, base_url)

    async def check(self) -> bool:
        try:
            await asyncio.to_thread(self.client.token)
        except SourceError:
            raise
        except Exception as exc:
            raise SourceError("EvO's token service couldn't be reached.") from exc
        return True
