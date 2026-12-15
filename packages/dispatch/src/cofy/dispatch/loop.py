"""The dispatch loop: one tick recomputes every asset's desired state and keeps its lease alive.

Level-triggered: nothing depends on having seen an event, so a settings change, a new override or a
restarted dispatcher all just mean the next tick computes from different inputs. Two failure rules
sit here (D1): the dispatcher commands only what the store confirmed - without the database a tick
does not run and leases simply expire on the devices - and after a channel outage the resume is
staggered, not a blast at the whole fleet.
"""

import datetime as dt
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

from cofy.api import Asset
from cofy.api.families import DesiredState, check_state, default_state
from cofy.modules.dispatch import (
    LAYER_ORDER,
    MAX_OVERRIDE_HORIZON,
    SCOPE_LAYER,
    Decision,
    DispatchGroup,
    Planner,
    Target,
    arbitrate,
)
from cofy.store import Decision as DecisionRecord
from cofy.store import (
    DecisionRepository,
    LeaseRepository,
    Override,
    OverrideRepository,
    Twin,
    TwinRepository,
)
from pydantic import TypeAdapter

from .channel import DeviceChannel, Report
from .models import verdict_of

STATE = TypeAdapter(DesiredState)


@dataclass(frozen=True)
class LoopSettings:
    """The loop's timing: lease lifetime and renewal, tick cadence is the caller's, resume staggering."""

    lease_ttl: dt.timedelta = dt.timedelta(seconds=120)
    renew_before: dt.timedelta = dt.timedelta(seconds=55)
    resume_max_per_tick: int = 8
    """After a channel outage, at most this many assets are re-commanded per tick, most urgent first."""

    min_fallback: dt.timedelta = dt.timedelta(0)
    """An asset must have been in fallback at least this long before it is re-commanded after an outage."""

    version: str = "dispatch-1"
    """The version written to every decision record, so a replay can tell the planner apart."""


@dataclass
class TickResult:
    """What one tick did, for logs and tests."""

    ran: bool
    reason: str = ""
    decisions: list[Decision] = field(default_factory=list)
    leases_issued: int = 0
    releases: int = 0
    overrides_decided: list[str] = field(default_factory=list)


