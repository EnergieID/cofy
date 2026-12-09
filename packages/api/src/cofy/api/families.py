"""Asset families: what an asset can be told, and the desired states a strategy may ask of it.

A family is an abstract `Asset` base its types subclass, the way source types subclass a source family. Each family
knows the shape of its desired state, what its capability accepts, and the state it falls back to when nothing
commands the asset.
"""

from __future__ import annotations

from typing import Annotated, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .asset import Asset


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# --- desired states: the only thing a strategy may produce ------------------------------------------------------


class PowerLimit(Frozen):
    """Produce at most a share of the rated power."""

    kind: Literal["power_limit"] = "power_limit"
    percent: float


class Stage(Frozen):
    """Run at one of the asset's discrete stages, stage 0 being off."""

    kind: Literal["stage"] = "stage"
    stage: int


class BatterySetpoint(Frozen):
    """Charge, discharge or idle at a power."""

    kind: Literal["battery"] = "battery"
    mode: Literal["charge", "discharge", "idle"]
    power_kw: float = Field(ge=0)


DesiredState = Annotated[PowerLimit | Stage | BatterySetpoint, Field(discriminator="kind")]


# --- capabilities: what an asset can actually take ---------------------------------------------------------------


class PowerLimitCapability(Frozen):
    kind: Literal["power_limit"] = "power_limit"
    min_percent: float = 0
    max_percent: float = 100


class StageCapability(Frozen):
    kind: Literal["stage"] = "stage"
    stages: list[int] = Field(min_length=1)

    @model_validator(mode="after")
    def _has_an_off_stage(self) -> StageCapability:
        # stage 0 is off: a capability without it has no state to fall back to, and the asset
        # would run whenever nothing commands it
        if 0 not in self.stages:
            raise ValueError("a staged asset's stages must include 0, the off state")
        return self


class BatteryCapability(Frozen):
    kind: Literal["battery"] = "battery"
    max_charge_kw: float
    max_discharge_kw: float


Capability = Annotated[PowerLimitCapability | StageCapability | BatteryCapability, Field(discriminator="kind")]


def check_state(state: DesiredState, capability: Capability) -> list[str]:
    """Problems with asking an asset with this capability for this state; empty when it can take it."""
    if state.kind != capability.kind:
        return [f"asks a {state.kind} state of an asset that takes {capability.kind}"]
    match state, capability:
        case PowerLimit(percent=percent), PowerLimitCapability(min_percent=low, max_percent=high):
            if not low <= percent <= high:
                return [f"asks a power limit of {percent:g} %, the asset takes {low:g}-{high:g} %"]
        case Stage(stage=stage), StageCapability(stages=stages):
            if stage not in stages:
                return [f"asks stage {stage}, the asset only has stages {stages}"]
        case BatterySetpoint(mode="charge", power_kw=kw), BatteryCapability(max_charge_kw=limit) if kw > limit:
            return [f"asks to charge {kw:g} kW, the asset charges at most {limit:g} kW"]
        case BatterySetpoint(mode="discharge", power_kw=kw), BatteryCapability(max_discharge_kw=limit) if kw > limit:
            return [f"asks to discharge {kw:g} kW, the asset discharges at most {limit:g} kW"]
        case BatterySetpoint(mode="idle", power_kw=kw), BatteryCapability() if kw != 0:
            return [f"asks to idle at {kw:g} kW"]
    return []


def default_state(capability: Capability) -> DesiredState:
    """The state an asset is in when nothing commands it: normal operation, per its family."""
    match capability:
        case PowerLimitCapability(max_percent=high):
            return PowerLimit(percent=high)
        case StageCapability():
            return Stage(stage=0)  # a capability always has 0, the off state
        case BatteryCapability():
            return BatterySetpoint(mode="idle", power_kw=0)


# --- the families -------------------------------------------------------------------------------------------------


class PowerLimitAsset(Asset, abstract=True):
    """Family: what it can be told is a power limit, as a share of its rating."""

    def capability(self) -> Capability:
        return PowerLimitCapability()


class StagedAsset(Asset, abstract=True):
    """Family: what it can be told is one of a fixed set of stages, stage 0 being off.

    The concrete type sets `stages`, from its settings or its nature.
    """

    stages: ClassVar[list[int]] = []

    def capability(self) -> Capability:
        return StageCapability(stages=list(self.stages))


class StorageAsset(Asset, abstract=True):
    """Family: what it can be told is a battery setpoint, charging or discharging at a power.

    The concrete type sets `max_charge_kw` and `max_discharge_kw`.
    """

    max_charge_kw: ClassVar[float] = 0.0
    max_discharge_kw: ClassVar[float] = 0.0

    def capability(self) -> Capability:
        return BatteryCapability(max_charge_kw=self.max_charge_kw, max_discharge_kw=self.max_discharge_kw)
