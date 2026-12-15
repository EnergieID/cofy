"""The listen-only channel over the legacy broker, on the in-memory broker: reports in, signals
recorded, and structurally never a command out."""

import asyncio
import datetime as dt

import pytest
from cofy.dispatch_protocol.memory import MemoryBroker
from cofy.store import SeriesRow

from cofy.api import CofyAPI
from cofy.integrations.powermine import PowerMineIntegration
from cofy.integrations.powermine.channel import PowerMineChannel
from cofy.modules.discovery import discover_all_types

discover_all_types()

SIGNAL_TOPIC = "sig-1/PUB/CH1"


class FakeRepository:
    """A SeriesRepository that keeps rows in memory."""

    def __init__(self):
        self.saved: dict[str, list[SeriesRow]] = {}

    async def save(self, series_id: str, rows: list[SeriesRow]) -> None:
        self.saved.setdefault(series_id, []).extend(rows)

    async def read(self, series_id, start, end, *, as_of=None):
        return [r for r in self.saved.get(series_id, []) if start <= r.timestamp < end]

    async def latest_issue(self, series_id):
        rows = self.saved.get(series_id, [])
        return max((r.issued_at for r in rows), default=None)

    async def latest(self, series_id, end):
        rows = [r for r in self.saved.get(series_id, []) if r.timestamp < end]
        return max(rows, key=lambda r: r.timestamp, default=None)


def make_broker():
    """A memory broker with the listen credential (read-only) and a device that may write its own topics."""
    broker = MemoryBroker()
    broker.credentials["listen"] = "pw"
    broker.credentials["device"] = "pw-d"
    broker.acls["listen"] = [("#", "read")]
    broker.acls["device"] = [("aabbccddeeff/#", "write"), ("shellypro1-xyz/#", "write"), (SIGNAL_TOPIC, "write")]
    return broker


@pytest.fixture()
def fleet():
    repository = FakeRepository()
    app = CofyAPI.create(
        {
            "type": "cofy_api",
            "integrations": [
                {
                    "type": "powermine",
                    "host": "unused",
                    "tls": False,
                    "username": "listen",
                    "password": {"value": "pw"},
                    "signal_sources": [SIGNAL_TOPIC],
                }
            ],
            "assets": [
                {"type": "legacy_relay", "name": "elan-1", "prefixes": ["aabbccddeeff"]},
                {"type": "legacy_relay", "name": "shelly-1", "prefixes": ["shellypro1-xyz"]},
            ],
            "modules": [
                {
                    "type": "dispatch",
                    "groups": [
                        {
                            "name": "g",
                            "assets": [{"type": "asset", "name": "elan-1"}, {"type": "asset", "name": "shelly-1"}],
                            "strategy": {
                                "type": "threshold",
                                "signal": "p50",
                                "below": -50,
                                "active": {"kind": "power_limit", "percent": 0},
                                "inactive": {"kind": "power_limit", "percent": 100},
                            },
                        }
                    ],
                }
            ],
        }
    )
    integration = next(i for i in app.integrations if isinstance(i, PowerMineIntegration))
    integration._repository = repository
    return integration, repository


async def wait_for(condition, timeout=5.0):
    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        if condition():
            return True
        await asyncio.sleep(0.02)
    return False


