"""dispatch: state that outlives a request: twins, leases, overrides, decisions.

These are the store's contract between the community API and the dispatcher: the API writes
override requests and reads twins, the dispatcher writes twins, leases and decisions and marks
overrides. Neither imports the other; both import this. States and scopes are JSON at this
layer - the typed models live in `cofy-dispatch`, which parses them against the asset families.
"""

import datetime as dt
from dataclasses import dataclass
from typing import Any, Literal, Protocol, runtime_checkable

from .identifiers import validate_schema_name
from .repository import JsonValue

# --- wire models (JSON-shaped, as the tables hold them) -------------------------------------------------------------

OverrideScope = dict[str, Any]
"""What an override applies to, as JSON: `{"kind": "asset" | "group" | "signal", "name": ...}`."""

OverrideState = Literal["requested", "active", "rejected", "cancelled"]

LEASE_CHANNEL = "cofy_dispatch"
"""The prefix of the Postgres notification channel the dispatcher listens on; the API notifies it on override writes."""


def channel_for(schema: str) -> str:
    """The notification channel for one community schema, so one community's writes wake only its dispatcher."""
    return f"{LEASE_CHANNEL}:{validate_schema_name(schema)}"


@dataclass(frozen=True)
class Twin:
    """One asset's twin: what it is asked for, what it reports, and its lease and verdict."""

    asset_id: str
    desired: dict[str, Any] | None = None
    desired_layer: str | None = None
    desired_reason: str | None = None
    desired_at: dt.datetime | None = None
    reported: dict[str, Any] | None = None
    reported_at: dt.datetime | None = None
    online: bool = False
    verdict: str | None = None
    lease_seq: int | None = None
    lease_until: dt.datetime | None = None


@dataclass(frozen=True)
class Lease:
    """The command in flight: the target, its sequence number, and when it expires."""

    asset_id: str
    seq: int
    target: dict[str, Any]
    until: dt.datetime
    issued_at: dt.datetime
    reason: str = ""


@dataclass(frozen=True)
class Override:
    """A time-bounded instruction, requested through the API and decided by the dispatcher."""

    id: str
    scope: OverrideScope
    layer: str
    target: dict[str, Any] | None
    reason: str
    state: OverrideState
    requested_by: str | None
    requested_at: dt.datetime
    end_at: dt.datetime
    decided_at: dt.datetime | None = None
    decided_reason: str | None = None


@dataclass(frozen=True)
class Decision:
    """One tick's inputs and outputs, to answer why something was curtailed at a moment."""

    at: dt.datetime
    group: str
    inputs: dict[str, JsonValue]
    outputs: dict[str, Any]
    version: str
    id: int | None = None


# --- repositories --------------------------------------------------------------------------------------------------


@runtime_checkable
class TwinRepository(Protocol):
    async def upsert(self, twin: Twin) -> None: ...

    async def get(self, asset_id: str) -> Twin | None: ...

    async def list(self) -> list[Twin]: ...

    async def set_reported(self, asset_id: str, reported: dict[str, Any], at: dt.datetime, online: bool) -> None:
        """What the device last said, and that it is alive; the dispatcher derives the verdict from this."""
        ...


@runtime_checkable
class LeaseRepository(Protocol):
    async def issue(self, asset_id: str, target: dict[str, Any], until: dt.datetime, reason: str) -> Lease:
        """Store a lease and return it with its sequence number, allocated by the store's sequence.

        The sequence is per schema and monotonic, so a restarted dispatcher cannot reset it: the fence.
        """
        ...

    async def latest(self, asset_id: str) -> Lease | None:
        """The newest lease for the asset; whether it is still alive is its `until` against now."""
        ...


@runtime_checkable
class OverrideRepository(Protocol):
    async def request(
        self,
        *,
        id: str,
        scope: OverrideScope,
        layer: str,
        target: dict[str, Any] | None,
        reason: str,
        requested_by: str | None,
        end_at: dt.datetime,
        now: dt.datetime,
    ) -> Override:
        """Store an override as *requested* and wake the dispatcher; the dispatcher then decides it."""
        ...

    async def list(self, *, states: tuple[OverrideState, ...] | None = None) -> list[Override]: ...

    async def decide(self, id: str, state: Literal["active", "rejected"], reason: str, now: dt.datetime) -> None:
        """Mark a requested override active or rejected, with the reason; only requested ones may be decided."""
        ...

    async def cancel(self, id: str, now: dt.datetime) -> Override | None:
        """The requester cancels: requested or active becomes cancelled; None when there is nothing to cancel."""
        ...


@runtime_checkable
class DecisionRepository(Protocol):
    async def append(self, decision: Decision) -> Decision: ...

    async def list(
        self, *, since: dt.datetime | None = None, group: str | None = None, limit: int | None = None
    ) -> list[Decision]:
        """The decisions, oldest first; with *limit*, at most that many of the newest."""
        ...


@runtime_checkable
class DispatchStateLike(Protocol):
    """The four repositories of one community, together: what `dispatch_state()` returns and what a test double provides."""

    @property
    def twins(self) -> TwinRepository: ...

    @property
    def leases(self) -> LeaseRepository: ...

    @property
    def overrides(self) -> OverrideRepository: ...

    @property
    def decisions(self) -> DecisionRepository: ...
