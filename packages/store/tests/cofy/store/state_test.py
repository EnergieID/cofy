"""The dispatch state against a real Postgres: twins, leases, overrides, decisions, the seq fence, the roles.

Set COFY_STORE_TEST_DSN to point elsewhere; without a reachable Postgres these tests skip.
"""

import asyncio
import datetime as dt
import os
import uuid

import pytest
import pytest_asyncio

from cofy.store import Decision, StoreSettings, Twin, channel_for, create_engine, dispatch_state
from cofy.store.cli import migrate

NOW = dt.datetime(2026, 12, 14, 12, 0, tzinfo=dt.UTC)
TEST_DSN = "postgresql+asyncpg://postgres:postgres@localhost:54329/postgres"


def settings() -> StoreSettings:
    return StoreSettings(
        dsn=os.environ.get("COFY_STORE_TEST_DSN", TEST_DSN), schema=f"state_test_{uuid.uuid4().hex[:12]}"
    )


async def reachable(dsn: str) -> bool:
    import asyncpg

    try:
        connection = await asyncpg.connect(dsn.replace("+asyncpg", ""))
    except (OSError, asyncpg.PostgresError):
        return False
    await connection.close()
    return True


@pytest_asyncio.fixture
async def state():
    import asyncpg

    store_settings = settings()
    if not await reachable(store_settings.dsn):
        pytest.skip("no Postgres reachable on COFY_STORE_TEST_DSN")
    try:
        await asyncio.to_thread(migrate, store_settings)
        engine = create_engine(store_settings)
        try:
            yield dispatch_state(engine, store_settings.schema), store_settings
        finally:
            await engine.dispose()
    finally:
        connection = await asyncpg.connect(store_settings.dsn.replace("+asyncpg", ""))
        await connection.execute(f'DROP SCHEMA IF EXISTS "{store_settings.schema}" CASCADE')
        await connection.close()


@pytest.mark.asyncio
async def test_twins_roundtrip_and_reported(state):
    state, _ = state
    await state.twins.upsert(
        Twin(
            asset_id="pv",
            desired={"kind": "power_limit", "percent": 0},
            desired_layer="strategy",
            lease_seq=3,
            lease_until=NOW,
        )
    )
    twin = await state.twins.get("pv")
    assert twin is not None and twin.desired == {"kind": "power_limit", "percent": 0}
    assert twin.lease_seq == 3

    await state.twins.set_reported("pv", {"kind": "power_limit", "percent": 0}, NOW, online=True)
    twin = await state.twins.get("pv")
    assert twin is not None and twin.reported == {"kind": "power_limit", "percent": 0} and twin.online

    await state.twins.upsert(Twin(asset_id="wind", desired=None))
    assert [t.asset_id for t in await state.twins.list()] == ["pv", "wind"]
    assert await state.twins.get("nope") is None


@pytest.mark.asyncio
async def test_the_seq_fence_never_moves_backwards_and_a_release_clears_it(state):
    state, _ = state
    await state.twins.upsert(Twin(asset_id="pv", lease_seq=5, lease_until=NOW + dt.timedelta(minutes=2)))
    # a second writer with a lower seq cannot overwrite the newer command
    await state.twins.upsert(Twin(asset_id="pv", lease_seq=3, lease_until=NOW + dt.timedelta(minutes=1)))
    twin = await state.twins.get("pv")
    assert twin is not None and twin.lease_seq == 5 and twin.lease_until == NOW + dt.timedelta(minutes=2)
    # a release (NULL) wins over any seq
    await state.twins.upsert(Twin(asset_id="pv", lease_seq=None, lease_until=None))
    twin = await state.twins.get("pv")
    assert twin is not None and twin.lease_seq is None and twin.lease_until is None


@pytest.mark.asyncio
async def test_leases_issue_monotonic_seqs(state):
    state, _ = state
    first = await state.leases.issue(
        "pv", {"kind": "power_limit", "percent": 0}, NOW + dt.timedelta(minutes=2), "curtail"
    )
    second = await state.leases.issue(
        "pv", {"kind": "power_limit", "percent": 50}, NOW + dt.timedelta(minutes=2), "less"
    )
    other = await state.leases.issue(
        "wind", {"kind": "power_limit", "percent": 0}, NOW + dt.timedelta(minutes=2), "curtail"
    )
    assert first.seq < second.seq < other.seq  # one sequence per schema, shared by assets
    latest = await state.leases.latest("pv")
    assert latest is not None and latest.seq == second.seq and latest.target == {"kind": "power_limit", "percent": 50}
    assert await state.leases.latest("nope") is None


@pytest.mark.asyncio
async def test_overrides_request_decide_cancel_and_notify(state):
    state, store_settings = state
    requested = await state.overrides.request(
        id="o1",
        scope={"kind": "asset", "name": "pv"},
        layer="asset_override",
        target={"kind": "power_limit", "percent": 0},
        reason="negative prices",
        requested_by="user@example.com",
        end_at=NOW + dt.timedelta(hours=1),
        now=NOW,
    )
    assert requested.state == "requested"

    # the request notifies the dispatcher's channel
    import asyncpg

    connection = await asyncpg.connect(store_settings.dsn.replace("+asyncpg", ""))
    heard = asyncio.Event()
    await connection.add_listener(channel_for(store_settings.schema), lambda *_: heard.set())
    await state.overrides.request(
        id="o2",
        scope={"kind": "group", "name": "pv"},
        layer="group_override",
        target=None,
        reason="test",
        requested_by=None,
        end_at=NOW + dt.timedelta(hours=1),
        now=NOW,
    )
    await asyncio.wait_for(heard.wait(), timeout=5)
    await connection.close()

    assert [o.id for o in await state.overrides.list(states=("requested",))] == ["o1", "o2"]
    await state.overrides.decide("o1", "active", "fits the scope's assets", NOW)
    assert (await state.overrides.list(states=("active",)))[0].decided_reason == "fits the scope's assets"

    cancelled = await state.overrides.cancel("o1", NOW)
    assert cancelled is not None and cancelled.state == "cancelled"
    assert await state.overrides.cancel("o1", NOW) is None  # already cancelled: nothing to cancel
    assert await state.overrides.cancel("nope", NOW) is None

    with pytest.raises(ValueError, match="cannot be decided"):
        await state.overrides.decide("o1", "rejected", "too late", NOW)  # only requested ones may be decided


