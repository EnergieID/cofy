"""Strategies: from a signal's values at one moment to the desired state a group's assets should be in.

Each strategy is one of a few shapes a form can render, registered like any settings family so setups can add
their own. One boundary rule holds throughout, wherever a value meets a signal threshold: a value exactly on a
boundary belongs to the region above it - every threshold range is [lower, upper).
"""

import math
import operator
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from cofy.api import BaseSettingsModel, FromSettingsMixin, Referable
from cofy.api.directive_steps import DIRECTIVE_STEPS
from cofy.api.families import DesiredState

from .model import value_of

Op = Literal["<", "<=", ">", ">="]
OPS: dict[str, Callable[[float, float], bool]] = {
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
}


@dataclass(frozen=True)
class StrategyOutcome:
    """What a strategy answered for one moment: the state it asks for, why, and whether this was its active answer.

    `active` drives the next moment's hysteresis; strategies without one leave it False.
    """

    state: DesiredState
    reason: str
    active: bool = False


class Comparison(BaseModel):
    """`signal op value`, e.g. `p50 < 0`."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    signal: str = Field(min_length=1, description="The column of the signal this compares.")
    op: Op
    value: float = Field(allow_inf_nan=False)

    def holds(self, values: Mapping[str, float]) -> bool:
        return OPS[self.op](value_of(values, self.signal), self.value)

    def describe(self, values: Mapping[str, float]) -> str:
        try:
            actual = values[self.signal]
        except KeyError:
            return f"{self.signal} missing {self.op} {self.value:g}"
        return f"{self.signal} {actual:g} {self.op if self.holds(values) else 'not ' + self.op} {self.value:g}"


class StrategySettings(BaseSettingsModel):
    type: Literal["strategy"] = "strategy"

    @classmethod
    def union_annotations(cls) -> tuple[Any, ...]:
        # Wherever a strategy fits, a reference to a resource holding one fits too.
        return (Referable("strategy", family=cls),)


class Strategy(FromSettingsMixin, ABC, settings=StrategySettings, abstract=True):
    """A strategy: the desired state for a group's assets, from the signal's values at one moment."""

    @abstractmethod
    def evaluate(self, values: Mapping[str, float], *, was_active: bool = False) -> StrategyOutcome | None:
        """The state this strategy asks for at one moment, and why; None when it has no answer."""

    @abstractmethod
    def states(self) -> Iterator[tuple[str, DesiredState]]:
        """Every state this strategy may ask for, named, so a group can refuse impossible ones at save."""


class ThresholdStrategySettings(StrategySettings):
    type: Literal["threshold"] = "threshold"

    signal: str = Field(description="The column of the signal this strategy watches, e.g. p50.")
    below: float = Field(
        allow_inf_nan=False, description="Become active when the signal drops below this; exactly on it stays inactive."
    )
    release_above: float | None = Field(
        None,
        allow_inf_nan=False,
        description="Once active, stay active until the signal reaches this, hysteresis against flapping; leave "
        "empty to release as soon as the signal is back above the threshold.",
    )
    confirm: list[Comparison] = Field(
        [], description="Further conditions that must hold to become active, e.g. p90 < 0 to be sure enough."
    )
    active: DesiredState = Field(description="The state while active.")
    inactive: DesiredState = Field(description="The state while inactive.")

    @model_validator(mode="after")
    def _release_not_below_threshold(self) -> "ThresholdStrategySettings":
        if self.release_above is not None and self.release_above < self.below:
            raise ValueError("release_above must not be below the threshold, or the rule would flap")
        return self


class ThresholdStrategy(Strategy, settings=ThresholdStrategySettings):
    """Active while a signal is below a threshold and every confirmation holds, optionally with hysteresis."""

    def __init__(
        self,
        *,
        signal: str,
        below: float,
        release_above: float | None = None,
        confirm: list[Comparison],
        active: DesiredState,
        inactive: DesiredState,
    ):
        self.signal = signal
        self.below = below
        self.release_above = release_above
        self.confirm = confirm
        self.active = active
        self.inactive = inactive

    def states(self) -> Iterator[tuple[str, DesiredState]]:
        yield "active", self.active
        yield "inactive", self.inactive

    def evaluate(self, values: Mapping[str, float], *, was_active: bool = False) -> StrategyOutcome:
        value = value_of(values, self.signal)
        # [lower, upper): enter strictly below the threshold, release once the signal reaches the release level.
        entering = value < self.below and all(comparison.holds(values) for comparison in self.confirm)
        staying = was_active and self.release_above is not None and value < self.release_above
        active = entering or staying
        if entering:
            why = " and ".join(
                [f"{self.signal} {value:g} < {self.below:g}", *(c.describe(values) for c in self.confirm)]
            )
        elif staying:
            why = f"still active: {self.signal} {value:g} has not reached {self.release_above:g} (hysteresis)"
        else:
            failed = [f"{self.signal} {value:g} not < {self.below:g}"] if value >= self.below else []
            failed += [c.describe(values) for c in self.confirm if not c.holds(values)]
            why = "inactive: " + " and ".join(failed)
        return StrategyOutcome(self.active if active else self.inactive, why, active=active)


class DirectiveResponse(BaseModel):
    """The desired state for each of the five directive steps."""

    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)

    strong_less: DesiredState = Field(alias="--", description="What the group does on a strong downward step.")
    less: DesiredState = Field(alias="-", description="What the group does on a downward step.")
    neutral: DesiredState = Field(alias="0", description="What the group does on a neutral step.")
    more: DesiredState = Field(alias="+", description="What the group does on an upward step.")
    strong_more: DesiredState = Field(alias="++", description="What the group does on a strong upward step.")

    def for_step(self, step: str) -> DesiredState:
        states = (self.strong_less, self.less, self.neutral, self.more, self.strong_more)
        return dict(zip(DIRECTIVE_STEPS, states, strict=True))[step]


class DirectiveStrategySettings(StrategySettings):
    type: Literal["directive"] = "directive"

    signal: str = Field(description="The column of the signal this strategy watches, e.g. p50.")
    boundaries: tuple[float, float, float, float] = Field(
        description="The four values, in strictly ascending order, on or above which the directive moves up a step."
    )
    reverse: bool = Field(
        True,
        description="Turn higher values into lower steps instead, e.g. for a price, where a high one means using less.",
    )
    response: DirectiveResponse = Field(description="The desired state for each of the five steps.")

    @model_validator(mode="after")
    def _ascending(self) -> "DirectiveStrategySettings":
        if not all(math.isfinite(boundary) for boundary in self.boundaries):
            raise ValueError("boundaries must be finite numbers")
        if list(self.boundaries) != sorted(self.boundaries):
            raise ValueError("boundaries must be in ascending order")
        if len(set(self.boundaries)) != 4:
            raise ValueError("boundaries must be strictly ascending: two equal ones would skip a step")
        return self


class DirectiveStrategy(Strategy, settings=DirectiveStrategySettings):
    """COFY's five-step directive (`--` to `++`) of a signal, and the state to ask for per step.

    The same semantics as `cofy.modules.directive`: four ascending boundaries, a value on a boundary belongs to
    the step above it, and `reverse` for prices, where high means use less.
    """

    def __init__(
        self,
        *,
        signal: str,
        boundaries: tuple[float, float, float, float],
        reverse: bool = True,
        response: DirectiveResponse,
    ):
        self.signal = signal
        self.boundaries = boundaries
        self.reverse = reverse
        self.response = response

    def states(self) -> Iterator[tuple[str, DesiredState]]:
        for step in DIRECTIVE_STEPS:
            yield f"response[{step}]", self.response.for_step(step)

    def step(self, value: float) -> str:
        steps = DIRECTIVE_STEPS if not self.reverse else tuple(reversed(DIRECTIVE_STEPS))
        # [lower, upper): a value exactly on a boundary is in the step above it.
        index = sum(value >= boundary for boundary in self.boundaries)
        return steps[index]

    def evaluate(self, values: Mapping[str, float], *, was_active: bool = False) -> StrategyOutcome:
        value = value_of(values, self.signal)
        step = self.step(value)
        bounds = ", ".join(f"{boundary:g}" for boundary in self.boundaries)
        why = (
            f"{self.signal} {value:g} against boundaries [{bounds}]{' reversed' if self.reverse else ''} is step {step}"
        )
        return StrategyOutcome(self.response.for_step(step), why)


class TableRow(BaseModel):
    """One row of a decision table: when all its conditions hold, the state to ask for."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    when: list[Comparison] = Field(min_length=1)
    then: DesiredState
    note: str | None = None


class TableStrategySettings(StrategySettings):
    type: Literal["table"] = "table"

    rows: list[TableRow] = Field(
        description="The rows, tried top to bottom; the first whose conditions all hold decides."
    )
    otherwise: DesiredState = Field(description="The state when no row matches.")


class TableStrategy(Strategy, settings=TableStrategySettings):
    """The first row whose conditions all hold decides; otherwise the fallback. A decision table without code."""

    def __init__(self, *, rows: list[TableRow], otherwise: DesiredState):
        self.rows = rows
        self.otherwise = otherwise

    def states(self) -> Iterator[tuple[str, DesiredState]]:
        for index, row in enumerate(self.rows):
            yield f"rows[{index}]", row.then
        yield "otherwise", self.otherwise

    def evaluate(self, values: Mapping[str, float], *, was_active: bool = False) -> StrategyOutcome:
        for index, row in enumerate(self.rows):
            if all(comparison.holds(values) for comparison in row.when):
                why = f"row {index + 1}{' (' + row.note + ')' if row.note else ''}: " + " and ".join(
                    c.describe(values) for c in row.when
                )
                return StrategyOutcome(row.then, why)
        return StrategyOutcome(self.otherwise, "no row matched, otherwise")
