"""The Postgres implementation of the dispatch-state repositories, one community schema each.

Four small classes - twins, leases, overrides, decisions - each on the same engine and schema, so
the API and the dispatcher hold exactly the repositories their role's grants allow. The bundle
`dispatch_state()` gives a process all four.
"""

import datetime as dt
from dataclasses import dataclass

import sqlalchemy as sa
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncEngine

from .identifiers import validate_schema_name
from .state import Decision, Lease, Override, OverrideState, Twin, channel_for
from .tables import decisions_table, leases_table, overrides_table, twins_table


def _to_utc(value: dt.datetime) -> dt.datetime:
    return value.replace(tzinfo=dt.UTC) if value.tzinfo is None else value.astimezone(dt.UTC)


class _Base:
    def __init__(self, engine: AsyncEngine, schema: str, table):
        self._schema = validate_schema_name(schema)
        self._engine = engine
        self._table = table


@dataclass(frozen=True)
class DispatchState:
    """The four dispatch-state repositories of one community schema."""

    twins: "PostgresTwins"
    leases: "PostgresLeases"
    overrides: "PostgresOverrides"
    decisions: "PostgresDecisions"


def dispatch_state(engine: AsyncEngine, schema: str = "public") -> DispatchState:
    """All four repositories of one community schema, on one engine."""
    return DispatchState(
        twins=PostgresTwins(engine, schema),
        leases=PostgresLeases(engine, schema),
        overrides=PostgresOverrides(engine, schema),
        decisions=PostgresDecisions(engine, schema),
    )


class PostgresTwins(_Base):
    def __init__(self, engine: AsyncEngine, schema: str = "public"):
        super().__init__(engine, schema, twins_table(schema))

    async def upsert(self, twin: Twin) -> None:
        values = {
            "asset_id": twin.asset_id,
            "desired": twin.desired,
            "desired_layer": twin.desired_layer,
            "desired_reason": twin.desired_reason,
            "desired_at": _to_utc(twin.desired_at) if twin.desired_at else None,
            "reported": twin.reported,
            "reported_at": _to_utc(twin.reported_at) if twin.reported_at else None,
            "online": twin.online,
            "verdict": twin.verdict,
            "lease_seq": twin.lease_seq,
            "lease_until": _to_utc(twin.lease_until) if twin.lease_until else None,
        }
        async with self._engine.begin() as conn:
            await conn.execute(
                pg_insert(self._table)
                .values(values)
                .on_conflict_do_update(
                    index_elements=["asset_id"],
                    set_={
                        **{key: value for key, value in values.items() if key != "asset_id"},
                        # the seq fence: a lease never moves backwards, so a second writer's lower
                        # seq cannot overwrite a newer command; a release clears it (NULL wins)
                        "lease_seq": sa.case(
                            (pg_insert(self._table).excluded["lease_seq"].is_(None), None),
                            else_=func.greatest(self._table.c.lease_seq, pg_insert(self._table).excluded["lease_seq"]),
                        ),
                        "lease_until": sa.case(
                            (pg_insert(self._table).excluded["lease_until"].is_(None), None),
                            else_=func.greatest(
                                self._table.c.lease_until, pg_insert(self._table).excluded["lease_until"]
                            ),
                        ),
                    },
                )
            )

    async def get(self, asset_id: str) -> Twin | None:
        async with self._engine.connect() as conn:
            result = await conn.execute(select(self._table).where(self._table.c.asset_id == asset_id))
            first = result.first()
            return _twin(first) if first else None

    async def list(self) -> list[Twin]:
        async with self._engine.connect() as conn:
            result = await conn.execute(select(self._table).order_by(self._table.c.asset_id))
            return [_twin(row) for row in result.all()]

    async def set_reported(self, asset_id: str, reported: dict, at: dt.datetime, online: bool) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(
                pg_insert(self._table)
                .values(asset_id=asset_id, reported=reported, reported_at=_to_utc(at), online=online)
                .on_conflict_do_update(
                    index_elements=["asset_id"],
                    set_={"reported": reported, "reported_at": _to_utc(at), "online": online},
                )
            )


class PostgresLeases(_Base):
    def __init__(self, engine: AsyncEngine, schema: str = "public"):
        super().__init__(engine, schema, leases_table(schema))

    async def issue(self, asset_id: str, target: dict, until: dt.datetime, reason: str) -> Lease:
        """Allocate the sequence number and insert the lease in one transaction: the fence is atomic."""
        async with self._engine.begin() as conn:
            seq = await conn.scalar(select(func.nextval(f'"{self._schema}"."lease_seq"')))
            issued_at = dt.datetime.now(dt.UTC)
            await conn.execute(
                pg_insert(self._table).values(
                    asset_id=asset_id,
                    seq=seq,
                    target=target,
                    until=_to_utc(until),
                    issued_at=issued_at,
                    reason=reason,
                )
            )
            return Lease(
                asset_id=asset_id,
                seq=int(seq or 0),
                target=target,
                until=_to_utc(until),
                issued_at=issued_at,
                reason=reason,
            )

    async def latest(self, asset_id: str) -> Lease | None:
        async with self._engine.connect() as conn:
            result = await conn.execute(
                select(self._table)
                .where(self._table.c.asset_id == asset_id)
                .order_by(self._table.c.seq.desc())
                .limit(1)
            )
            first = result.first()
            return _lease(first) if first else None


