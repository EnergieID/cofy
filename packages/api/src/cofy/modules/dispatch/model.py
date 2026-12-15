"""Dispatch planning: from a signal's values to the state each group's assets should be in.

Pure computation - no loop, no store, no device contact; the dispatcher (a later chunk) runs it. One boundary rule
holds everywhere a value meets a signal threshold, here and in the directive sources that feed it: a value exactly
on a boundary belongs to the region above it - every threshold range is [lower, upper).
"""

import datetime as dt
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Literal, get_args

from cofy.api.families import DesiredState, check_state

if TYPE_CHECKING:
    from cofy.api import Asset

    from .group import DispatchGroup

Layer = Literal[
    "safety",
    "grid_operator",
    "emergency",
    "asset_override",
    "group_override",
    "signal_override",
    "strategy",
    "default",
]
"""The arbitration stack, highest first: the first layer whose state every asset can take decides."""

LAYER_ORDER: tuple[str, ...] = get_args(Layer)

OverrideScopeKind = Literal["asset", "group", "signal", "community"]
"""What an override applies to: one asset, one group, one signal's value, or the whole community."""

SCOPE_LAYER: dict[str, str] = {
    "asset": "asset_override",
    "group": "group_override",
    "community": "emergency",
}
"""The layer an override's scope puts it on; a signal override lands on `signal_override`."""

MAX_OVERRIDE_HORIZON = dt.timedelta(days=7)
"""No override may reach further out than this: time-bounded by construction, not by policy."""


class SignalError(Exception):
    """The signal could not answer: a column a strategy reads is not among the values it got."""


def value_of(values: Mapping[str, float], signal: str) -> float:
    """The value of one column of the signal at one moment."""
    try:
        return values[signal]
    except KeyError:
        raise SignalError(f"the signal has no column {signal!r}") from None


@dataclass(frozen=True)
class Target:
    """One layer's answer for a group: the state it asks for, and why."""

    layer: Layer
    state: DesiredState | None
    reason: str = ""


@dataclass(frozen=True)
class Decision:
    """What a group should be at one moment: the first target whose state every asset of the group can take."""

    when: dt.datetime
    group: str
    state: DesiredState | None
    layer: Layer | None
    reason: str


def arbitrate(assets: Sequence["Asset"], when: dt.datetime, group: str, targets: Sequence[Target]) -> Decision:
    """The decision for one group at one moment.

    The targets are tried highest layer first. A state one of the assets cannot take leaves its layer empty - the
    one failure rule, for every layer alike - and the next layer decides, down to the group's default.
    """
    for target in targets:
        if target.layer not in LAYER_ORDER:
            raise ValueError(f"unknown layer {target.layer!r}; the layers are {', '.join(LAYER_ORDER)}")
    for target in sorted(targets, key=lambda target: LAYER_ORDER.index(target.layer)):
        if target.state is None:
            continue
        problems = [problem for asset in assets for problem in check_state(target.state, asset.capability())]
        if problems:
            continue
        return Decision(when=when, group=group, state=target.state, layer=target.layer, reason=target.reason)
    return Decision(when=when, group=group, state=None, layer=None, reason="no layer gave a state the group can take")


class Planner:
    """Decides one group over a run of moments, keeping the strategy's hysteresis memory and the minimum hold.

    One per group per run; a run is a dispatcher tick sequence, a replay, or a test day.
    """

    def __init__(self, group: "DispatchGroup"):
        self._group = group
        self._was_active = False
        self._current: tuple[DesiredState, dt.datetime] | None = None

    def decide(
        self, when: dt.datetime, *, values: Mapping[str, float] | None = None, no_signal: str | None = None
    ) -> Decision:
        """The group's decision at one moment; `values` None means the signal brought nothing to trust."""
        decision, self._was_active = self._group.decide(
            when, values=values, was_active=self._was_active, no_signal=no_signal
        )
        return self._hold(decision, when)

    def _hold(self, decision: Decision, when: dt.datetime) -> Decision:
        """Keeps a decided state for the group's minimum hold once it changed - asset protection, whatever the
        strategy says. Only the strategy and default layers are held: a command from a layer above them (a safety
        limit, an operator) must never wait out a hold. The clock runs from when the state was adopted, and across
        DST by absolute time."""
        if decision.state is None:
            return decision
        if decision.layer not in ("strategy", "default"):
            # a command from a layer above the strategy replaces the group's state outright; the hold clock
            # restarts when the strategy speaks again, so its change is not held by a decision from before
            self._current = None
            return decision
        current = self._current
        if current is None or decision.state == current[0]:
            self._current = (decision.state, current[1] if current else when)
            return decision
        min_hold = self._group.min_hold
        elapsed = _elapsed(when, current[1])
        if min_hold is not None and elapsed < min_hold:
            held = (
                f"held: changed {elapsed.total_seconds() / 60:.0f} min ago, "
                f"minimum hold {min_hold.total_seconds() / 60:.0f} min"
            )
            return replace(decision, state=current[0], reason=f"{decision.reason}; {held}")
        self._current = (decision.state, when)
        return decision


def _elapsed(later: dt.datetime, earlier: dt.datetime) -> dt.timedelta:
    """The time between two moments, on elapsed time.

    Subtracting two aware datetimes that share a tzinfo is wall-clock arithmetic and blind to DST folds (PEP 495):
    across the October fold, 02:30 fold=1 minus 02:30 fold=0 is zero. Converting each to UTC first measures what
    actually elapsed, which is what a hold clock must do.
    """
    if later.tzinfo is not None and earlier.tzinfo is not None:
        return later.astimezone(dt.UTC) - earlier.astimezone(dt.UTC)
    return later - earlier
