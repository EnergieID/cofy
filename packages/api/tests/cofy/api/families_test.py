"""The asset families: capabilities are valid on their own, and each family has a sane nothing-commands-it default."""

import pytest
from pydantic import TypeAdapter, ValidationError

from cofy.api.families import (
    BatteryCapability,
    BatterySetpoint,
    Capability,
    PowerLimit,
    PowerLimitCapability,
    Stage,
    StageCapability,
    default_state,
)

CAPABILITY = TypeAdapter(Capability)


def test_a_staged_capability_must_include_its_off_stage():
    """Stage 0 is off: without it, nothing-commands-it would leave the asset running."""
    with pytest.raises(ValidationError, match="must include 0"):
        CAPABILITY.validate_python({"kind": "stage", "stages": [1, 2, 3]})


def test_the_default_state_is_normal_operation_per_family():
    assert default_state(PowerLimitCapability()) == PowerLimit(percent=100)
    assert default_state(StageCapability(stages=[0, 1, 2, 3, 4])) == Stage(stage=0)
    assert default_state(BatteryCapability(max_charge_kw=500, max_discharge_kw=500)) == BatterySetpoint(
        mode="idle", power_kw=0
    )
