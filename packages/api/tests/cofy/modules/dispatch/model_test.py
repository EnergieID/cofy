"""Arbitration through the layer stack, and the planner's hold, across a DST change too."""

import datetime as dt
from zoneinfo import ZoneInfo

import pytest

from cofy.api.families import BatterySetpoint, PowerLimit, Stage, StageCapability
from cofy.modules.dispatch import (
    Comparison,
    Decision,
    DirectiveResponse,
    DirectiveStrategy,
    DispatchGroup,
    Planner,
    SignalError,
    TableRow,
    TableStrategy,
    Target,
    arbitrate,
    value_of,
)
from tests.cofy.api.asset_test import StubDeviceSettings  # noqa: F401  (registers the test device)
from tests.cofy.modules.dispatch.stubs import TestBattery, TestEboiler, TestRelay

BRUSSELS = ZoneInfo("Europe/Brussels")
WHEN = dt.datetime(2026, 5, 10, 12, 0, tzinfo=dt.UTC)

DIRECTIVE_RESPONSE = DirectiveResponse(
    **{"--": Stage(stage=0), "-": Stage(stage=1), "0": Stage(stage=2), "+": Stage(stage=3), "++": Stage(stage=4)}
)


class SmallBoiler:
    """A staged asset with fewer stages, as a plain stand-in: only its capability matters here."""

    name = "eboiler-small"

    def capability(self) -> StageCapability:
        return StageCapability(stages=[0, 1, 2])


def eboiler_group(min_hold: dt.timedelta | None, *assets) -> DispatchGroup:
    return DispatchGroup(
        name="eboilers",
        assets=list(assets or [TestEboiler("eboiler-1")]),
        strategy=DirectiveStrategy(
            signal="p50",
            boundaries=(-100.0, -50.0, 0.0, 50.0),
            reverse=False,
            response=DIRECTIVE_RESPONSE,
        ),
        min_hold=min_hold,
    )


def decision_of(assets, targets) -> Decision:
    return arbitrate(assets, WHEN, "group", targets)


def test_the_highest_layer_with_a_state_decides():
    decision = decision_of(
        [TestRelay("relay-1")],
        [
            Target("strategy", PowerLimit(percent=50), "the strategy"),
            Target("grid_operator", PowerLimit(percent=20), "the grid operator asked"),
            Target("default", PowerLimit(percent=100)),
        ],
    )

    assert decision.layer == "grid_operator"
    assert decision.state == PowerLimit(percent=20)
    assert decision.reason == "the grid operator asked"


def test_a_layer_with_no_state_gives_way_to_the_next():
    decision = decision_of(
        [TestRelay("relay-1")],
        [
            Target("safety", None, "no safety limit known"),
            Target("group_override", None, "none requested"),
            Target("strategy", PowerLimit(percent=50), "the strategy"),
            Target("default", PowerLimit(percent=100)),
        ],
    )

    assert decision.layer == "strategy"


def test_a_state_an_asset_cannot_take_leaves_its_layer_empty():
    """The one failure rule, for every layer alike: an impossible state is empty, the next layer decides."""
    decision = decision_of(
        [TestEboiler("eboiler-1")],
        [
            Target("emergency", Stage(stage=9), "release everything"),
            Target("strategy", Stage(stage=2), "the strategy"),
            Target("default", Stage(stage=0)),
        ],
    )

    assert decision.layer == "strategy"
    assert decision.state == Stage(stage=2)


def test_a_state_that_fits_one_asset_but_not_another_is_empty():
    """A group commands its assets together: the state must be one every one of them can take."""
    decision = decision_of(
        [TestEboiler("eboiler-1"), SmallBoiler()],
        [Target("strategy", Stage(stage=4), "the strategy"), Target("default", Stage(stage=0))],
    )

    assert decision.layer == "default"
    assert decision.state == Stage(stage=0)


def test_a_state_beyond_a_capability_falls_through_to_the_default():
    decision = decision_of(
        [TestRelay("relay-1")],
        [Target("strategy", PowerLimit(percent=150), "the strategy"), Target("default", PowerLimit(percent=100))],
    )

    assert decision.layer == "default"
    assert decision.state == PowerLimit(percent=100)


def test_no_layer_giving_a_takeable_state_decides_nothing():
    decision = decision_of([TestRelay("relay-1")], [Target("strategy", None)])

    assert decision.state is None
    assert decision.layer is None
    assert decision.reason == "no layer gave a state the group can take"


def test_an_unknown_layer_is_refused():
    with pytest.raises(ValueError, match="bogus"):
        decision_of([TestRelay("relay-1")], [Target("bogus", PowerLimit(percent=50))])  # ty: ignore[invalid-argument-type]