@pytest.mark.asyncio
async def test_channel_collects_reports_and_records_signals_but_never_commands(fleet, monkeypatch):
    integration, repository = fleet
    broker = make_broker()
    published: list[tuple[str, bytes]] = []
    real_publish = MemoryBroker._publish

    def spy(self, username, topic, payload, retained, expiry):
        if username == "listen":
            published.append((topic, payload))
        return real_publish(self, username, topic, payload, retained, expiry)

    monkeypatch.setattr(MemoryBroker, "_publish", spy)
    channel = PowerMineChannel(integration, connect=lambda: broker.connect("listen", "pw"))
    await channel.start()
    device = await broker.connect("device", "pw-d")
    # the legacy device traffic arrives: relay state, status, and the POC's signal
    await device.publish("aabbccddeeff/GET/REL/CH1", b"1", retained=True)
    await device.publish("shellypro1-xyz/status", b'{"relay": 0}', retained=True)
    await device.publish(SIGNAL_TOPIC, b"1", retained=True)

    assert await wait_for(lambda: len(repository.saved.get(integration.signal_series_id(SIGNAL_TOPIC), [])) >= 1)
    assert await wait_for(lambda: len(channel._pending) >= 2)
    reports = await channel.collect()
    by_asset = {r.asset_id: r for r in reports}
    assert by_asset["elan-1"].state == {"kind": "power_limit", "percent": 0.0}
    assert by_asset["shelly-1"].state == {"kind": "power_limit", "percent": 100.0}
    assert all(r.online for r in reports)
    rows = repository.saved[integration.signal_series_id(SIGNAL_TOPIC)]
    assert [r.columns["value"] for r in rows] == [1.0]

    # the shadow never commands: command/release publish nothing at all
    published.clear()
    await channel.command(
        "elan-1",
        {"kind": "power_limit", "percent": 0},
        seq=1,
        until=dt.datetime.now(dt.UTC) + dt.timedelta(minutes=15),
        reason="test",
    )
    await channel.release("elan-1", seq=2)
    await asyncio.sleep(0.1)
    assert published == []
    await channel.stop()
    assert not channel.available


@pytest.mark.asyncio
async def test_channel_unavailable_until_connected(fleet):
    integration, _ = fleet
    broker = make_broker()
    channel = PowerMineChannel(integration, connect=lambda: broker.connect("listen", "pw"))
    assert not channel.available
    await channel.start()
    assert await wait_for(lambda: channel.available)
    await channel.stop()
    assert not channel.available


@pytest.mark.asyncio
async def test_start_opens_the_integration_store_so_signals_are_recorded(fleet, monkeypatch):
    integration, repository = fleet
    integration._repository = None  # as when the dispatcher process starts the channel without the runner's lifespan
    monkeypatch.setenv("COFY_STORE_DSN", "postgresql+asyncpg://postgres:postgres@localhost:54329/postgres")
    monkeypatch.delenv("COFY_STORE_SCHEMA", raising=False)
    broker = make_broker()
    channel = PowerMineChannel(integration, connect=lambda: broker.connect("listen", "pw"))
    await channel.start()
    try:
        assert integration._repository is not None  # the store was opened by start, not left to the runner
    finally:
        await channel.stop()
    assert integration._repository is None  # and stop closed it again


@pytest.mark.asyncio
async def test_duplicate_prefixes_across_assets_are_refused():
    app = CofyAPI.create(
        {
            "type": "cofy_api",
            "integrations": [
                {
                    "type": "powermine",
                    "host": "unused",
                    "tls": False,
                    "username": "listen",
                    "password": {"value": "pw"},
                }
            ],
            "assets": [
                {"type": "legacy_relay", "name": "a", "prefixes": ["aabb"]},
                {"type": "legacy_relay", "name": "b", "prefixes": ["aabb"]},
            ],
            "modules": [
                {
                    "type": "dispatch",
                    "groups": [
                        {
                            "name": "g",
                            "assets": [{"type": "asset", "name": "a"}, {"type": "asset", "name": "b"}],
                            "strategy": {
                                "type": "threshold",
                                "signal": "p50",
                                "below": -50,
                                "active": {"kind": "power_limit", "percent": 0},
                                "inactive": {"kind": "power_limit", "percent": 100},
                            },
                        }
                    ],
                }
            ],
        }
    )
    integration = next(i for i in app.integrations if isinstance(i, PowerMineIntegration))
    integration._repository = FakeRepository()
    channel = PowerMineChannel(integration, connect=lambda: make_broker().connect("listen", "pw"))
    with pytest.raises(ValueError, match="share a topic prefix"):
        await channel.start()
