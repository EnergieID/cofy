"""The strategies: threshold, directive and table, and the boundary rule they share."""

from typing import Any

import pytest
from pydantic import ValidationError

from cofy.api.families import BatterySetpoint, PowerLimit, Stage
from cofy.modules.dispatch import (
    Comparison,
    DirectiveResponse,
    DirectiveStrategy,
    DirectiveStrategySettings,
    SignalError,
    TableRow,
    TableStrategy,
    ThresholdStrategy,
    ThresholdStrategySettings,
)

RESPONSE = DirectiveResponse(
    **{"--": Stage(stage=0), "-": Stage(stage=1), "0": Stage(stage=2), "+": Stage(stage=3), "++": Stage(stage=4)}
)


def threshold_strategy(**overrides) -> ThresholdStrategy:
    fields: dict[str, Any] = {
        "signal": "p50",
        "below": -50.0,
        "confirm": [],
        "active": PowerLimit(percent=0),
        "inactive": PowerLimit(percent=100),
        **overrides,
    }
    return ThresholdStrategy(**fields)


def values(**columns: float) -> dict[str, float]:
    return columns


def test_a_threshold_becomes_active_below_and_not_on_the_boundary():
    """[lower, upper): exactly on the threshold is not below it, so it stays inactive."""
    strategy = threshold_strategy()

    entering = strategy.evaluate(values(p50=-50.01))
    on = strategy.evaluate(values(p50=-50.0))
    above = strategy.evaluate(values(p50=-49.99))

    assert entering.state == PowerLimit(percent=0) and entering.active
    assert on.state == PowerLimit(percent=100) and not on.active
    assert above.state == PowerLimit(percent=100) and not above.active
    assert "p50 -50 not < -50" in on.reason


def test_a_threshold_releases_only_at_the_release_level():
    """Hysteresis: active until the signal reaches release_above; exactly on it, the region above, it releases."""
    strategy = threshold_strategy(release_above=-30.0)

    was_active = strategy.evaluate(values(p50=-60.0)).active
    holding = strategy.evaluate(values(p50=-30.01), was_active=was_active)
    released = strategy.evaluate(values(p50=-30.0), was_active=was_active)

    assert holding.state == PowerLimit(percent=0) and holding.active
    assert "has not reached -30 (hysteresis)" in holding.reason
    assert released.state == PowerLimit(percent=100) and not released.active
    # The same moment without hysteresis configured: was_active alone keeps nothing.
    without_hysteresis = threshold_strategy().evaluate(values(p50=-30.01), was_active=was_active)
    assert without_hysteresis.state == PowerLimit(percent=100)


def test_a_threshold_needs_every_confirmation_to_become_active():
    strategy = threshold_strategy(confirm=[Comparison(signal="p90", op="<", value=0)])

    unsure = strategy.evaluate(values(p50=-80.0, p90=5.0))
    sure = strategy.evaluate(values(p50=-80.0, p90=-0.01))

    assert unsure.state == PowerLimit(percent=100)
    assert "p90 5 not < 0" in unsure.reason
    assert sure.state == PowerLimit(percent=0)


def test_a_threshold_refuses_a_release_level_below_its_threshold():
    with pytest.raises(ValidationError, match="would flap"):
        ThresholdStrategySettings(
            signal="p50",
            below=-50.0,
            release_above=-60.0,
            active=PowerLimit(percent=0),
            inactive=PowerLimit(percent=100),
        )


def test_a_threshold_names_the_column_it_is_missing():
    strategy = threshold_strategy()

    with pytest.raises(SignalError, match="no column 'p50'"):
        strategy.evaluate(values(p90=0.0))


def test_a_directive_puts_a_value_on_a_boundary_in_the_region_above():
    """The one boundary rule, settled for chunk 6: every range is [lower, upper), also here."""
    strategy = DirectiveStrategy(signal="p50", boundaries=(-150.0, -100.0, -50.0, 0.0), reverse=True, response=RESPONSE)

    assert strategy.step(-150.0) == "+"  # on the boundary: the region above the lowest one
    assert strategy.step(-150.01) == "++"
    assert strategy.step(0.0) == "--"  # on the last boundary, reversed: the lowest step
    assert strategy.step(-100.0) == "0"

    outcome = strategy.evaluate(values(p50=-150.0))
    assert outcome.state == Stage(stage=3)
    assert "reversed is step +" in outcome.reason


def test_a_directive_without_reverse_climbs_with_the_value():
    strategy = DirectiveStrategy(signal="p50", boundaries=(0.0, 10.0, 20.0, 30.0), reverse=False, response=RESPONSE)

    assert [strategy.step(value) for value in (0.0, 10.0, 20.0, 30.0, 40.0)] == ["-", "0", "+", "++", "++"]


def test_a_directive_refuses_boundaries_out_of_order():
    with pytest.raises(ValidationError, match="ascending"):
        DirectiveStrategySettings(signal="p50", boundaries=(-50.0, -100.0, 0.0, 50.0), reverse=True, response=RESPONSE)


def test_a_directive_refuses_equal_boundaries():
    """Two equal boundaries would skip a step: a value on it jumps straight over the step between them."""
    with pytest.raises(ValidationError, match="strictly ascending"):
        DirectiveStrategySettings(signal="p50", boundaries=(-50.0, -50.0, 0.0, 50.0), reverse=True, response=RESPONSE)


def test_a_directive_states_its_response_for_every_step():
    strategy = DirectiveStrategy(signal="p50", boundaries=(-150.0, -100.0, -50.0, 0.0), reverse=True, response=RESPONSE)

    assert dict(strategy.states()) == {
        "response[--]": Stage(stage=0),
        "response[-]": Stage(stage=1),
        "response[0]": Stage(stage=2),
        "response[+]": Stage(stage=3),
        "response[++]": Stage(stage=4),
    }


def test_a_table_decides_by_its_first_matching_row_and_otherwise():
    strategy = TableStrategy(
        rows=[
            TableRow(
                when=[Comparison(signal="p50", op="<", value=0)],
                then=BatterySetpoint(mode="charge", power_kw=250),
                note="cheap",
            ),
            TableRow(
                when=[Comparison(signal="p10", op=">", value=150)], then=BatterySetpoint(mode="discharge", power_kw=250)
            ),
        ],
        otherwise=BatterySetpoint(mode="idle", power_kw=0),
    )

    cheap = strategy.evaluate(values(p50=-5.0, p10=-100.0))
    expensive = strategy.evaluate(values(p50=200.0, p10=151.0))
    middle = strategy.evaluate(values(p50=100.0, p10=100.0))

    assert cheap.state == BatterySetpoint(mode="charge", power_kw=250)
    assert "row 1 (cheap)" in cheap.reason
    assert expensive.state == BatterySetpoint(mode="discharge", power_kw=250)
    assert "row 2" in expensive.reason
    assert middle.state == BatterySetpoint(mode="idle", power_kw=0)
    assert middle.reason == "no row matched, otherwise"


def test_a_table_row_needs_a_condition():
    with pytest.raises(ValidationError):
        TableStrategy(
            rows=[TableRow(when=[], then=BatterySetpoint(mode="idle", power_kw=0))],
            otherwise=BatterySetpoint(mode="idle", power_kw=0),
        )
