"""Test doubles for dispatch tests: assets of each family, on the test device integration asset_test registers."""

from typing import ClassVar, Literal

from cofy.api import (
    AssetSettings,
    IntegrationRef,
    PowerLimitAsset,
    StagedAsset,
    StorageAsset,
    integration_field,
)

from ...api.asset_test import StubDeviceSettings


class TestRelaySettings(AssetSettings):
    type: Literal["test_power_relay"] = "test_power_relay"
    integration: IntegrationRef[StubDeviceSettings] = integration_field("The device integration this relay is on.")


class TestRelay(PowerLimitAsset, settings=TestRelaySettings):
    """A power-limit relay: curtailable to a share of its rating."""

    __test__ = False  # a stub, not a test class


class TestEboilerSettings(AssetSettings):
    type: Literal["test_eboiler"] = "test_eboiler"
    integration: IntegrationRef[StubDeviceSettings] = integration_field("The device integration this e-boiler is on.")


class TestEboiler(StagedAsset, settings=TestEboilerSettings):
    """A staged e-boiler: stages 0 to 4."""

    __test__ = False  # a stub, not a test class

    stages: ClassVar[list[int]] = [0, 1, 2, 3, 4]


class TestBatterySettings(AssetSettings):
    type: Literal["test_battery"] = "test_battery"
    integration: IntegrationRef[StubDeviceSettings] = integration_field("The device integration this battery is on.")


class TestBattery(StorageAsset, settings=TestBatterySettings):
    """A battery charging and discharging at most 500 kW."""

    __test__ = False  # a stub, not a test class

    max_charge_kw: ClassVar[float] = 500.0
    max_discharge_kw: ClassVar[float] = 500.0
