"""The test device integration and asset types the assets tests configure, standing in for the broker integration
chunk 8 brings."""

from __future__ import annotations

from typing import Literal

from cofy.api import Asset, AssetSettings, Integration, IntegrationRef, IntegrationSettings, Secret, integration_field
from pydantic import BaseModel, ConfigDict


class StubDeviceSettings(IntegrationSettings):
    type: Literal["test_device"] = "test_device"


class StubDevice(Integration, settings=StubDeviceSettings):
    """A test device integration."""


class StubDeviceCredentials(BaseModel):
    """A device's credential on the asset, as the broker integration's DeviceCredentials."""

    model_config = ConfigDict(extra="forbid")

    username: str = ""
    password: Secret | None = None


class StubRelaySettings(AssetSettings):
    """A test power-limit asset on the test device integration."""

    type: Literal["test_relay"] = "test_relay"
    integration: IntegrationRef[StubDeviceSettings] = integration_field("The device integration this relay is on.")
    rated_kw: float | None = None
    credential: Secret | None = None
    """A per-device credential, to try the secrets handling on."""
    credentials: StubDeviceCredentials | None = None
    """A device's broker credentials, as cofy_broker's relay carries them."""


class StubRelay(Asset, settings=StubRelaySettings):
    """A test power-limit asset."""

    def __init__(
        self,
        name,
        integration=None,
        fallback="device",
        fallback_waiver=None,
        rated_kw=None,
        credential=None,
        credentials=None,
    ):
        super().__init__(name, integration, fallback, fallback_waiver)
        self.rated_kw = rated_kw
        self.credentials = credentials


class StubCloudAssetSettings(AssetSettings):
    """A test asset on a cloud API that cannot release: its fallback is nowhere."""

    type: Literal["test_cloud"] = "test_cloud"
    integration: IntegrationRef[StubDeviceSettings] = integration_field("The device integration this asset is on.")
    fallback: Literal["device", "site", "nowhere"] = "nowhere"


class StubCloudAsset(Asset, settings=StubCloudAssetSettings):
    """A test asset whose fallback is enforced nowhere."""


class StubGeneratedSettings(AssetSettings):
    """A test asset whose type generates a value on create, as a device credential would."""

    type: Literal["test_generated"] = "test_generated"
    integration: IntegrationRef[StubDeviceSettings] = integration_field("The device integration this asset is on.")
    generated: str | None = None

    def prepared_for_create(self, community: str) -> StubGeneratedSettings:
        if self.generated is None:
            return type(self).model_validate(
                {**self.model_dump(mode="json"), "generated": f"gen-{community}-{self.name}"}
            )
        return self


class StubGenerated(Asset, settings=StubGeneratedSettings):
    """A test asset with a generated field."""

    def __init__(self, name, integration=None, fallback="device", fallback_waiver=None, generated=None):
        super().__init__(name, integration, fallback, fallback_waiver)
        self.generated = generated
