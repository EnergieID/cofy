"""The loop: leases in and out, overrides, verdicts, and the two failure rules - with simulated devices."""

import datetime as dt

import pytest
from cofy.api import Asset
from cofy.api.families import PowerLimit, PowerLimitCapability
from cofy.modules.dispatch import DispatchGroup, ThresholdStrategy

from cofy.dispatch import Dispatcher, LoopSettings, SimulatedChannel
from tests.cofy.dispatch.memory_state import InMemoryState

T0 = dt.datetime(2026, 12, 14, 10, 0, tzinfo=dt.UTC)
DEFAULT = {"kind": "power_limit", "percent": 100}
CURTAILED = {"kind": "power_limit", "percent": 0}


class Relay(Asset):
    """A power-limit asset: only its name and capability matter to the loop."""

    def capability(self) -> PowerLimitCapability:
        return PowerLimitCapability()


class Clock:
    def __init__(self, start: dt.datetime = T0):
        self.now = start

    def __call__(self) -> dt.datetime:
        return self.now

    def advance(self, delta: dt.timedelta) -> None:
        self.now += delta


def threshold_group(*assets: Relay) -> DispatchGroup:
    return DispatchGroup(
        name="pv",
        assets=list(assets),
        strategy=ThresholdStrategy(
            signal="p50", below=-50.0, confirm=[], active=PowerLimit(percent=0), inactive=PowerLimit(percent=100)
        ),
    )


def make(clock: Clock, state: InMemoryState | None = None, channel: SimulatedChannel | None = None, assets=("pv",)):
    state = state or InMemoryState()
    relays = {name: Relay(name) for name in assets}
    group = threshold_group(*relays.values())
    channel = channel or SimulatedChannel.with_devices({name: DEFAULT for name in assets}, clock)
    dispatcher = Dispatcher(
        groups=[group],
        assets=relays,
        twins=state.twins,
        leases=state.leases,
        overrides=state.overrides,
        decisions=state.decisions,
        channel=channel,
        settings=LoopSettings(lease_ttl=dt.timedelta(seconds=120), renew_before=dt.timedelta(seconds=55)),
        now=clock,
    )
    return dispatcher, state, channel, group


@pytest.mark.asyncio
async def test_a_negative_signal_curtails_and_the_device_conforms():
    clock = Clock()
    dispatcher, state, channel, _ = make(clock)

    result = await dispatcher.tick(signals={"p50": -80.0})

    assert result.ran and result.leases_issued == 1
    twin = await state.twins.get("pv")
    assert twin.desired == CURTAILED
    assert twin.desired_layer == "strategy"
    assert twin.lease_seq == 1 and twin.lease_until == clock.now + dt.timedelta(seconds=120)
    assert channel.devices["pv"].report().state == CURTAILED  # the device got the lease and applied it
    assert twin.verdict == "conforming"  # its report matches the desired state
    decision = (await state.decisions.list(group="pv"))[-1]
    assert decision.inputs == {"p50": -80.0} and decision.outputs == {"pv": CURTAILED}


@pytest.mark.asyncio
async def test_a_stale_signal_releases_the_lease_and_the_device_falls_back():
    clock = Clock()
    dispatcher, state, channel, _ = make(clock)
    await dispatcher.tick(signals={"p50": -80.0})
    assert channel.devices["pv"].report().state == CURTAILED

    clock.advance(dt.timedelta(seconds=60))  # lease still live, so the release is sent
    result = await dispatcher.tick(signals=None)  # nothing trustworthy to read

    assert result.releases == 1
    twin = await state.twins.get("pv")
    assert twin.desired == DEFAULT and twin.desired_layer == "default"
    assert twin.lease_seq is None
    assert channel.devices["pv"].report().state == DEFAULT


@pytest.mark.asyncio
async def test_killing_the_dispatcher_mid_curtailment_leaves_the_device_falling_back_by_itself():
    clock = Clock()
    dispatcher, state, channel, _ = make(clock)
    await dispatcher.tick(signals={"p50": -80.0})
    assert channel.devices["pv"].report().state == CURTAILED

    # the dispatcher dies: no more ticks; the device's own timer expires the lease
    clock.advance(dt.timedelta(seconds=121))
    channel.tick()

    assert channel.devices["pv"].report().state == DEFAULT  # fell back without any command
    assert (await state.twins.get("pv")).desired == CURTAILED  # the store still says curtailed: nothing was released


