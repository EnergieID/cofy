"""Test doubles for dispatcher tests: a device integration and a power-limit asset on it."""

from typing import Literal

from cofy.api import AssetSettings, Integration, IntegrationRef, IntegrationSettings, PowerLimitAsset, integration_field


class StubDeviceSettings(IntegrationSettings):
    type: Literal["test_device"] = "test_device"


class StubDevice(Integration, settings=StubDeviceSettings):
    """A test device integration, standing in for the broker integration of a later chunk."""

    __test__ = False


class StubRelaySettings(AssetSettings):
    type: Literal["test_relay"] = "test_relay"
    integration: IntegrationRef[StubDeviceSettings] = integration_field("The device integration this relay is on.")


class StubRelay(PowerLimitAsset, settings=StubRelaySettings):
    """A test asset of the power-limit family."""

    __test__ = False

    def __init__(self, name, integration=None, fallback="device", fallback_waiver=None):
        super().__init__(name, integration, fallback, fallback_waiver)