@pytest.mark.asyncio
async def test_decisions_append_and_filter(state):
    state, _ = state
    await state.decisions.append(
        Decision(
            at=NOW - dt.timedelta(minutes=15),
            group="pv",
            inputs={"p50": -10.0},
            outputs={"pv": None},
            version="dispatch-1",
        )
    )
    stored = await state.decisions.append(
        Decision(
            at=NOW,
            group="wind",
            inputs={"p50": -80.0},
            outputs={"wind": {"kind": "power_limit", "percent": 0}},
            version="dispatch-1",
        )
    )
    assert stored.id is not None
    assert len(await state.decisions.list()) == 2
    assert [d.group for d in await state.decisions.list(since=NOW)] == ["wind"]
    assert [d.group for d in await state.decisions.list(group="pv")] == ["pv"]


@pytest.mark.asyncio
async def test_the_migration_creates_the_api_and_dispatcher_roles_with_table_grants(state):
    _, store_settings = state
    import asyncpg

    connection = await asyncpg.connect(store_settings.dsn.replace("+asyncpg", ""))
    try:
        roles = await connection.fetch(
            "SELECT rolname FROM pg_roles WHERE rolname LIKE $1", f"cofy_{store_settings.schema}_%"
        )
        assert sorted(r["rolname"] for r in roles) == [
            f"cofy_{store_settings.schema}_api",
            f"cofy_{store_settings.schema}_dispatcher",
        ]
        # the API role writes overrides and reads twins, nothing more; the dispatcher the reverse
        api_overrides = await connection.fetchval(
            "SELECT has_table_privilege($1, $2, 'INSERT')",
            f"cofy_{store_settings.schema}_api",
            f'"{store_settings.schema}".overrides',
        )
        api_twins_write = await connection.fetchval(
            "SELECT has_table_privilege($1, $2, 'INSERT')",
            f"cofy_{store_settings.schema}_api",
            f'"{store_settings.schema}".twins',
        )
        dispatcher_twins_write = await connection.fetchval(
            "SELECT has_table_privilege($1, $2, 'INSERT')",
            f"cofy_{store_settings.schema}_dispatcher",
            f'"{store_settings.schema}".twins',
        )
        dispatcher_overrides_write = await connection.fetchval(
            "SELECT has_table_privilege($1, $2, 'INSERT')",
            f"cofy_{store_settings.schema}_dispatcher",
            f'"{store_settings.schema}".overrides',
        )
        assert api_overrides and not api_twins_write
        assert dispatcher_twins_write and not dispatcher_overrides_write
    finally:
        await connection.close()


@pytest.mark.asyncio
async def test_the_roles_cannot_cross_their_override_contract(state):
    """The trigger and column grants hold even if a process is compromised: tested as the roles themselves."""
    _, store_settings = state
    import asyncpg

    schema = store_settings.schema
    connection = await asyncpg.connect(store_settings.dsn.replace("+asyncpg", ""))
    try:
        # two requested overrides, inserted by the deployment identity
        for row_id in ("r1", "r2"):
            await connection.execute(
                f'INSERT INTO "{schema}"."overrides" (id, scope, layer, reason, state, requested_at, end_at) '
                f"VALUES ('{row_id}', '{{}}', 'asset_override', 'r', 'requested', now(), now() + interval '1 hour')"
            )
        await connection.execute(f'SET ROLE "cofy_{schema}_api"')
        # the API role may not decide (that is the dispatcher's transition)...
        with pytest.raises(asyncpg.PostgresError):
            await connection.execute(f"UPDATE \"{schema}\".\"overrides\" SET state = 'active' WHERE id = 'r1'")
        # ...nor touch the request's own columns
        with pytest.raises(asyncpg.exceptions.InsufficientPrivilegeError):
            await connection.execute(f'UPDATE "{schema}"."overrides" SET end_at = now() WHERE id = \'r1\'')
        # ...but it may cancel a requested override
        await connection.execute(
            f"UPDATE \"{schema}\".\"overrides\" SET state = 'cancelled', decided_at = now(), decided_reason = 'x' WHERE id = 'r1'"
        )
        await connection.execute("RESET ROLE")
        await connection.execute(f'SET ROLE "cofy_{schema}_dispatcher"')
        # the dispatcher role may not cancel...
        with pytest.raises(asyncpg.PostgresError):
            await connection.execute(f"UPDATE \"{schema}\".\"overrides\" SET state = 'cancelled' WHERE id = 'r2'")
        # ...but it may decide a requested one
        await connection.execute(
            f"UPDATE \"{schema}\".\"overrides\" SET state = 'active', decided_at = now(), decided_reason = 'x' WHERE id = 'r2'"
        )
        # ...and once active, not cancel it either
        with pytest.raises(asyncpg.PostgresError):
            await connection.execute(f"UPDATE \"{schema}\".\"overrides\" SET state = 'cancelled' WHERE id = 'r2'")
    finally:
        await connection.execute("RESET ROLE")
        await connection.close()
