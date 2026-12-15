"""The legacy relay asset: prefix validation, adoption by its integration, refusal elsewhere."""

import pytest
from pydantic import ValidationError

from cofy.api import CofyAPI
from cofy.integrations.powermine import LegacyRelaySettings, PowerMineIntegration
from cofy.modules.discovery import discover_all_types

discover_all_types()

POWERMINE = {
    "type": "powermine",
    "host": "broker.legacy.local",
    "username": "acme-listen",
    "password": {"value": "pw"},
    "signal_sources": ["sig-1/PUB/CH1"],
}


def test_prefixes_are_single_level_names():
    with pytest.raises(ValidationError):
        LegacyRelaySettings.model_validate({"type": "legacy_relay", "name": "a", "prefixes": ["ok-1", "bad/#"]})
    with pytest.raises(ValidationError):
        LegacyRelaySettings.model_validate({"type": "legacy_relay", "name": "a", "prefixes": []})
    ok = LegacyRelaySettings.model_validate({"type": "legacy_relay", "name": "a", "prefixes": ["aabb", "shelly-1"]})
    assert ok.prefixes == ["aabb", "shelly-1"]


def test_signal_sources_are_literal_topics():
    from cofy.integrations.powermine import PowerMineSettings

    with pytest.raises(ValidationError):
        PowerMineSettings.model_validate({**POWERMINE, "signal_sources": ["a/#"]})
    with pytest.raises(ValidationError):
        PowerMineSettings.model_validate({**POWERMINE, "signal_sources": ["+"]})
    assert PowerMineSettings.model_validate(POWERMINE).signal_sources == ["sig-1/PUB/CH1"]


def test_a_legacy_relay_resolves_onto_its_integration():
    app = CofyAPI.create(
        {
            "type": "cofy_api",
            "integrations": [POWERMINE],
            "assets": [{"type": "legacy_relay", "name": "pv-1", "prefixes": ["aabbccddeeff"]}],
            "modules": [
                {
                    "type": "dispatch",
                    "groups": [
                        {
                            "name": "g",
                            "assets": [{"type": "asset", "name": "pv-1"}],
                            "strategy": {
                                "type": "threshold",
                                "signal": "p50",
                                "below": -50,
                                "active": {"kind": "power_limit", "percent": 0},
                                "inactive": {"kind": "power_limit", "percent": 100},
                            },
                        }
                    ],
                }
            ],
        }
    )
    powermine = next(i for i in app.integrations if isinstance(i, PowerMineIntegration))
    relay = powermine.assets[0]
    assert relay.name == "pv-1" and relay.integration is powermine
    assert relay.capability().kind == "power_limit"
    assert relay.state_filters() == ["aabbccddeeff/#"]
    assert powermine.signal_series_id("sig-1/PUB/CH1") == "powermine/signal/sig-1%2FPUB%2FCH1"


def test_a_legacy_relay_on_another_integration_is_refused():
    from typing import Literal

    from cofy.api import Integration, IntegrationSettings

    class OtherSettings(IntegrationSettings):
        type: Literal["other_pm"] = "other_pm"

    class Other(Integration, settings=OtherSettings):
        pass

    with pytest.raises(ValidationError, match="powermine"):
        CofyAPI.create(
            {
                "type": "cofy_api",
                "integrations": [{"type": "other_pm"}],
                "assets": [{"type": "legacy_relay", "name": "pv-1", "prefixes": ["aabb"]}],
                "modules": [],
            }
        )


def test_signal_series_ids_cannot_collide():
    from cofy.integrations.powermine import PowerMineSettings

    integration = PowerMineSettings.model_validate(
        {"type": "powermine", "host": "h", "username": "u", "password": {"value": "p"}}
    ).convert()
    integration.name = "powermine"  # set when resolved from settings
    assert integration.signal_series_id("a/b") != integration.signal_series_id("a.b")
    assert integration.signal_series_id("a/b") == "powermine/signal/a%2Fb"


def test_at_most_four_prefixes():
    with pytest.raises(ValidationError):
        LegacyRelaySettings.model_validate(
            {"type": "legacy_relay", "name": "a", "prefixes": ["p1", "p2", "p3", "p4", "p5"]}
        )
