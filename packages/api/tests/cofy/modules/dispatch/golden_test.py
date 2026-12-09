"""The golden day: the spike's 96 quarter-hours through all six groups, pinned decision for decision.

The spike's 17 tests ported as one grid: run-length-encoded, each run a stretch of one state across consecutive
quarter-hours. A change to a boundary, a hold or the arbitration moves named runs - the review is the diff.
"""

import datetime as dt

import tests.cofy.modules.dispatch.stubs as _stubs  # noqa: F401  (registers the dispatch stubs)
from cofy.api import CofyAPI
from cofy.modules.dispatch import Planner
from tests.cofy.api.asset_test import StubDeviceSettings  # noqa: F401  (registers the test device)
from tests.cofy.modules.dispatch.spike_day import ecopower_config, generate_day, label

# The day, group by group: (label, quarter-hours in a row). 96 quarter-hours in all.
GOLDEN: dict[str, list[tuple[str, int]]] = {
    "pv_a": [("100%", 46), ("0%", 17), ("100%", 33)],
    "pv_b": [("100%", 46), ("0%", 1), ("100%", 1), ("0%", 15), ("100%", 33)],
    "wind_1": [("100%", 51), ("0%", 10), ("100%", 35)],
    "eboilers_north": [
        ("stage 0", 43),
        ("stage 1", 3),
        ("stage 2", 2),
        ("stage 3", 3),
        ("stage 4", 9),
        ("stage 3", 3),
        ("stage 1", 2),
        ("stage 0", 31),
    ],
    "eboilers_south": [
        ("stage 0", 43),
        ("stage 1", 3),
        ("stage 2", 2),
        ("stage 3", 13),
        ("stage 2", 2),
        ("stage 1", 2),
        ("stage 0", 31),
    ],
    "battery_b": [
        ("idle", 43),
        ("charge 250 kW", 1),
        ("idle", 1),
        ("charge 250 kW", 19),
        ("idle", 14),
        ("discharge 250 kW", 5),
        ("idle", 13),
    ],
}


def run_day() -> dict[str, list[tuple[str, int]]]:
    """Every group's decisions over the day, as (label, count) runs."""
    cofy = CofyAPI.create(ecopower_config())
    planners = {group.name: Planner(group) for module in cofy.modules for group in module.groups}
    runs: dict[str, list[tuple[str, int]]] = {name: [] for name in planners}
    for when, values in generate_day():
        for name, planner in planners.items():
            text = label(planner.decide(when, values=values).state)
            if runs[name] and runs[name][-1][0] == text:
                runs[name][-1] = (text, runs[name][-1][1] + 1)
            else:
                runs[name].append((text, 1))
    return runs


def test_the_day_matches_the_pinned_grid():
    assert run_day() == GOLDEN


def test_the_day_covers_96_quarter_hours():
    for name, runs in GOLDEN.items():
        assert sum(count for _, count in runs) == 96, name


def test_hysteresis_cuts_the_switching():
    """pv_a holds its hysteresis band and a 30-minute minimum hold; pv_b is the same rule without either."""
    switches = {name: len(runs) - 1 for name, runs in run_day().items()}

    assert switches["pv_a"] < switches["pv_b"]


def test_a_stale_signal_sends_the_group_to_its_default():
    """The stale rule: no trustworthy signal, no strategy answer - the default layer decides, never a stale value."""
    cofy = CofyAPI.create(ecopower_config())
    battery = next(module for module in cofy.modules if module.type == "dispatch").groups[-1]
    planner = Planner(battery)
    moments = list(generate_day())

    for when, values in moments[:44]:  # into the midday trough: charging
        planner.decide(when, values=values)
    stale = planner.decide(moments[44][0] + dt.timedelta(minutes=15), values=None)

    assert stale.layer == "default"
    assert stale.state is not None
    assert stale.state.kind == "battery"
    assert stale.state.mode == "idle"
    assert stale.reason == "the signal brought no values for this moment"
