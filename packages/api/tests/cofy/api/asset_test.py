from typing import Literal

import pytest
from pydantic import TypeAdapter, ValidationError

from cofy.api import (
    Asset,
    AssetSettings,
    CofyAPI,
    Integration,
    IntegrationRef,
    IntegrationSettings,
    finalize,
    integration_field,
    integration_of,
)
from cofy.api.asset import Fallback
from cofy.api.cofy_api import CofyAPISettings
from cofy.integrations.demo import DemoIntegrationSettings
from cofy.modules.discovery import discover_installed_types

discover_installed_types()


class StubDeviceSettings(IntegrationSettings):
    """A test device integration, standing in for the broker integrations chunk 8 brings."""

    type: Literal["test_device"] = "test_device"


class StubDevice(Integration, settings=StubDeviceSettings):
    """A test device integration."""


class PowerLimitAssetSettings(AssetSettings):
    """Settings of the test power-limit family member."""

    type: Literal["test_relay"] = "test_relay"
    integration: IntegrationRef[StubDeviceSettings] = integration_field("The device integration this relay is on.")
    rated_kw: float | None = None


class StubRelay(Asset, settings=PowerLimitAssetSettings):
    """A test asset of the power-limit family."""

    def __init__(self, name, integration=None, fallback="device", fallback_waiver=None, rated_kw=None):
        super().__init__(name, integration, fallback, fallback_waiver)
        self.rated_kw = rated_kw


class StubCloudAssetSettings(AssetSettings):
    """A test asset on a cloud API that cannot release: its fallback is nowhere."""

    type: Literal["test_cloud"] = "test_cloud"
    integration: IntegrationRef[StubDeviceSettings] = integration_field("The device integration this asset is on.")
    fallback: Fallback = "nowhere"


class StubCloudAsset(Asset, settings=StubCloudAssetSettings):
    """A test asset whose fallback is enforced nowhere."""


def config(assets: list[dict], integrations: list[dict] | None = None) -> dict:
    return {"type": "cofy_api", "modules": [], "integrations": integrations or [], "assets": assets}


def asset(payload: dict):
    """Validate *payload* as the configuration would: one of the registered asset types."""
    return TypeAdapter(AssetSettings.union_type()).validate_python(payload)


def test_an_asset_type_is_offered_by_the_integration_its_settings_read_from():
    assert integration_of(PowerLimitAssetSettings) == "test_device"
    assert integration_of(StubCloudAssetSettings) == "test_device"
    # A type of another family, for contrast.
    assert integration_of(DemoIntegrationSettings) is None


def test_an_asset_takes_the_integration_named_after_its_type_by_default():
    finalize()
    settings = asset({"type": "test_relay", "name": "pv-depot", "rated_kw": 250})

    assert settings.integration.name == "test_device"


def test_an_asset_builds_with_the_integration_it_is_on():
    finalize()
    settings = asset(
        {
            "type": "test_relay",
            "name": "pv-depot",
            "integration": {"name": "site-broker"},
        }
    )

    from cofy.api.references import resolving

    with resolving([], [StubDeviceSettings(type="test_device", name="site-broker")], [settings]):
        built = settings.convert()

    assert isinstance(built, StubRelay)
    assert built.name == "pv-depot"
    assert isinstance(built.integration, StubDevice)


def test_a_config_holding_assets_validates_and_round_trips():
    finalize()
    settings = CofyAPISettings.model_validate(
        config([{"type": "test_relay", "name": "pv-depot", "rated_kw": 250}], [{"type": "test_device"}])
    )

    dumped = settings.model_dump(
        mode="json", exclude_none=True, exclude_unset=True, polymorphic_serialization=True, round_trip=True
    )
    assert CofyAPISettings.model_validate(dumped) == settings


@pytest.mark.parametrize(
    ("assets", "integrations", "message"),
    [
        ([{"type": "test_relay", "name": "pv"}], [], "unknown integration 'test_device'"),
        (
            [{"type": "test_relay", "name": "pv"}],
            [{"type": "demo", "name": "test_device"}],
            "Integration 'test_device' is a demo, where a test_device is expected",
        ),
        (
            [
                {"type": "test_relay", "name": "pv"},
                {"type": "test_cloud", "name": "pv"},
            ],
            [{"type": "test_device"}],
            "Asset name 'pv' is used more than once",
        ),
    ],
    ids=["missing_integration", "other_type", "duplicate_name"],
)
def test_an_asset_must_fit_the_integrations_there_are(assets, integrations, message):
    finalize()
    with pytest.raises(ValidationError, match=message):
        CofyAPISettings.model_validate(config(assets, integrations))


def test_the_fallback_default_comes_from_the_type_and_the_asset_records_another():
    finalize()
    relay = asset({"type": "test_relay", "name": "pv"})
    cloud = asset({"type": "test_cloud", "name": "turbine"})
    behind_agent = asset({"type": "test_cloud", "name": "turbine", "fallback": "site"})

    assert relay.fallback == "device"
    assert cloud.fallback == "nowhere"
    assert behind_agent.fallback == "site"


@pytest.mark.parametrize(
    ("fallback", "waiver", "expected"),
    [
        ("device", None, True),
        ("site", None, True),
        ("nowhere", None, False),
        ("nowhere", "the site agent is planned for March", True),
        ("nowhere", "", False),
        ("nowhere", "   ", False),
    ],
    ids=["device", "site", "nowhere_refused", "nowhere_waived", "nowhere_empty_waiver", "nowhere_blank_waiver"],
)
def test_an_asset_only_leaves_its_default_with_a_fallback_or_a_waiver(fallback, waiver, expected):
    assert StubCloudAsset("turbine", fallback=fallback, fallback_waiver=waiver).may_leave_default is expected


def test_an_empty_or_blank_waiver_is_not_a_waiver():
    with pytest.raises(ValidationError):
        asset({"type": "test_cloud", "name": "turbine", "fallback": "nowhere", "fallback_waiver": ""})
    with pytest.raises(ValidationError):
        asset({"type": "test_cloud", "name": "turbine", "fallback": "nowhere", "fallback_waiver": "  "})


def test_a_config_with_assets_builds_an_api():
    cofy = CofyAPI.create(
        config([{"type": "test_relay", "name": "pv-depot", "rated_kw": 250}], [{"type": "test_device"}])
    )

    assert cofy.title == "COFY API"