class PostgresOverrides(_Base):
    def __init__(self, engine: AsyncEngine, schema: str = "public"):
        super().__init__(engine, schema, overrides_table(schema))

    async def request(
        self,
        *,
        id: str,
        scope: dict,
        layer: str,
        target: dict | None,
        reason: str,
        requested_by: str | None,
        end_at: dt.datetime,
        now: dt.datetime,
    ) -> Override:
        async with self._engine.begin() as conn:
            await conn.execute(
                pg_insert(self._table).values(
                    id=id,
                    scope=scope,
                    layer=layer,
                    target=target,
                    reason=reason,
                    state="requested",
                    requested_by=requested_by,
                    requested_at=_to_utc(now),
                    end_at=_to_utc(end_at),
                )
            )
            # wake the dispatcher; the API never calls it directly
            await conn.execute(select(func.pg_notify(channel_for(self._schema), "overrides")))
            return Override(
                id=id,
                scope=scope,
                layer=layer,
                target=target,
                reason=reason,
                state="requested",
                requested_by=requested_by,
                requested_at=_to_utc(now),
                end_at=_to_utc(end_at),
            )

    async def list(self, *, states: tuple[OverrideState, ...] | None = None) -> list[Override]:
        statement = select(self._table).order_by(self._table.c.requested_at)
        if states is not None:
            statement = statement.where(self._table.c.state.in_(states))
        async with self._engine.connect() as conn:
            result = await conn.execute(statement)
            return [_override(row) for row in result.all()]

    async def decide(self, id: str, state: str, reason: str, now: dt.datetime) -> None:
        async with self._engine.begin() as conn:
            updated = await conn.execute(
                self._table.update()
                .where(self._table.c.id == id, self._table.c.state == "requested")
                .values(state=state, decided_at=_to_utc(now), decided_reason=reason)
                .returning(self._table.c.id)
            )
            if updated.first() is None:
                raise ValueError(f"Override {id!r} is not requested, so it cannot be decided")
            await conn.execute(select(func.pg_notify(channel_for(self._schema), "overrides")))

    async def cancel(self, id: str, now: dt.datetime) -> Override | None:
        """Cancel a requested or active override; None when there is nothing to cancel (or it was just decided)."""
        async with self._engine.begin() as conn:
            cancelled = await conn.execute(
                self._table.update()
                .where(self._table.c.id == id, self._table.c.state.in_(("requested", "active")))
                .values(state="cancelled", decided_at=_to_utc(now), decided_reason="cancelled by the requester")
                .returning(self._table)
            )
            row = cancelled.first()
            if row is None:
                return None  # gone, or already decided/rejected/cancelled: a no-op, not a success
            await conn.execute(select(func.pg_notify(channel_for(self._schema), "overrides")))
            return _override(row)


class PostgresDecisions(_Base):
    def __init__(self, engine: AsyncEngine, schema: str = "public"):
        super().__init__(engine, schema, decisions_table(schema))

    async def append(self, decision: Decision) -> Decision:
        async with self._engine.begin() as conn:
            id_ = await conn.scalar(
                pg_insert(self._table)
                .values(
                    at=_to_utc(decision.at),
                    group=decision.group,
                    inputs=decision.inputs,
                    outputs=decision.outputs,
                    version=decision.version,
                )
                .returning(self._table.c.id)
            )
            return Decision(
                id=int(id_ or 0),
                at=decision.at,
                group=decision.group,
                inputs=decision.inputs,
                outputs=decision.outputs,
                version=decision.version,
            )

    async def list(
        self, *, since: dt.datetime | None = None, group: str | None = None, limit: int | None = None
    ) -> list[Decision]:
        statement = select(self._table)
        if since is not None:
            statement = statement.where(self._table.c.at >= _to_utc(since))
        if group is not None:
            statement = statement.where(self._table.c.group == group)
        if limit is not None:
            # the newest `limit` rows, returned oldest first
            statement = statement.order_by(self._table.c.id.desc()).limit(limit)
            async with self._engine.connect() as conn:
                result = await conn.execute(statement)
                return [_decision(row) for row in reversed(result.all())]
        statement = statement.order_by(self._table.c.id)
        async with self._engine.connect() as conn:
            result = await conn.execute(statement)
            return [_decision(row) for row in result.all()]


def _twin(row) -> Twin:
    return Twin(
        asset_id=row.asset_id,
        desired=row.desired,
        desired_layer=row.desired_layer,
        desired_reason=row.desired_reason,
        desired_at=row.desired_at,
        reported=row.reported,
        reported_at=row.reported_at,
        online=row.online,
        verdict=row.verdict,
        lease_seq=row.lease_seq,
        lease_until=row.lease_until,
    )


def _lease(row) -> Lease:
    return Lease(
        asset_id=row.asset_id,
        seq=row.seq,
        target=row.target,
        until=row.until,
        issued_at=row.issued_at,
        reason=row.reason,
    )


def _override(row) -> Override:
    return Override(
        id=row.id,
        scope=row.scope,
        layer=row.layer,
        target=row.target,
        reason=row.reason,
        state=row.state,
        requested_by=row.requested_by,
        requested_at=row.requested_at,
        end_at=row.end_at,
        decided_at=row.decided_at,
        decided_reason=row.decided_reason,
    )


def _decision(row) -> Decision:
    return Decision(id=row.id, at=row.at, group=row.group, inputs=row.inputs, outputs=row.outputs, version=row.version)