@pytest.mark.asyncio
async def test_a_restarted_dispatcher_resumes_without_toggling_while_the_lease_is_alive():
    clock = Clock()
    state = InMemoryState()
    dispatcher, _, channel, _ = make(clock, state=state)
    await dispatcher.tick(signals={"p50": -80.0})
    twin_before = await state.twins.get("pv")
    assert twin_before is not None
    seq_before = twin_before.lease_seq

    clock.advance(dt.timedelta(seconds=60))  # lease still alive (until T0+120s), renewal not yet due
    restarted, _, _, _ = make(clock, state=state, channel=channel)
    result = await restarted.tick(signals={"p50": -80.0})

    assert result.leases_issued == 0  # no new lease: the old one is still live
    twin_after = await state.twins.get("pv")
    assert twin_after is not None and twin_after.lease_seq == seq_before  # the fence: the seq did not reset
    assert channel.devices["pv"].report().state == CURTAILED  # still curtailed, no toggle


@pytest.mark.asyncio
async def test_a_restart_after_the_lease_expired_reissues_it():
    clock = Clock()
    state = InMemoryState()
    dispatcher, _, channel, _ = make(clock, state=state)
    await dispatcher.tick(signals={"p50": -80.0})

    clock.advance(dt.timedelta(seconds=121))
    channel.tick()
    assert channel.devices["pv"].report().state == DEFAULT

    restarted, _, _, _ = make(clock, state=state, channel=channel)
    result = await restarted.tick(signals={"p50": -80.0})

    assert result.leases_issued == 1
    assert channel.devices["pv"].report().state == CURTAILED
    latest = await state.leases.latest("pv")
    assert latest is not None and latest.seq == 2  # the seq moved forward, never reset


@pytest.mark.asyncio
async def test_no_tick_runs_without_the_store_and_nothing_is_commanded():
    clock = Clock()
    dispatcher, state, channel, _ = make(clock)

    class Down:
        async def list(self):
            raise ConnectionError("postgres is down")

    dispatcher._twins = Down()  # the store is unreachable
    result = await dispatcher.tick(signals={"p50": -80.0})

    assert not result.ran
    assert channel.devices["pv"].report().state == DEFAULT  # no command went out


@pytest.mark.asyncio
async def test_a_channel_outage_stops_commands_and_the_resume_is_staggered():
    clock = Clock()
    dispatcher, state, channel, _ = make(clock, assets=("a", "b", "c", "d"))
    await dispatcher.tick(signals={"p50": -80.0})
    assert all(channel.devices[n].report().state == CURTAILED for n in "abcd")

    channel.fail()
    clock.advance(dt.timedelta(seconds=121))  # leases expire on the devices, all four fall back
    channel.tick()
    await dispatcher.tick(signals={"p50": -80.0})  # channel down: nothing is sent
    assert all(channel.devices[n].report().state == DEFAULT for n in "abcd")

    channel.heal()
    dispatcher._settings = LoopSettings(
        lease_ttl=dt.timedelta(seconds=120), renew_before=dt.timedelta(seconds=55), resume_max_per_tick=2
    )
    await dispatcher.tick(signals={"p50": -80.0})  # resume: at most 2 re-commanded this tick
    curtailed = [n for n in "abcd" if channel.devices[n].report().state == CURTAILED]
    assert len(curtailed) == 2  # staggered, not the whole fleet at once

    await dispatcher.tick(signals={"p50": -80.0})
    assert all(channel.devices[n].report().state == CURTAILED for n in "abcd")


