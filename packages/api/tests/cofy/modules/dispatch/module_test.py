"""The module's own invariants: groups are named once, and every asset is commanded by one group only."""

import pytest

import tests.cofy.modules.dispatch.stubs as _stubs  # noqa: F401  (registers the dispatch stubs)
from cofy.api import CofyAPI
from tests.cofy.api.asset_test import StubDeviceSettings  # noqa: F401  (registers the test device)

THRESHOLD = {
    "type": "threshold",
    "signal": "p50",
    "below": -50,
    "active": {"kind": "power_limit", "percent": 0},
    "inactive": {"kind": "power_limit", "percent": 100},
}


def config(groups: list[dict], assets: list[dict] | None = None) -> dict:
    return {
        "type": "cofy_api",
        "integrations": [{"type": "test_device", "name": "broker"}],
        "assets": assets
        or [
            {"type": "test_power_relay", "name": "pv", "integration": {"name": "broker"}},
            {"type": "test_power_relay", "name": "wind", "integration": {"name": "broker"}},
        ],
        "modules": [{"type": "dispatch", "name": "default", "groups": groups}],
    }


def group(name: str, asset: str) -> dict:
    return {"type": "dispatch_group", "name": name, "assets": [{"type": "asset", "name": asset}], "strategy": THRESHOLD}


def test_a_group_name_must_be_unique():
    with pytest.raises(ValueError, match="more than once"):
        CofyAPI.create(config([group("a", "pv"), group("a", "wind")]))


def test_an_asset_is_commanded_by_one_group_only():
    """Two groups over one asset could give it contradictory states with no defined winner."""
    with pytest.raises(ValueError, match="'pv' is in more than one group"):
        CofyAPI.create(config([group("a", "pv"), group("b", "pv")]))


def test_two_groups_over_two_assets_are_fine():
    cofy = CofyAPI.create(config([group("a", "pv"), group("b", "wind")]))

    assert len(cofy.modules[0].groups) == 2
