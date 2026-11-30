from typing import Literal

from pydantic import Field

from cofy.api import Integration, IntegrationSettings, Secret


class EnergyIDIntegrationSettings(IntegrationSettings):
    type: Literal["energyid"] = "energyid"
    api_key: Secret = Field(description="An EnergyID API key with access to the records to read.")


class EnergyIDIntegration(Integration, settings=EnergyIDIntegrationSettings):
    """EnergyID, with the meter data of its records."""

    def __init__(self, api_key: str):
        if not api_key:
            raise ValueError("API key must be provided")
        self.headers = {"Authorization": f"apikey {api_key}"}
