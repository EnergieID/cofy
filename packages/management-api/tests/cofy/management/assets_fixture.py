"""The test device integration and asset types the assets tests configure, standing in for the broker integration
chunk 8 brings."""

from __future__ import annotations

from typing import Literal

from cofy.api import Asset, AssetSettings, Integration, IntegrationRef, IntegrationSettings, Secret, integration_field


class TestDeviceSettings(IntegrationSettings):
    type: Literal["test_device"] = "test_device"


class TestDevice(Integration, settings=TestDeviceSettings):
    """A test device integration."""


class TestRelaySettings(AssetSettings):
    """A test power-limit asset on the test device integration."""

    type: Literal["test_relay"] = "test_relay"
    integration: IntegrationRef[TestDeviceSettings] = integration_field("The device integration this relay is on.")
    rated_kw: float | None = None
    credential: Secret | None = None
    """A per-device credential, to try the secrets handling on."""


class TestRelay(Asset, settings=TestRelaySettings):
    """A test power-limit asset."""

    def __init__(self, name, integration=None, fallback="device", fallback_waiver=None, rated_kw=None, credential=None):
        super().__init__(name, integration, fallback, fallback_waiver)
        self.rated_kw = rated_kw


class TestCloudAssetSettings(AssetSettings):
    """A test asset on a cloud API that cannot release: its fallback is nowhere."""

    type: Literal["test_cloud"] = "test_cloud"
    integration: IntegrationRef[TestDeviceSettings] = integration_field("The device integration this asset is on.")
    fallback: Literal["device", "site", "nowhere"] = "nowhere"


class TestCloudAsset(Asset, settings=TestCloudAssetSettings):
    """A test asset whose fallback is enforced nowhere."""
