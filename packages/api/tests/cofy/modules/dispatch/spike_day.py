"""The spike's day: a generated but realistic imbalance-price forecast, and Ecopower-like rules over it.

Ported from the rules spike (~/Documents/tmp/cofy-dispatch-spikes) so the golden tests pin the same decisions the
spike's 17 tests covered - now under the settled boundary semantics: a value on a boundary is in the step above.
"""

import datetime as dt
import math
import random
from collections.abc import Iterator
from zoneinfo import ZoneInfo

BRUSSELS = ZoneInfo("Europe/Brussels")
DAY = dt.date(2026, 5, 10)


def generate_day(day: dt.date = DAY, seed: int = 7) -> Iterator[tuple[dt.datetime, dict[str, float]]]:
    """A sunny, windy spring Sunday in Belgium: negative prices around noon, an evening peak, a noisy morning.

    The shape follows what Elia's imbalance prices do on such days: a deep negative trough while solar peaks,
    shoulders that hover around the curtailment thresholds (so rules flap without hysteresis), wide quantiles,
    and an evening ramp where the p10 clears 150 EUR/MWh. Deterministic: random.Random(seed).
    """
    rng = random.Random(seed)
    midnight = dt.datetime.combine(day, dt.time(), tzinfo=BRUSSELS)
    noise = 0.0
    for quarter in range(96):
        hour = quarter / 4
        base = 85 + 45 * math.exp(-(((hour - 8) / 1.2) ** 2)) + 190 * math.exp(-(((hour - 20) / 1.6) ** 2))
        solar = -320 * math.exp(-(((hour - 13.5) / 2.4) ** 2))
        noise = 0.65 * noise + rng.gauss(0, 18)
        shoulder = 10.75 <= hour < 12.25 or 15 <= hour < 16.25
        wobble = 38 * math.sin(quarter * 2.3) if shoulder else 0  # flaps around the thresholds on both shoulders
        p50 = base + solar + noise + wobble
        spread = 30 + 0.22 * abs(p50) + rng.uniform(0, 12)
        p10 = p50 - spread * rng.uniform(0.9, 1.3)
        p90 = p50 + spread * rng.uniform(0.7, 1.1)
        start = (midnight.astimezone(dt.UTC) + dt.timedelta(minutes=15 * quarter)).astimezone(BRUSSELS)
        yield start, {"p10": round(p10, 2), "p50": round(p50, 2), "p90": round(p90, 2)}


def ecopower_config() -> dict:
    """The spike's Ecopower-like setup, as a COFY configuration: six groups over five assets, one strategy each.

    An asset is commanded by one group only, so the hysteresis A/B (`pv_a` vs `pv_b`, the same rule with and
    without a band) runs on two identical relays reading the same signal.
    """
    return {
        "type": "cofy_api",
        "integrations": [{"type": "test_device", "name": "broker"}],
        "assets": [
            {"type": "test_power_relay", "name": "pv", "integration": {"name": "broker"}},
            {"type": "test_power_relay", "name": "pv-b", "integration": {"name": "broker"}},
            {"type": "test_power_relay", "name": "wind", "integration": {"name": "broker"}},
            {"type": "test_eboiler", "name": "eboiler-north", "integration": {"name": "broker"}},
            {"type": "test_eboiler", "name": "eboiler-south", "integration": {"name": "broker"}},
            {"type": "test_battery", "name": "battery", "integration": {"name": "broker"}},
        ],
        "modules": [
            {
                "type": "dispatch",
                "name": "default",
                "groups": [
                    {
                        "type": "dispatch_group",
                        "name": "pv_a",
                        "assets": [{"type": "asset", "name": "pv"}],
                        "strategy": {
                            "type": "threshold",
                            "signal": "p50",
                            "below": -50,
                            "release_above": -30,
                            "confirm": [{"signal": "p90", "op": "<", "value": 0}],
                            "active": {"kind": "power_limit", "percent": 0},
                            "inactive": {"kind": "power_limit", "percent": 100},
                        },
                        "min_hold": "PT30M",
                    },
                    {
                        "type": "dispatch_group",
                        "name": "pv_b",
                        "assets": [{"type": "asset", "name": "pv-b"}],
                        "strategy": {
                            "type": "threshold",
                            "signal": "p50",
                            "below": -50,
                            "confirm": [{"signal": "p90", "op": "<", "value": 0}],
                            "active": {"kind": "power_limit", "percent": 0},
                            "inactive": {"kind": "power_limit", "percent": 100},
                        },
                    },
                    {
                        "type": "dispatch_group",
                        "name": "wind_1",
                        "assets": [{"type": "asset", "name": "wind"}],
                        "strategy": {
                            "type": "threshold",
                            "signal": "p50",
                            "below": -150,
                            "release_above": -130,
                            "active": {"kind": "power_limit", "percent": 0},
                            "inactive": {"kind": "power_limit", "percent": 100},
                        },
                        "min_hold": "PT30M",
                    },
                    {
                        "type": "dispatch_group",
                        "name": "eboilers_north",
                        "assets": [{"type": "asset", "name": "eboiler-north"}],
                        "strategy": {
                            "type": "directive",
                            "signal": "p50",
                            "boundaries": [-150, -100, -50, 0],
                            "reverse": True,
                            "response": {
                                "--": {"kind": "stage", "stage": 0},
                                "-": {"kind": "stage", "stage": 1},
                                "0": {"kind": "stage", "stage": 2},
                                "+": {"kind": "stage", "stage": 3},
                                "++": {"kind": "stage", "stage": 4},
                            },
                        },
                        "min_hold": "PT30M",
                    },
                    {
                        "type": "dispatch_group",
                        "name": "eboilers_south",
                        "assets": [{"type": "asset", "name": "eboiler-south"}],
                        "strategy": {
                            "type": "directive",
                            "signal": "p50",
                            "boundaries": [-150, -100, -50, 0],
                            "reverse": True,
                            "response": {
                                "--": {"kind": "stage", "stage": 0},
                                "-": {"kind": "stage", "stage": 1},
                                "0": {"kind": "stage", "stage": 2},
                                "+": {"kind": "stage", "stage": 3},
                                "++": {"kind": "stage", "stage": 3},
                            },
                        },
                        "min_hold": "PT30M",
                    },
                    {
                        "type": "dispatch_group",
                        "name": "battery_b",
                        "assets": [{"type": "asset", "name": "battery"}],
                        "strategy": {
                            "type": "table",
                            "rows": [
                                {
                                    "when": [{"signal": "p50", "op": "<", "value": 0}],
                                    "then": {"kind": "battery", "mode": "charge", "power_kw": 250},
                                    "note": "negative, charge",
                                },
                                {
                                    "when": [{"signal": "p10", "op": ">", "value": 150}],
                                    "then": {"kind": "battery", "mode": "discharge", "power_kw": 250},
                                    "note": "surely expensive, discharge",
                                },
                            ],
                            "otherwise": {"kind": "battery", "mode": "idle", "power_kw": 0},
                        },
                    },
                ],
            }
        ],
    }


def label(state) -> str:
    """One decision's state, compact, for the golden grid."""
    if state is None:
        return "-"
    match state.kind:
        case "power_limit":
            return f"{state.percent:g}%"
        case "stage":
            return f"stage {state.stage}"
        case "battery":
            if state.mode == "idle":
                return "idle"
            return f"{state.mode} {state.power_kw:g} kW"
    return "?"
