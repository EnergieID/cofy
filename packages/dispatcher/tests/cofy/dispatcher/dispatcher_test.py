"""Process-level tests against a real Postgres: the advisory lock, the NOTIFY wake, the seq fence, signal reads.

Set COFY_STORE_TEST_DSN to point elsewhere; without a reachable Postgres these tests skip.
"""

import asyncio
import datetime as dt
import os
import uuid

import pytest
import pytest_asyncio
from cofy.api import CofyAPI
from cofy.dispatch import LoopSettings, SimulatedChannel
from cofy.store import PostgresSeriesRepository, SeriesRow, StoreSettings, create_engine, dispatch_state
from cofy.store.cli import migrate

import tests.cofy.dispatcher.stubs as _stubs  # noqa: F401  (registers the test device and relay)
from cofy.dispatcher import CommunityDispatcher, DispatcherSettings, lock_key

TEST_DSN = "postgresql+asyncpg://postgres:postgres@localhost:54329/postgres"
QUARTER = dt.timedelta(minutes=15)
NOW = dt.datetime(2026, 12, 14, 12, 0, tzinfo=dt.UTC)

THRESHOLD = {
    "type": "threshold",
    "signal": "p50",
    "below": -50,
    "active": {"kind": "power_limit", "percent": 0},
    "inactive": {"kind": "power_limit", "percent": 100},
}


def config() -> dict:
    return {
        "type": "cofy_api",
        "integrations": [{"type": "test_device", "name": "broker"}],
        "assets": [{"type": "test_relay", "name": "pv", "integration": {"name": "broker"}}],
        "modules": [
            {
                "type": "dispatch",
                "name": "default",
                "groups": [
                    {
                        "type": "dispatch_group",
                        "name": "pv",
                        "assets": [{"type": "asset", "name": "pv"}],
                        "strategy": THRESHOLD,
                    }
                ],
            }
        ],
    }


