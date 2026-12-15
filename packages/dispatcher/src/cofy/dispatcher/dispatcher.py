"""The dispatcher as a process: one active per community, woken by the store, ticking on a cadence.

D1: a separate process, one active per community through a Postgres advisory lock, so a settings
save never interrupts the loop and a second dispatcher cannot start over a live one. The store is
the only thing the community API and this process share: the API writes override requests and reads
twins, this process writes twins, leases and decisions. It is woken by the store's LISTEN/NOTIFY
channel and ticks on a cadence regardless - level-triggered, so a missed wake-up only delays a tick.
"""

import asyncio
import datetime as dt
import hashlib
import logging
from collections.abc import Mapping
from dataclasses import dataclass, field

import sqlalchemy as sa
from cofy.api import Asset, CofyAPI
from cofy.dispatch import DeviceChannel, Dispatcher, LoopSettings
from cofy.modules.dispatch import DispatchModule
from cofy.store import LEASE_CHANNEL, PostgresSeriesRepository, StoreSettings, create_engine, dispatch_state
from sqlalchemy.ext.asyncio import AsyncEngine

logger = logging.getLogger(__name__)

_EPOCH = dt.datetime(1, 1, 1, tzinfo=dt.UTC)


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

    async def run(self) -> None:
        """Hold the community's advisory lock and tick until stopped; without the lock, exit at once."""
        key = lock_key(self._settings.store.schema)
        async with self._engine.connect() as conn:
            locked = await conn.scalar(sa.text("SELECT pg_try_advisory_lock(:key)").bindparams(key=key))
            if not locked:
                raise RuntimeError(f"Another dispatcher holds the lock for schema {self._settings.store.schema!r}")
            logger.info("Dispatcher for schema %r holds the advisory lock", self._settings.store.schema)
            try:
                await self._serve()
            finally:
                await conn.execute(sa.text("SELECT pg_advisory_unlock(:key)").bindparams(key=key))
                await conn.commit()

    async def _serve(self) -> None:
        """Tick on the cadence, wake early on a store notification, until stopped."""
        listener = await self._start_listener()
        try:
            while not self._stop.is_set():
                self._wake.clear()  # before the tick, so a notification during it is not lost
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
        finally:
            await self._stop_listener(listener)

    async def _start_listener(self) -> asyncio.Task | None:
        """LISTEN on the store's channel on a dedicated connection; None when the driver cannot (polling remains)."""
        import asyncpg

        dsn = _asyncpg_dsn(self._settings.store.dsn)
        if dsn is None:
            return None

        async def listen() -> None:
            connection = await asyncpg.connect(dsn)
            try:
                await connection.add_listener(LEASE_CHANNEL, lambda *_: self._wake.set())
                await self._stop.wait()
            finally:
                await connection.close()

        return asyncio.ensure_future(listen())

    async def _stop_listener(self, listener: asyncio.Task | None) -> None:
        if listener is None:
            return
        self._wake.set()  # unblock the listener's wait on _stop, which stop() also sets
        await listener

    async def read_signals(self, now: dt.datetime) -> Mapping[str, float] | None:
        """The signals' values at *now*: each column's latest stored row at or before it.

        A column with no row is left out - missing data is never read as zero, the strategy treats
        it as stale and the default layer decides.
        """
        values: dict[str, float] = {}
        for column, series_id in self._settings.signals.items():
            rows = await self._series.read(series_id, _EPOCH, now + dt.timedelta(microseconds=1))
            if not rows:
                continue
            value = rows[-1].columns.get(column)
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