@pytest.mark.asyncio
async def test_an_override_wins_over_the_strategy_and_a_bad_one_is_rejected_with_reason():
    clock = Clock()
    dispatcher, state, channel, _ = make(clock)
    await dispatcher.tick(signals={"p50": 10.0})  # no curtailment
    assert channel.devices["pv"].report().state == DEFAULT

    await state.overrides.request(
        id="o1",
        scope={"kind": "asset", "name": "pv"},
        layer="asset_override",
        target=CURTAILED,
        reason="inverter test",
        requested_by="ann",
        end_at=clock.now + dt.timedelta(hours=1),
        now=clock.now,
    )
    await state.overrides.request(
        id="o2",
        scope={"kind": "asset", "name": "pv"},
        layer="asset_override",
        target={"kind": "power_limit", "percent": 150},
        reason="typo",
        requested_by="ann",
        end_at=clock.now + dt.timedelta(hours=1),
        now=clock.now,
    )
    result = await dispatcher.tick(signals={"p50": 10.0})

    assert set(result.overrides_decided) == {"o1", "o2"}
    o1, o2 = await state.overrides.list()
    assert o1.state == "active" and o2.state == "rejected" and "150" in o2.decided_reason
    twin = await state.twins.get("pv")
    assert twin.desired == CURTAILED and twin.desired_layer == "asset_override"
    assert channel.devices["pv"].report().state == CURTAILED


@pytest.mark.asyncio
async def test_a_signal_override_replaces_the_input():
    clock = Clock()
    dispatcher, state, channel, _ = make(clock)
    await state.overrides.request(
        id="s1",
        scope={"kind": "signal", "name": "p50"},
        layer="signal_override",
        target={"value": -80.0},
        reason="treat the next hour as deeply negative",
        requested_by="ann",
        end_at=clock.now + dt.timedelta(hours=1),
        now=clock.now,
    )

    await dispatcher.tick(signals={"p50": 10.0})  # the real signal says no, the override says yes

    assert channel.devices["pv"].report().state == CURTAILED
    assert (await state.twins.get("pv")).desired == CURTAILED


@pytest.mark.asyncio
async def test_an_expired_override_stops_applying():
    clock = Clock()
    dispatcher, state, channel, _ = make(clock)
    await state.overrides.request(
        id="o1",
        scope={"kind": "asset", "name": "pv"},
        layer="asset_override",
        target=CURTAILED,
        reason="test",
        requested_by="ann",
        end_at=clock.now + dt.timedelta(minutes=30),
        now=clock.now,
    )
    await dispatcher.tick(signals={"p50": 10.0})
    assert channel.devices["pv"].report().state == CURTAILED

    clock.advance(dt.timedelta(minutes=31))
    await dispatcher.tick(signals={"p50": 10.0})

    assert channel.devices["pv"].report().state == DEFAULT
    assert (await state.twins.get("pv")).desired == DEFAULT


@pytest.mark.asyncio
async def test_observe_stores_a_broker_report_and_recomputes_the_verdict():
    """The broker integration's path: a device report arrives between ticks."""
    clock = Clock()
    dispatcher, state, channel, _ = make(clock)
    await dispatcher.tick(signals={"p50": -80.0})
    twin = await state.twins.get("pv")
    assert twin is not None and twin.verdict == "conforming"  # the simulated device reported at once

    await dispatcher.observe("pv", CURTAILED, clock.now)
    twin = await state.twins.get("pv")
    assert twin is not None and twin.reported == CURTAILED and twin.verdict == "conforming"

    await dispatcher.observe("pv", DEFAULT, clock.now)  # the device reports something else
    twin = await state.twins.get("pv")
    assert twin is not None and twin.verdict == "reports_something_else"

    await dispatcher.observe("pv", DEFAULT, clock.now, online=False)
    twin = await state.twins.get("pv")
    assert twin is not None and twin.verdict == "offline"


