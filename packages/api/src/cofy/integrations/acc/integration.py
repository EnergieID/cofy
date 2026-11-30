from typing import Literal

from pydantic import Field

from cofy.api import Integration, IntegrationSettings, Secret

ACC_BASE_URL = "https://connection-usage-service-prd-730943142752.europe-west1.run.app"


class AccIntegrationSettings(IntegrationSettings):
    type: Literal["acc"] = "acc"
    credentials: Secret = Field(description="The service account key, in JSON, that EvO (Energie van Ons) provided.")
    base_url: str = Field(
        ACC_BASE_URL,
        description="The address of EvO's Connection Usage Service. Only change it to use another environment.",
        json_schema_extra={"x-advanced": True},
    )


class AccIntegration(Integration, settings=AccIntegrationSettings):
    """The legacy ACC forecasts of EvO (Energie van Ons), until they are removed."""

    def __init__(self, credentials: str, base_url: str = ACC_BASE_URL):
        self.credentials = credentials
        self.base_url = base_url