def settings() -> StoreSettings:
    return StoreSettings(
        dsn=os.environ.get("COFY_STORE_TEST_DSN", TEST_DSN), schema=f"dispatcher_test_{uuid.uuid4().hex[:12]}"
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
async def store():
    import asyncpg

    store_settings = settings()
    if not await reachable(store_settings.dsn):
        pytest.skip("no Postgres reachable on COFY_STORE_TEST_DSN")
    try:
        await asyncio.to_thread(migrate, store_settings)
        yield store_settings
    finally:
        connection = await asyncpg.connect(store_settings.dsn.replace("+asyncpg", ""))
        await connection.execute(f'DROP SCHEMA IF EXISTS "{store_settings.schema}" CASCADE')
        await connection.close()


def make_dispatcher(
    store: StoreSettings, tick: dt.timedelta, signals: dict[str, str] | None = None, loop: LoopSettings | None = None
) -> CommunityDispatcher:
    now = lambda: dt.datetime.now(dt.UTC)  # noqa: E731
    channel = SimulatedChannel.with_devices({"pv": {"kind": "power_limit", "percent": 100}}, now)
    return CommunityDispatcher(
        DispatcherSettings(
            cofy=CofyAPI.create(config()),
            store=store,
            channel=channel,
            tick=tick,
            signals=signals or {},
            loop=loop or LoopSettings(),
        )
    )


async def wait_for(predicate, timeout: float = 10.0, what: str = "condition"):
    """Poll until *predicate* holds; fail with *what* when it does not within *timeout*."""
    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        if await predicate():
            return
        await asyncio.sleep(0.05)
    raise AssertionError(f"timed out waiting for {what}")


@pytest.mark.asyncio
async def test_the_advisory_lock_is_exclusive(store):
    import asyncpg

    first = make_dispatcher(store, dt.timedelta(seconds=60))
    task = asyncio.create_task(first.run())
    engine = create_engine(store)
    state = dispatch_state(engine, store.schema)
    try:
        # wait until the first dispatcher is actually ticking (a decision recorded): only then
        # is the lock surely held, so probing cannot race the acquisition itself
        await wait_for(lambda: _nonempty(state), what="the first dispatcher's first tick")
        key = lock_key(store.schema)

        async def held() -> bool:
            # asking for the lock ourselves is the direct check: false means the first dispatcher has it
            connection = await asyncpg.connect(store.dsn.replace("+asyncpg", ""))
            try:
                acquired = await connection.fetchval("SELECT pg_try_advisory_lock($1)", key)
                if acquired:
                    await connection.fetchval("SELECT pg_advisory_unlock($1)", key)
                return not acquired
            finally:
                await connection.close()

        await wait_for(held, what="the first dispatcher's lock")

        second = make_dispatcher(store, dt.timedelta(seconds=60))
        with pytest.raises(RuntimeError, match="Another dispatcher holds the lock"):
            await second.run()
        await second.close()
    finally:
        first.stop()
        await task
        await first.close()
        await engine.dispose()


@pytest.mark.asyncio
async def test_a_store_notify_wakes_the_loop_before_the_next_tick(store):
    """The tick cadence is a fallback, not the pace: an override request wakes the loop at once."""
    dispatcher = make_dispatcher(store, dt.timedelta(seconds=600))
    task = asyncio.create_task(dispatcher.run())
    engine = create_engine(store)
    state = dispatch_state(engine, store.schema)
    try:
        await wait_for(lambda: _nonempty(state), what="the first tick's decision")

        override = await state.overrides.request(
            id="ov1",
            scope={"kind": "asset", "name": "pv"},
            layer="asset_override",
            target={"kind": "power_limit", "percent": 0.0},
            reason="test",
            requested_by="user@example.com",
            end_at=dt.datetime.now(dt.UTC) + dt.timedelta(hours=1),
            now=dt.datetime.now(dt.UTC),
        )
        assert override.state == "requested"

        async def decided() -> bool:
            rows = await state.overrides.list()
            return bool(rows) and rows[0].state != "requested"

        # decided well inside the 600 s tick, so the LISTEN/NOTIFY wake did it
        await wait_for(decided, timeout=10, what="the override being decided")
        rows = await state.overrides.list()
        assert rows and rows[0].state == "active"
    finally:
        dispatcher.stop()
        await task
        await dispatcher.close()
        await engine.dispose()


async def _nonempty(state):
    return len(await state.decisions.list()) > 0


@pytest.mark.asyncio
async def test_the_seq_fence_survives_a_restart(store):
    """A restarted dispatcher cannot reset the sequence: the store allocates it, and it only moves forward."""
    engine = create_engine(store)
    await PostgresSeriesRepository(engine, store.schema).save(
        "forecast/price", [SeriesRow(NOW - QUARTER, NOW - QUARTER, {"p50": -80.0})]
    )
    # a short lease: it expires while no dispatcher runs, so the restarted one must issue a fresh one
    loop = LoopSettings(lease_ttl=dt.timedelta(seconds=2), renew_before=dt.timedelta(seconds=1))
    first = make_dispatcher(store, dt.timedelta(milliseconds=50), signals={"p50": "forecast/price"}, loop=loop)
    task = asyncio.create_task(first.run())
    state = dispatch_state(engine, store.schema)
    try:

        async def leased() -> bool:
            return await state.leases.latest("pv") is not None

        await wait_for(leased, what="the first lease")
        first_lease = await state.leases.latest("pv")
        assert first_lease is not None
        first_seq = first_lease.seq
    finally:
        first.stop()
        await task
        await first.close()

    await asyncio.sleep(3)  # the lease expires with no dispatcher running: the device falls back
    expired = await state.leases.latest("pv")
    assert expired is not None and expired.until < dt.datetime.now(dt.UTC)

    second = make_dispatcher(store, dt.timedelta(milliseconds=50), signals={"p50": "forecast/price"}, loop=loop)
    task = asyncio.create_task(second.run())
    try:

        async def moved() -> bool:
            lease = await state.leases.latest("pv")
            return lease is not None and lease.seq > first_seq

        await wait_for(moved, what="a newer lease after the restart")
        latest = await state.leases.latest("pv")
        assert latest is not None and latest.seq > first_seq
    finally:
        second.stop()
        await task
        await second.close()
        await engine.dispose()


@pytest.mark.asyncio
async def test_read_signals_takes_the_latest_issue_at_or_before_now(store):
    dispatcher = make_dispatcher(store, dt.timedelta(seconds=60), signals={"p50": "forecast/price"})
    series = PostgresSeriesRepository(create_engine(store), store.schema)
    await series.save(
        "forecast/price",
        [
            SeriesRow(NOW - QUARTER, NOW - dt.timedelta(minutes=20), {"p50": -10.0}),
            SeriesRow(NOW, NOW - dt.timedelta(minutes=5), {"p50": -80.0}),
            SeriesRow(NOW, NOW - dt.timedelta(minutes=1), {"p50": -99.0}),  # a revision, issued later
            SeriesRow(NOW + QUARTER, NOW, {"p50": -1.0}),  # a future timestamp: not yet a value "now"
        ],
    )
    try:
        # the latest issue of the latest timestamp at or before now; the future timestamp is excluded
        later = await dispatcher.read_signals(NOW + dt.timedelta(minutes=10))
        earlier = await dispatcher.read_signals(NOW - dt.timedelta(minutes=10))
        assert later is not None and later["p50"] == -99.0
        assert earlier is not None and earlier["p50"] == -10.0
        # a column no row carries is simply absent - never read as zero
        dispatcher2 = make_dispatcher(store, dt.timedelta(seconds=60), signals={"p90": "forecast/price"})
        without = await dispatcher2.read_signals(NOW + dt.timedelta(minutes=10))
        assert without is not None and "p90" not in without
        await dispatcher2.close()
    finally:
        await dispatcher.close()
