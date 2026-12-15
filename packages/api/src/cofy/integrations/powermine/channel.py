"""The listen-only dispatch channel over the legacy PowerMine broker: COFY's shadow of the fleet.

The channel subscribes to every asset's state topics and to the signal sources' topics. Device
traffic becomes `Report`s (twins fill from what the POC's broker already carries); signal values are
recorded as series through the integration, for the shadow report. `command` and `release` are
no-ops BY CONSTRUCTION: this class has no path that publishes to a device control topic, so the
shadow run can never touch the production fleet even if misconfigured - the POC keeps commanding
until the cutover, which is its own decision.

The connection is supervised: on a broker outage it reconnects with a delay, and while it is down
`available` is False - the loop then sends nothing (which is already nothing here) and reads nothing.
Needs `cofy-api[powermine]`."""

import asyncio
import contextlib
import datetime as dt
import logging
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any

from cofy.dispatch_protocol import Report

from .topics import parse_state, signal_value

if TYPE_CHECKING:
    from .integration import PowerMineIntegration

logger = logging.getLogger(__name__)


class PowerMineChannel:
    """`DeviceChannel` over the powermine integration: reports in, signal recording, never commands out."""

    def __init__(
        self,
        broker: "PowerMineIntegration",
        *,
        connect: Callable[[], Awaitable] | None = None,
        now: Callable[[], dt.datetime] | None = None,
    ):
        self._broker = broker
        self._connect = connect or broker._connect()
        self._now = now or (lambda: dt.datetime.now(dt.UTC))
        self._task: asyncio.Task | None = None
        self._connected = False
        self._pending: list[Report] = []
        # topic root -> asset name, from the fleet's prefixes; a message under a root belongs to that asset
        self._by_root: dict[str, str] = {}

    @property
    def available(self) -> bool:
        return self._connected

    async def start(self) -> None:
        """Open the integration's store (the signal series are recorded in it), then subscribe and listen."""
        await self._broker.start()
        roots = [prefix for asset in self._broker.assets for prefix in asset.prefixes]
        if len(set(roots)) != len(roots):
            raise ValueError("two legacy assets share a topic prefix; their traffic could not be told apart")
        self._by_root = {prefix: asset.name for asset in self._broker.assets for prefix in asset.prefixes}
        logger.warning(
            "powermine shadow channel started: listen-only, command/release are no-ops - no publish path exists"
        )
        self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
        self._connected = False
        await self._broker.stop()

    async def command(self, asset_id: str, target: dict[str, Any], seq: int, until: dt.datetime, reason: str) -> None:
        # shadow: COFY never commands the legacy fleet. The decision is still logged by the
        # dispatcher's store; this channel simply has no publish path to a control topic.
        logger.debug("shadow: not commanding %r (seq=%s): the POC owns the legacy fleet", asset_id, seq)

    async def release(self, asset_id: str, seq: int) -> None:
        logger.debug("shadow: not releasing %r (seq=%s)", asset_id, seq)

    async def collect(self) -> list[Report]:
        """The device reports received since the last call."""
        pending, self._pending = self._pending, []
        return pending

    # --- the supervised listener --------------------------------------------------------------------

    async def _run(self) -> None:
        from .integration import RECONNECT_DELAY

        while True:
            endpoint = None
            try:
                endpoint = await self._connect()
                self._connected = True
                filters = [f for asset in self._broker.assets for f in asset.state_filters()]
                filters += list(self._broker.signal_sources)
                for topic in filters:
                    await endpoint.subscribe(topic)
                logger.info("Listening to the legacy fleet (%d filters)", len(filters))
                while True:
                    # no timeout: an idle broker is not a lost connection - the keepalive detects a dead one
                    topic, payload = await endpoint.receive(None)
                    await self._handle(topic, payload)
            except asyncio.CancelledError:
                raise
            except Exception as error:
                logger.warning("Legacy broker connection lost: %s", error)
            finally:
                self._connected = False
                if endpoint is not None:
                    with contextlib.suppress(Exception):
                        await endpoint.disconnect()
            await asyncio.sleep(RECONNECT_DELAY)

    async def _handle(self, topic: str, payload: bytes) -> None:
        root = topic.split("/", 1)[0]
        if topic in self._broker.signal_sources:
            value = signal_value(payload)
            if value is not None:
                try:
                    await self._broker.record_signal(topic, value, self._now())
                except Exception:
                    logger.warning("Could not record the signal on %s", topic, exc_info=True)
            return
        asset_id = self._by_root.get(root)
        if asset_id is None:
            return
        applied = parse_state(topic, payload)
        if applied is not None:
            self._pending.append(Report(asset_id=asset_id, state=applied, at=self._now(), online=True))
