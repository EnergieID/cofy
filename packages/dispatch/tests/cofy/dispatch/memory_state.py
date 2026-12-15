"""An in-memory dispatch state for loop tests: the same four repositories, no Postgres needed."""

import datetime as dt
from dataclasses import replace

from cofy.store import (
    Decision,
    DecisionRepository,
    Lease,
    LeaseRepository,
    Override,
    OverrideRepository,
    OverrideState,
    Twin,
    TwinRepository,
)


def _utc(value: dt.datetime) -> dt.datetime:
    return value.replace(tzinfo=dt.UTC) if value.tzinfo is None else value.astimezone(dt.UTC)


class InMemoryTwins(TwinRepository):
    def __init__(self):
        self.rows: dict[str, Twin] = {}

    async def upsert(self, twin: Twin) -> None:
        existing = self.rows.get(twin.asset_id)
        if existing is not None:
            # the seq fence: a lease never moves backwards - unless the new row clears it (a release)
            lease_seq = None if twin.lease_seq is None else max(existing.lease_seq or 0, twin.lease_seq)
            lease_until = (
                None
                if twin.lease_until is None
                else max(filter(None, [existing.lease_until, twin.lease_until]), default=None)
            )
            twin = replace(twin, lease_seq=lease_seq, lease_until=lease_until)
        self.rows[twin.asset_id] = twin

    async def get(self, asset_id: str) -> Twin | None:
        return self.rows.get(asset_id)

    async def list(self) -> list[Twin]:
        return sorted(self.rows.values(), key=lambda twin: twin.asset_id)

    async def set_reported(self, asset_id: str, reported: dict, at: dt.datetime, online: bool) -> None:
        twin = self.rows.get(asset_id) or Twin(asset_id=asset_id)
        self.rows[asset_id] = replace(twin, reported=reported, reported_at=_utc(at), online=online)


class InMemoryLeases(LeaseRepository):
    def __init__(self):
        self.rows: list[Lease] = []
        self._seq = 0

    async def issue(self, asset_id: str, target: dict, until: dt.datetime, reason: str) -> Lease:
        self._seq += 1
        lease = Lease(
            asset_id=asset_id,
            seq=self._seq,
            target=target,
            until=_utc(until),
            issued_at=_utc(dt.datetime.now(dt.UTC)),
            reason=reason,
        )
        self.rows.append(lease)
        return lease

    async def latest(self, asset_id: str) -> Lease | None:
        candidates = [lease for lease in self.rows if lease.asset_id == asset_id]
        return max(candidates, key=lambda lease: lease.seq) if candidates else None


class InMemoryOverrides(OverrideRepository):
    def __init__(self):
        self.rows: dict[str, Override] = {}

    async def request(self, *, id, scope, layer, target, reason, requested_by, end_at, now) -> Override:
        override = Override(
            id=id,
            scope=scope,
            layer=layer,
            target=target,
            reason=reason,
            state="requested",
            requested_by=requested_by,
            requested_at=_utc(now),
            end_at=_utc(end_at),
        )
        self.rows[id] = override
        return override

    async def list(self, *, states: tuple[OverrideState, ...] | None = None) -> list[Override]:
        rows = sorted(self.rows.values(), key=lambda o: o.requested_at)
        return [o for o in rows if states is None or o.state in states]

    async def decide(self, id: str, state: str, reason: str, now: dt.datetime) -> None:
        current = self.rows[id]
        if current.state != "requested":
            raise ValueError(f"Override {id!r} is not requested, so it cannot be decided")
        self.rows[id] = replace(current, state=state, decided_at=_utc(now), decided_reason=reason)

    async def cancel(self, id: str, now: dt.datetime) -> Override | None:
        current = self.rows.get(id)
        if current is None or current.state not in ("requested", "active"):
            return None
        cancelled = replace(
            current, state="cancelled", decided_at=_utc(now), decided_reason="cancelled by the requester"
        )
        self.rows[id] = cancelled
        return cancelled


class InMemoryDecisions(DecisionRepository):
    def __init__(self):
        self.rows: list[Decision] = []

    async def append(self, decision: Decision) -> Decision:
        stored = replace(decision, id=len(self.rows) + 1)
        self.rows.append(stored)
        return stored

    async def list(
        self, *, since: dt.datetime | None = None, group: str | None = None, limit: int | None = None
    ) -> list[Decision]:
        rows = [d for d in self.rows if (since is None or d.at >= _utc(since)) and (group is None or d.group == group)]
        return rows[-limit:] if limit is not None else rows


class InMemoryState:
    """All four repositories in memory, as one bundle the way `dispatch_state()` gives them."""

    def __init__(self):
        self.twins = InMemoryTwins()
        self.leases = InMemoryLeases()
        self.overrides = InMemoryOverrides()
        self.decisions = InMemoryDecisions()
