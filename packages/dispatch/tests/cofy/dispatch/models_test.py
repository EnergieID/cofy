"""verdict_of: the five verdicts, worst first, from stored facts only."""

import datetime as dt

from cofy.store import Twin

from cofy.dispatch import VERDICT_WORST_FIRST, verdict_of

NOW = dt.datetime(2026, 12, 14, 12, 0, tzinfo=dt.UTC)
DESIRED = {"kind": "power_limit", "percent": 0.0}
WINDOW = dt.timedelta(seconds=55)


def twin(**kwargs) -> Twin:
    return Twin(asset_id="pv", **kwargs)


def test_verdicts_worst_first():
    assert VERDICT_WORST_FIRST == (
        "reports_something_else",
        "no_feedback",
        "offline",
        "awaiting_confirmation",
        "conforming",
    )


def test_offline_when_not_online():
    assert verdict_of(twin(online=False, desired=DESIRED), DESIRED, NOW, WINDOW) == "offline"


def test_reports_something_else():
    t = twin(
        online=True,
        desired=DESIRED,
        desired_at=NOW,
        reported={"kind": "power_limit", "percent": 100.0},
        reported_at=NOW,
    )
    assert verdict_of(t, DESIRED, NOW, WINDOW) == "reports_something_else"


def test_awaiting_confirmation_within_the_window():
    t = twin(online=True, desired=DESIRED, desired_at=NOW)
    assert verdict_of(t, DESIRED, NOW, WINDOW) == "awaiting_confirmation"
    assert verdict_of(t, DESIRED, NOW + WINDOW, WINDOW) == "awaiting_confirmation"


def test_no_feedback_past_the_window():
    t = twin(online=True, desired=DESIRED, desired_at=NOW - WINDOW - dt.timedelta(seconds=1))
    assert verdict_of(t, DESIRED, NOW, WINDOW) == "no_feedback"


def test_conforming_when_reported_matches():
    t = twin(online=True, desired=DESIRED, desired_at=NOW, reported=DESIRED, reported_at=NOW)
    assert verdict_of(t, DESIRED, NOW, WINDOW) == "conforming"


def test_conforming_when_nothing_is_asked():
    assert verdict_of(twin(online=True), None, NOW, WINDOW) == "conforming"
