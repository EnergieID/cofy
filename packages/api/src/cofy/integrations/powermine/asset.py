"""The legacy relay asset type the powermine integration offers: today's ELAN and Shelly devices.

Protocol addresses are fields of the asset, not of the integration: each device announces under one or
more topic roots (an ELAN's MAC prefix, a Shelly's device id - the POC allowed up to four identifiers
per device), listed as `prefixes` and normalised here into the subscriptions the shadow channel reads.
"""

from typing import Literal

from pydantic import Field, field_validator

from cofy.api import AssetSettings, IntegrationRef, integration_field
from cofy.api.asset import Fallback
from cofy.api.families import PowerLimitAsset

from .integration import PowerMineIntegration, PowerMineSettings
from .topics import check_name, device_filter


class LegacyRelaySettings(AssetSettings):
    type: Literal["legacy_relay"] = "legacy_relay"

    integration: IntegrationRef[PowerMineSettings] = integration_field(
        "The powermine integration this device is reached through."
    )
    prefixes: list[str] = Field(
        min_length=1,
        max_length=4,
        description="The topic roots the device announces under - its ELAN MAC prefix, its Shelly device id; "
        "up to four, as the legacy fleet used. Each is one MQTT level, never a wildcard.",
    )

    @field_validator("prefixes")
    @classmethod
    def _prefixes_are_single_levels(cls, prefixes: list[str]) -> list[str]:
        return [check_name(prefix) for prefix in prefixes]

    def resolve(self) -> "LegacyRelay":
        asset = self.convert()
        if isinstance(asset.integration, PowerMineIntegration):
            asset.integration.adopt(asset)
        return asset


class LegacyRelay(PowerLimitAsset, settings=LegacyRelaySettings):
    """A device on the legacy PowerMine broker (an ELAN or Shelly relay): what it can be told is a power limit."""

    def __init__(
        self,
        name: str,
        integration: PowerMineIntegration | None = None,
        prefixes: list[str] | None = None,
        fallback: Fallback = "device",
        fallback_waiver: str | None = None,
    ):
        super().__init__(name, integration, fallback, fallback_waiver)
        self.prefixes = list(prefixes or [])

    def state_filters(self) -> list[str]:
        """The subscriptions that read this device's traffic: everything under each of its roots."""
        return [device_filter(prefix) for prefix in self.prefixes]