@pytest.mark.asyncio
async def test_override_rejections_name_the_reason():
    clock = Clock()
    dispatcher, state, channel, _ = make(clock)
    cases = [
        ({"kind": "asset", "name": "ghost"}, "asset_override", CURTAILED, "no asset named"),
        ({"kind": "group", "name": "ghost"}, "group_override", CURTAILED, "no group named"),
        ({"kind": "asset", "name": "pv"}, "strategy", CURTAILED, "does not match scope"),
        (
            {"kind": "signal", "name": "p50"},
            "signal_override",
            {"kind": "power_limit", "percent": 0},
            "must be a value",
        ),
        ({"kind": "asset", "name": "pv"}, "asset_override", None, "no target state"),
        ({"kind": "asset", "name": "pv"}, "asset_override", {"kind": "nope"}, "no desired state"),
    ]
    for i, (scope, layer, target, _fragment) in enumerate(cases):
        await state.overrides.request(
            id=f"bad{i}",
            scope=scope,
            layer=layer,
            target=target,
            reason="?",
            requested_by=None,
            end_at=clock.now + dt.timedelta(hours=1),
            now=clock.now,
        )
    result = await dispatcher.tick(signals={"p50": 10.0})
    assert len(result.overrides_decided) == len(cases)
    decided = {o.id: o for o in await state.overrides.list(states=("rejected",))}
    for i, (_scope, _layer, _target, fragment) in enumerate(cases):
        assert fragment in decided[f"bad{i}"].decided_reason
    assert channel.devices["pv"].report().state == DEFAULT  # nothing was commanded


@pytest.mark.asyncio
async def test_a_too_far_out_override_is_rejected_and_a_past_one_too():
    clock = Clock()
    dispatcher, state, channel, _ = make(clock)
    await state.overrides.request(
        id="far",
        scope={"kind": "community", "name": "demo"},
        layer="emergency",
        target=CURTAILED,
        reason="?",
        requested_by=None,
        end_at=clock.now + dt.timedelta(days=8),
        now=clock.now,
    )
    await state.overrides.request(
        id="past",
        scope={"kind": "community", "name": "demo"},
        layer="emergency",
        target=CURTAILED,
        reason="?",
        requested_by=None,
        end_at=clock.now + dt.timedelta(hours=1),
        now=clock.now + dt.timedelta(hours=2),
    )
    clock.advance(dt.timedelta(hours=2))  # the "past" override's end time has now passed
    await dispatcher.tick(signals={"p50": 10.0})
    decided = {o.id: o for o in await state.overrides.list(states=("rejected",))}
    assert "more than" in decided["far"].decided_reason
    assert "already passed" in decided["past"].decided_reason


@pytest.mark.asyncio
async def test_an_asset_that_fell_back_just_now_is_left_alone_on_resume():
    clock = Clock()
    dispatcher, state, channel, _ = make(clock)
    dispatcher._settings = LoopSettings(
        lease_ttl=dt.timedelta(seconds=60),
        renew_before=dt.timedelta(seconds=30),
        resume_max_per_tick=8,
        min_fallback=dt.timedelta(minutes=10),
    )
    await dispatcher.tick(signals={"p50": -80.0})
    assert channel.devices["pv"].report().state == CURTAILED

    channel.fail()
    clock.advance(dt.timedelta(seconds=61))
    channel.tick()  # the device falls back
    await dispatcher.tick(signals={"p50": -80.0})  # nothing sent, channel down
    assert channel.devices["pv"].report().state == DEFAULT

    channel.heal()
    clock.advance(dt.timedelta(seconds=5))  # fell back only 5s ago, less than min_fallback
    await dispatcher.tick(signals={"p50": -80.0})
    assert channel.devices["pv"].report().state == DEFAULT  # left alone, still in fallback

    clock.advance(dt.timedelta(minutes=10))  # now long enough in fallback
    await dispatcher.tick(signals={"p50": -80.0})
    assert channel.devices["pv"].report().state == CURTAILED


class BrokenCollect:
    """A channel whose collect() raises: observations must not fail the tick."""

    @property
    def available(self):
        return True

    async def command(self, *args):
        raise AssertionError("not called in this test")

    async def release(self, *args):
        pass

    async def collect(self):
        raise ConnectionError("reports are broken")


@pytest.mark.asyncio
async def test_a_failing_collect_does_not_fail_the_tick():
    clock = Clock()
    dispatcher, state, channel, _ = make(clock)
    dispatcher._channel = BrokenCollect()  # type: ignore[assignment]
    result = await dispatcher.tick(signals={"p50": 10.0})
    assert result.ran  # the tick ran; only the observation was skipped
