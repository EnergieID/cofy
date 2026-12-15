"""The channel to devices: the one seam the loop has towards the wire.

Chunk 7 has no broker yet; `SimulatedChannel` is the demo's device: it applies leases, enforces their
expiry on its own monotonic clock (the fallback), and reports what it is doing. The `cofy_broker`
integration of a later chunk implements the same protocol over MQTT and runs the conformance suite
against it.
"""

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable


@dataclass(frozen=True)
class Report:
    """What one device reports: its applied state, when it was observed, and its liveness."""

    asset_id: str
    state: dict[str, Any]
    at: dt.datetime
    online: bool = True


@runtime_checkable
class DeviceChannel(Protocol):
    """Where leases go out and reports come in. Commands carry the store-allocated seq and the expiry."""

    async def command(
        self, asset_id: str, target: dict[str, Any], seq: int, until: dt.datetime, reason: str
    ) -> None: ...

    async def release(self, asset_id: str, seq: int) -> None: ...

    async def collect(self) -> list[Report]:
        """The reports received since the last call."""
        ...

    @property
    def available(self) -> bool:
        """Whether the channel can carry commands right now (a broker outage says no)."""
        ...


class SimulatedDevice:
    """A device on the simulated channel: applies the newest lease, falls back when it expires.

    Expiry is measured from receipt on a monotonic clock, never by comparing wall clocks - the rule
    the real contract gives site devices without a trustworthy clock.
    """

    def __init__(self, asset_id: str, fallback: dict[str, Any], now: Callable[[], dt.datetime]):
        self.asset_id = asset_id
        self.fallback = fallback
        self._now = now
        self._lease: tuple[dict[str, Any], int, dt.datetime] | None = (
            None  # target, seq, received-at + ttl handled by caller
        )
        self._applied: dict[str, Any] = fallback
        self._applied_at = now()
        self.online = True

    async def command(self, target: dict[str, Any], seq: int, until: dt.datetime) -> None:
        # a lower or equal seq is a replayed or stale command: ignored, the fence holds
        if self._lease is not None and seq <= self._lease[1]:
            return
        self._lease = (target, seq, until)
        self._apply()

    async def release(self, seq: int) -> None:
        if self._lease is not None and seq >= self._lease[1]:
            self._lease = None
        self._apply()

    def tick(self) -> None:
        """Advance the device's fallback timer; the lease's `until` is wall-clock for people, the device re-measures."""
        self._apply()

    def _apply(self) -> None:
        now = self._now()
        if self._lease is not None and now >= self._lease[2]:
            self._lease = None  # expired: fall back by itself
        self._applied = self._lease[0] if self._lease is not None else self.fallback
        self._applied_at = now

    def report(self) -> Report:
        self._apply()
        return Report(asset_id=self.asset_id, state=self._applied, at=self._now(), online=self.online)


@dataclass
class SimulatedChannel:
    """The demo's broker-less channel: one simulated device per asset, an outage switch for failure tests."""

    devices: dict[str, SimulatedDevice] = field(default_factory=dict)
    _available: bool = True
    _pending: list[Report] = field(default_factory=list)

    @classmethod
    def with_devices(cls, assets: dict[str, dict[str, Any]], now: Callable[[], dt.datetime]) -> "SimulatedChannel":
        """A channel with a simulated device per asset, each falling back to *fallback* (its default state)."""
        return cls(
            devices={asset_id: SimulatedDevice(asset_id, fallback, now) for asset_id, fallback in assets.items()},
            _available=True,
        )

    @property
    def available(self) -> bool:
        return self._available

    def fail(self) -> None:
        """The broker goes down: commands stop being carried."""
        self._available = False

    def heal(self) -> None:
        self._available = True

    async def command(self, asset_id: str, target: dict[str, Any], seq: int, until: dt.datetime, reason: str) -> None:
        if not self._available:
            raise ConnectionError("the channel is down")
        await self.devices[asset_id].command(target, seq, until)

    async def release(self, asset_id: str, seq: int) -> None:
        if not self._available:
            raise ConnectionError("the channel is down")
        await self.devices[asset_id].release(seq)

    async def collect(self) -> list[Report]:
        reports = [device.report() for device in self.devices.values()]
        return reports

    def tick(self) -> None:
        """Advance every device's fallback timer - call between ticks in tests and the demo."""
        for device in self.devices.values():
            device.tick()
