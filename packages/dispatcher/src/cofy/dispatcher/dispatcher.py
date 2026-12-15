"""The dispatcher as a process: one active per community, woken by the store, ticking on a cadence.

D1: a separate process, one active per community through a Postgres advisory lock, so a settings
save never interrupts the loop and a second dispatcher cannot start over a live one. The lock is
held on a dedicated connection that is pinged every tick: if that connection dies, Postgres has
released the session lock, the ping fails, and the process exits instead of ticking on unlocked.
The store is the only thing the community API and this process share: the API writes override
requests and reads twins, this process writes twins, leases and decisions. It is woken by the
store's LISTEN/NOTIFY channel (per community schema) and ticks on a cadence regardless -
level-triggered, so a missed wake-up only delays a tick.
"""

import asyncio
import contextlib
import datetime as dt
import hashlib
import logging
from collections.abc import Mapping
from dataclasses import dataclass, field

import sqlalchemy as sa
from cofy.api import Asset, CofyAPI
from cofy.dispatch import DeviceChannel, Dispatcher, LoopSettings
from cofy.modules.dispatch import DispatchModule
from cofy.store import (
    DispatchStateLike,
    PostgresSeriesRepository,
    StoreSettings,
    channel_for,
    create_engine,
    dispatch_state,
)
from sqlalchemy.ext.asyncio import AsyncEngine

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DispatcherSettings:
    """How the process runs: the community's API, the store, the channel, the cadence, the signals."""

    cofy: CofyAPI
    store: StoreSettings
    channel: DeviceChannel
    tick: dt.timedelta = dt.timedelta(seconds=15)
    loop: LoopSettings = LoopSettings()
    signals: Mapping[str, str] = field(default_factory=dict)
    """The signal columns the strategies read, each mapped to the series id it is stored under."""


def lock_key(schema: str) -> int:
    """The advisory-lock key for a community schema: stable, and a different community never shares it."""
    return int.from_bytes(hashlib.sha256(f"cofy-dispatch:{schema}".encode()).digest()[:8], "big", signed=True)


def _asyncpg_dsn(dsn: str) -> str | None:
    """The DSN as asyncpg's own connect wants it, or None when the store's driver is not asyncpg."""
    url = sa.make_url(dsn)
    if url.get_driver_name() != "asyncpg":
        return None
    return url.render_as_string(hide_password=False).replace("postgresql+asyncpg://", "postgresql://", 1)


class CommunityDispatcher:
    """One community's dispatcher process: the lock, the wake-ups, and the loop."""

    def __init__(self, settings: DispatcherSettings, engine: AsyncEngine | None = None):
        self._settings = settings
        self._engine = engine or create_engine(settings.store)
        self._state = dispatch_state(self._engine, settings.store.schema)
        self._series = PostgresSeriesRepository(self._engine, settings.store.schema)
        module = next((m for m in settings.cofy.modules if isinstance(m, DispatchModule)), None)
        if module is None:
            raise ValueError("The community's settings have no dispatch module, so there is nothing to dispatch")
        self._module = module
        # the groups carry the resolved assets; an asset in no group is never commanded
        assets: dict[str, Asset] = {asset.name: asset for group in module.groups for asset in group.assets}
        self._loop = Dispatcher(
            groups=list(module.groups),
            assets=assets,
            twins=self._state.twins,
            leases=self._state.leases,
            overrides=self._state.overrides,
            decisions=self._state.decisions,
            channel=settings.channel,
            settings=settings.loop,
        )
        self._stop = asyncio.Event()
        self._wake = asyncio.Event()

    @property
    def settings(self) -> DispatcherSettings:
        return self._settings

    @property
    def state(self) -> DispatchStateLike:
        """The community's twins/leases/overrides/decisions in the store."""
        return self._state

    @property
    def series(self) -> PostgresSeriesRepository:
        """The community's series in the store - signals and recorded device traffic."""
        return self._series

    async def run(self) -> None:
        """Hold the community's advisory lock on a dedicated connection and tick until stopped.

        Without the lock, exit at once. The lock connection is pinged every tick: when it is gone the
        session lock is gone with it, and this process stops rather than tick on unlocked.
        """
        import asyncpg

        key = lock_key(self._settings.store.schema)
        dsn = _asyncpg_dsn(self._settings.store.dsn)
        if dsn is None:
            raise RuntimeError("cofy-dispatcher needs the store on asyncpg (COFY_STORE_DSN postgresql+asyncpg://...)")
        lock = await asyncpg.connect(dsn)
        try:
            if not await lock.fetchval("SELECT pg_try_advisory_lock($1)", key):
                raise RuntimeError(f"Another dispatcher holds the lock for schema {self._settings.store.schema!r}")
            logger.info("Dispatcher for schema %r holds the advisory lock", self._settings.store.schema)
            channel = channel_for(self._settings.store.schema)
            on_notify = lambda *_: self._wake.set()  # noqa: E731
            await lock.add_listener(channel, on_notify)
            try:
                await self._serve(lock)
            finally:
                with contextlib.suppress(Exception):
                    await lock.remove_listener(channel, on_notify)
        finally:
            with contextlib.suppress(Exception):
                await lock.fetchval("SELECT pg_advisory_unlock($1)", key)
                # if the connection is gone the unlock never ran, but Postgres released the
                # session lock with it - that is the case this suppresses
            await lock.close()

    async def _serve(self, lock) -> None:
        """Tick on the cadence, wake early on a store notification, until stopped."""
        while not self._stop.is_set():
            self._wake.clear()  # before the tick, so a notification during it is not lost
            await lock.fetchval("SELECT 1")  # the lock lives on this connection; dead means unlocked
            now = dt.datetime.now(dt.UTC)
            try:
                await self._loop.tick(now, signals=await self.read_signals(now))
            except Exception:
                # a failed tick is retried at the next one; the store's failure rule is inside the loop
                logger.exception("A tick failed; the next one retries")
            sleeper = asyncio.ensure_future(asyncio.sleep(self._settings.tick.total_seconds()))
            waker = asyncio.ensure_future(self._wake.wait())
            _done, pending = await asyncio.wait({sleeper, waker}, return_when=asyncio.FIRST_COMPLETED)
            for task in pending:
                task.cancel()

    async def read_signals(self, now: dt.datetime) -> Mapping[str, float] | None:
        """The signals' values at *now*: each column's latest stored row before it.

        A column with no row is left out - missing data is never read as zero, the strategy treats
        it as stale and the default layer decides.
        """
        values: dict[str, float] = {}
        for column, series_id in self._settings.signals.items():
            row = await self._series.latest(series_id, now + dt.timedelta(microseconds=1))
            if row is None:
                continue
            value = row.columns.get(column)
            if isinstance(value, bool) or not isinstance(value, int | float):
                continue
            values[column] = value
        return values

    def stop(self) -> None:
        """Ask the loop to stop; the current tick finishes first."""
        self._stop.set()
        self._wake.set()

    async def close(self) -> None:
        await self._engine.dispose()
