"""A dispatch group: assets commanded together, by one strategy, with a minimum hold between changes."""

import datetime as dt
from collections.abc import Mapping
from datetime import timedelta
from typing import TYPE_CHECKING, Literal

from pydantic import Field

from cofy.api import Asset, AssetRef, BaseSettingsModel, FromSettingsMixin
from cofy.api.asset import NAME_PATTERN
from cofy.api.families import Capability, check_state, default_state
from cofy.modules.timeseries.model import ISOTimedelta

from .model import Decision, SignalError, Target, arbitrate
from .strategies import Strategy, StrategyOutcome

if TYPE_CHECKING:
    # Published at runtime by finalize(); the base class is the static stand-in.
    from .strategies import StrategySettings as AnyStrategySettings


class DispatchGroupSettings(BaseSettingsModel):
    type: Literal["dispatch_group"] = "dispatch_group"

    name: str = Field(
        description="The name the dispatcher and the store record this group by; letters, digits, - and _ only.",
        pattern=NAME_PATTERN,
    )
    assets: list[AssetRef] = Field(
        min_length=1,
        description="The assets this group commands together: one strategy, one desired state, all of the same "
        "family, and every state it may ask for must be one each of them can take.",
    )
    strategy: "AnyStrategySettings" = Field(description="The strategy that decides this group's desired state.")
    min_hold: ISOTimedelta | None = Field(
        None, description="How long a decided state stays before the strategy may change it again."
    )


class DispatchGroup(FromSettingsMixin, settings=DispatchGroupSettings):
    """One group of a dispatch module: it decides as one, and its strategy is checked against its assets at save."""

    def __init__(self, *, name: str, assets: list[Asset], strategy: Strategy, min_hold: timedelta | None = None):
        self.name = name
        self.assets = assets
        self.strategy = strategy
        self.min_hold = min_hold
        self._check()

    @property
    def capability(self) -> Capability:
        """What the group's assets take: they are all of one family, checked at save."""
        return self.assets[0].capability()

    def decide(
        self,
        when: dt.datetime,
        *,
        values: Mapping[str, float] | None = None,
        was_active: bool = False,
        no_signal: str | None = None,
    ) -> tuple[Decision, bool]:
        """This group's decision at one moment, and whether the strategy's answer was its active one.

        `values` None - a stale signal, nothing at this timestamp - or a column the strategy reads missing: the
        strategy layer is empty and the default decides. Missing data is never read as zero.
        """
        outcome: StrategyOutcome | None = None
        why: str | None = None
        if values is None:
            why = no_signal or "the signal brought no values for this moment"
        else:
            try:
                outcome = self.strategy.evaluate(values, was_active=was_active)
            except SignalError as error:
                why = str(error)
            else:
                why = None if outcome is not None else "the strategy gave no state"
        targets = []
        if outcome is not None:
            targets.append(Target("strategy", outcome.state, outcome.reason))
        targets.append(Target("default", default_state(self.capability), why or "nothing above the strategy decided"))
        return arbitrate(self.assets, when, self.name, targets), outcome.active if outcome else False

    def _check(self) -> None:
        """Every state the strategy may ask for, and the group's default, must be one every asset can take."""
        capabilities = [asset_capability(asset, self.name) for asset in self.assets]
        kinds = {capability.kind for capability in capabilities}
        if len(kinds) > 1:
            families = ", ".join(sorted(kinds))
            raise ValueError(f"Group {self.name!r} mixes asset families ({families}); a group commands one family")
        default = default_state(capabilities[0])
        for asset, capability in zip(self.assets, capabilities, strict=True):
            for where, state in self.strategy.states():
                for problem in check_state(state, capability):
                    raise ValueError(f"Group {self.name!r}, asset {asset.name!r}, {where}: {problem}")
            for problem in check_state(default, capability):
                raise ValueError(f"Group {self.name!r}, asset {asset.name!r}, its default state: {problem}")


def asset_capability(asset: Asset, group: str) -> Capability:
    """What an asset can be told; an asset of no dispatch family cannot join a group."""
    capability = getattr(asset, "capability", None)
    if capability is None:
        raise ValueError(
            f"Asset {asset.name!r} in group {group!r} is of no dispatch family, so nothing can be told to it"
        )
    return capability()
