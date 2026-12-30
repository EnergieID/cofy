from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any, Literal

from pydantic import Field, model_validator

from cofy.api import Integration, IntegrationSettings, Secret, SourceError

from .client import EVO_BASE_URL, EvoClient

EVO_SETUP_TYPE = "evo_setup"
"""The `type` tag of the evo setup settings, filled in on the integration's `setup` when omitted."""


if TYPE_CHECKING:
    # Published at runtime by finalize() when the package providing the evo setup is installed; until then the
    # setup is accepted as a plain mapping, which nothing here reads.
    AnyEvoSetupSettings = Any
else:
    AnyEvoSetupSettings = dict[str, Any]


class EvoIntegrationSettings(IntegrationSettings):
    type: Literal["evo"] = "evo"
    credentials: Secret = Field(description="The service account key, in JSON, that EvO (Energie van Ons) provided.")
    setup: AnyEvoSetupSettings | None = Field(
        None,
        description="The community's connections and how they share what they produce, over time, with the tariffs "
        "of each dataset of the matched volumes.",
    )
    base_url: str = Field(
        EVO_BASE_URL,
        description="The address of EvO's Connection Usage Service. Only change it to use another environment.",
        json_schema_extra={"x-advanced": True},
    )

    @model_validator(mode="before")
    @classmethod
    def _fill_in_the_setup_type(cls, data: Any) -> Any:
        if isinstance(data, dict) and isinstance(data.get("setup"), dict) and "type" not in data["setup"]:
            data = {**data, "setup": {"type": EVO_SETUP_TYPE, **data["setup"]}}
        return data


class EvoIntegration(Integration, settings=EvoIntegrationSettings):
    """EvO (Energie van Ons), with the measured and forecast energy of its connections."""

    def __init__(self, credentials: str, base_url: str = EVO_BASE_URL, setup: Any = None):
        # One client for every source reading from this account, so they share its token.
        self.client = EvoClient(credentials, base_url)
        # The community's setup, built from the `setup` settings where a package providing them is installed.
        self.setup = setup

    async def check(self) -> bool:
        try:
            await asyncio.to_thread(self.client.token)
        except SourceError:
            raise
        except Exception as exc:
            raise SourceError("EvO's token service couldn't be reached.") from exc
        return True