def test_a_missing_column_is_a_signal_error_never_a_zero():
    with pytest.raises(SignalError, match="no column 'p50'"):
        value_of({"p10": 1.0}, "p50")


def test_a_planner_holds_a_changed_state_for_the_minimum_hold():
    planner = Planner(eboiler_group(dt.timedelta(minutes=30)))

    first = planner.decide(WHEN, values={"p50": -75.0})  # step "-" -> stage 1
    held = planner.decide(WHEN + dt.timedelta(minutes=15), values={"p50": 25.0})  # step "+" -> stage 3
    after = planner.decide(WHEN + dt.timedelta(minutes=45), values={"p50": 25.0})

    assert first.state == Stage(stage=1)
    assert held.state == Stage(stage=1)  # held
    assert "held: changed 15 min ago" in held.reason
    assert after.state == Stage(stage=3)  # past the hold, the change goes through


def test_a_planner_keeps_the_hold_clock_at_the_moment_the_state_was_adopted():
    planner = Planner(eboiler_group(dt.timedelta(minutes=30)))

    planner.decide(WHEN, values={"p50": -75.0})  # stage 1, adopted at WHEN
    planner.decide(WHEN + dt.timedelta(minutes=10), values={"p50": -75.0})  # same state: no new clock
    released = planner.decide(WHEN + dt.timedelta(minutes=25), values={"p50": 25.0})  # 25 min since adoption: held
    allowed = planner.decide(WHEN + dt.timedelta(minutes=31), values={"p50": 25.0})  # 31 min: allowed

    assert released.state == Stage(stage=1)
    assert allowed.state == Stage(stage=3)


def test_a_planner_measures_the_hold_in_absolute_time_across_a_dst_change():
    """The October fold: 02:00-03:00 happens twice in Brussels; a hold set before it expires on elapsed time."""
    planner = Planner(eboiler_group(dt.timedelta(minutes=30)))

    before_fold = dt.datetime(2026, 10, 25, 2, 30, tzinfo=BRUSSELS, fold=0)  # CEST, 00:30 UTC
    again = dt.datetime(2026, 10, 25, 2, 45, tzinfo=BRUSSELS, fold=0)  # 15 absolute minutes later
    after_fold = dt.datetime(2026, 10, 25, 2, 30, tzinfo=BRUSSELS, fold=1)  # CET, an hour after the adoption

    adopted = planner.decide(before_fold, values={"p50": -75.0})  # stage 1
    held = planner.decide(again, values={"p50": 25.0})
    allowed = planner.decide(after_fold, values={"p50": 25.0})

    assert adopted.state == Stage(stage=1)
    assert held.state == Stage(stage=1)
    assert allowed.state == Stage(stage=3)


def test_a_planner_passes_no_signal_through_to_the_decision():
    planner = Planner(eboiler_group(None))

    stale = planner.decide(WHEN, values=None, no_signal="the forecast is stale")

    assert stale.layer == "default"
    assert stale.reason == "the forecast is stale"


def test_a_command_from_a_layer_above_the_strategy_is_never_held():
    """A safety or operator command must not wait out a hold - and the strategy's next change starts a fresh clock."""
    planner = Planner(eboiler_group(dt.timedelta(minutes=30)))
    planner.decide(WHEN, values={"p50": -75.0})  # stage 1, adopted now

    safety = planner._hold(
        Decision(
            when=WHEN + dt.timedelta(minutes=15),
            group="eboilers",
            state=Stage(stage=0),
            layer="grid_operator",
            reason="the grid operator asked",
        ),
        WHEN + dt.timedelta(minutes=15),
    )
    after = planner.decide(WHEN + dt.timedelta(minutes=16), values={"p50": 25.0})

    assert safety.state == Stage(stage=0)
    assert safety.layer == "grid_operator"
    assert after.state == Stage(stage=3)  # adopted immediately, not held by the pre-safety clock
    assert "held" not in after.reason


def test_a_group_without_a_strategy_answer_falls_back_to_its_default():
    battery_group = DispatchGroup(
        name="battery",
        assets=[TestBattery("battery-1")],
        strategy=TableStrategy(
            rows=[
                TableRow(
                    when=[Comparison(signal="p50", op="<", value=0)], then=BatterySetpoint(mode="charge", power_kw=100)
                )
            ],
            otherwise=BatterySetpoint(mode="idle", power_kw=0),
        ),
    )

    stale = battery_group.decide(WHEN, values=None)[0]

    assert stale.layer == "default"
    assert stale.state == BatterySetpoint(mode="idle", power_kw=0)