class Dispatcher:
    """One community's loop: groups from settings, live state in the store, commands over a channel.

    Host-agnostic: the process wrapper (advisory lock, notifications, polling) lives in
    cofy-dispatcher; a self-hoster may run this in-process.
    """

    def __init__(
        self,
        *,
        groups: list[DispatchGroup],
        assets: Mapping[str, Asset],
        twins: TwinRepository,
        leases: LeaseRepository,
        overrides: OverrideRepository,
        decisions: DecisionRepository,
        channel: DeviceChannel,
        settings: LoopSettings | None = None,
        now: Callable[[], dt.datetime] | None = None,
    ):
        self._groups = {group.name: group for group in groups}
        self._assets = dict(assets)
        self._group_of = {asset.name: group for group in groups for asset in group.assets}
        self._planners = {group.name: Planner(group) for group in groups}
        self._twins = twins
        self._leases = leases
        self._overrides = overrides
        self._decisions = decisions
        self._channel = channel
        self._settings = settings or LoopSettings()
        self._now = now or (lambda: dt.datetime.now(dt.UTC))
        self._channel_was_down = False
        # when each asset's device fell back (its lease expired unreceived, channel down) - the
        # min_fallback rule is measured from here, not from the dispatcher-side lease in the twin
        self._fallback_since: dict[str, dt.datetime] = {}

    async def tick(self, now: dt.datetime | None = None, signals: Mapping[str, float] | None = None) -> TickResult:
        """One tick at *now* with the signals' values at that moment (None: nothing trustworthy to read).

        Store first, channel after: a command is sent only once the store has confirmed it.
        """
        now = now or self._now()
        try:
            twins = {twin.asset_id: twin for twin in await self._twins.list()}
            overrides = await self._overrides.list()
        except Exception as error:
            # D1: without the store a tick does not run; leases expire on the devices by themselves
            return TickResult(ran=False, reason=f"the store is unreachable: {error}")

        result = TickResult(ran=True)
        if not self._channel.available:
            for asset_id, twin in twins.items():
                if twin.lease_until is not None and twin.lease_until <= now:
                    self._fallback_since[asset_id] = max(self._fallback_since.get(asset_id, now), twin.lease_until)
        active = await self._decide_overrides(overrides, now, result)
        values = self._apply_signal_overrides(signals, active, now)

        sends: list[tuple[str, dict[str, Any], int, dt.datetime, str]] = []
        releases: list[tuple[str, int]] = []
        for group in self._groups.values():
            decision = self._planners[group.name].decide(now, values=values)
            result.decisions.append(decision)
            for asset in group.assets:
                targets = [Target(decision.layer or "default", decision.state, decision.reason)]
                targets += self._override_targets(asset, group, active, now)
                final = arbitrate([asset], now, group.name, targets)
                lease, release_seq, issued = await self._command(asset, final, twins.get(asset.name), now)
                if lease is not None:
                    sends.append((asset.name, lease.target, lease.seq, lease.until, lease.reason))
                    result.leases_issued += 1 if issued else 0
                if release_seq is not None:
                    releases.append((asset.name, release_seq))
                    result.releases += 1
            await self._decisions.append(
                DecisionRecord(
                    at=now,
                    group=group.name,
                    inputs=dict(values) if values is not None else {},
                    outputs={
                        asset.name: (decision.state.model_dump(mode="json") if decision.state else None)
                        for asset in group.assets
                    },
                    version=self._settings.version,
                )
            )

        await self._send(sends, releases, now)
        await self._observe(now, twins)
        return result

    async def observe(self, asset_id: str, reported: dict[str, Any], at: dt.datetime, online: bool = True) -> None:
        """A device report arrived (the broker integration calls this): store it and recompute the verdict."""
        await self._store_report(Report(asset_id=asset_id, state=reported, at=at, online=online), at)

    # --- overrides ----------------------------------------------------------------------------------

    async def _decide_overrides(
        self, overrides: list[Override], now: dt.datetime, result: TickResult
    ) -> list[Override]:
        """Requested overrides become active or rejected, with a reason; the active, unexpired ones apply."""
        active: list[Override] = []
        for override in overrides:
            if override.state == "requested":
                problem = self._override_problem(override, now)
                try:
                    await self._overrides.decide(
                        override.id, "rejected" if problem else "active", problem or "fits the scope's assets", now
                    )
                except ValueError:
                    continue  # cancelled concurrently: nothing to decide anymore
                result.overrides_decided.append(override.id)
                if problem:
                    continue
                override = replace(override, state="active")
            if override.state == "active" and override.end_at > now:
                active.append(override)
        return active

    def _override_problem(self, override: Override, now: dt.datetime) -> str | None:
        """Why a requested override cannot be active; None when it can."""
        if override.layer not in LAYER_ORDER:
            return f"unknown layer {override.layer!r}"
        kind = override.scope.get("kind")
        name = override.scope.get("name")
        if kind not in ("asset", "group", "signal", "community") or not isinstance(name, str):
            return f"unknown scope {override.scope!r}"
        if override.layer != SCOPE_LAYER.get(kind, "signal_override"):
            return f"layer {override.layer!r} does not match scope {kind!r}"
        if override.end_at <= now:
            return "its end time has already passed"
        if override.end_at > now + MAX_OVERRIDE_HORIZON:
            return f"its end time is more than {MAX_OVERRIDE_HORIZON} out"
        if kind == "asset":
            asset = self._assets.get(name)
            if asset is None:
                return f"no asset named {name!r}"
            return self._state_problem(override, [asset])
        if kind == "group":
            group = self._groups.get(name)
            if group is None:
                return f"no group named {name!r}"
            return self._state_problem(override, list(group.assets))
        if kind == "signal":
            value = (override.target or {}).get("value")
            if not isinstance(value, int | float):
                return "a signal override's target must be a value"
            return None
        return self._state_problem(override, list(self._assets.values()))

    def _state_problem(self, override: Override, assets: list[Asset]) -> str | None:
        if override.target is None:
            return "it carries no target state"
        try:
            state = STATE.validate_python(override.target)
        except Exception as error:
            return f"its target is no desired state: {error}"
        for asset in assets:
            for problem in check_state(state, asset.capability()):
                return f"asset {asset.name!r}: {problem}"
        return None

    def _apply_signal_overrides(
        self, signals: Mapping[str, float] | None, active: list[Override], now: dt.datetime
    ) -> Mapping[str, float] | None:
        """Signal overrides replace the input, they are not states: strategies still apply to the replaced value."""
        if signals is None:
            return None
        values = dict(signals)
        for override in active:
            if override.scope.get("kind") == "signal" and override.target is not None:
                # a signal override's target is a value, checked when the override was decided
                values[override.scope["name"]] = float(override.target["value"])
        return values

    def _override_targets(
        self, asset: Asset, group: DispatchGroup, active: list[Override], now: dt.datetime
    ) -> list[Target]:
        targets = []
        for override in active:
            kind, name = override.scope.get("kind"), override.scope.get("name")
            if kind == "asset" and name == asset.name:
                targets.append(Target("asset_override", STATE.validate_python(override.target), override.reason))
            elif kind == "group" and name == group.name:
                targets.append(Target("group_override", STATE.validate_python(override.target), override.reason))
            elif kind == "community":
                targets.append(Target("emergency", STATE.validate_python(override.target), override.reason))
        return targets

    # --- commanding ----------------------------------------------------------------------------------

    async def _command(
        self, asset: Asset, decision: Decision, twin: Twin | None, now: dt.datetime
    ) -> tuple[Any, int | None, bool]:
        """Lease bookkeeping for one asset: issue or renew when the desired state is off-default, release on return.

        Returns the lease to (re-)send, the seq of a lease to release, and whether a new lease was issued.
        """
        default = default_state(asset.capability())
        desired = decision.state
        if desired is None:
            return None, None, False
        desired_json = desired.model_dump(mode="json")
        live = (
            twin is not None and twin.lease_seq is not None and twin.lease_until is not None and twin.lease_until > now
        )
        changed = twin is None or twin.desired != desired_json
        renew_due = (
            live
            and twin is not None
            and twin.lease_until is not None
            and twin.lease_until - now < self._settings.renew_before
        )
        off_default = desired != default
        if off_default and (changed or not live or renew_due):
            lease = await self._leases.issue(asset.name, desired_json, now + self._settings.lease_ttl, decision.reason)
            await self._twins.upsert(
                Twin(
                    asset_id=asset.name,
                    desired=desired_json,
                    desired_layer=decision.layer,
                    desired_reason=decision.reason,
                    desired_at=now if changed else (twin.desired_at if twin else now),
                    reported=twin.reported if twin else None,
                    reported_at=twin.reported_at if twin else None,
                    online=twin.online if twin else False,
                    verdict="awaiting_confirmation" if changed else (twin.verdict if twin else None),
                    lease_seq=lease.seq,
                    lease_until=lease.until,
                )
            )
            return lease, None, True
        if not off_default and live and twin is not None:
            # back to default: stop renewing, and tell the device where the protocol has a release
            await self._twins.upsert(
                replace(
                    twin,
                    desired=desired_json,
                    desired_layer=decision.layer,
                    desired_reason=decision.reason,
                    desired_at=now,
                    lease_seq=None,
                    lease_until=None,
                )
            )
            return None, twin.lease_seq, False
        if twin is not None and twin.desired != desired_json:
            await self._twins.upsert(
                replace(
                    twin,
                    desired=desired_json,
                    desired_layer=decision.layer,
                    desired_reason=decision.reason,
                    desired_at=now,
                )
            )
        if live and twin is not None:
            lease = await self._leases.latest(asset.name)
            return lease, None, False  # renew: same lease, re-sent below
        return None, None, False

    async def _send(
        self,
        sends: list[tuple[str, dict[str, Any], int, dt.datetime, str]],
        releases: list[tuple[str, int]],
        now: dt.datetime,
    ) -> None:
        """Carry the commands over the channel, after the store confirmed them.

        While the channel is down nothing is sent (the leases expire on the devices - the fail-safe);
        when it comes back, the resume is staggered: at most `resume_max_per_tick`, most urgent lease first,
        and an asset that fell back only recently is left alone for `min_fallback`.
        """
        if not self._channel.available:
            self._channel_was_down = True
            return
        stagger = self._channel_was_down
        self._channel_was_down = False
        if stagger:
            sends = sorted(sends, key=lambda send: send[3])[: self._settings.resume_max_per_tick]
        for asset_id, seq in releases:
            await self._channel.release(asset_id, seq)
        for asset_id, target, seq, until, reason in sends:
            since = self._fallback_since.get(asset_id)
            if since is not None and now - since < self._settings.min_fallback:
                continue  # fell back only just now; let it sit in fallback a while
            await self._channel.command(asset_id, target, seq, until, reason)
            self._fallback_since.pop(asset_id, None)

    async def _observe(self, now: dt.datetime, twins: dict[str, Twin]) -> None:
        """Collect the channel's reports, store them, and recompute each twin's verdict."""
        try:
            reports = await self._channel.collect()
        except Exception:
            return  # reports are observations, not commands; a failing channel must not fail the tick
        for report in reports:
            await self._store_report(report, now)

    async def _store_report(self, report: Report, now: dt.datetime) -> None:
        """Store one device report and recompute the twin's verdict from the stored facts."""
        await self._twins.set_reported(report.asset_id, report.state, report.at, report.online)
        twin = await self._twins.get(report.asset_id)
        if twin is not None:
            await self._twins.upsert(
                replace(twin, verdict=verdict_of(twin, twin.desired, now, self._settings.renew_before))
            )
