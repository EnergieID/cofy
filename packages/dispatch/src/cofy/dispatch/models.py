"""The dispatch loop's models: verdicts and the typed views over the store's JSON."""

import datetime as dt
from typing import Literal

from cofy.store import Twin

Verdict = Literal["conforming", "awaiting_confirmation", "no_feedback", "offline", "reports_something_else"]
"""What a twin's live state says, best to worst."""

VERDICT_WORST_FIRST: tuple[Verdict, ...] = (
    "reports_something_else",
    "no_feedback",
    "offline",
    "awaiting_confirmation",
    "conforming",
)


def verdict_of(twin: Twin, desired: dict | None, now: dt.datetime, confirm_window: dt.timedelta) -> Verdict:
    """The verdict for a twin at *now*, from stored facts only.

    Worst first: the site is gone (offline); it reports something other than what is asked
    (reports_something_else); a desired state is set and nothing has been reported since - awaiting
    confirmation within the renewal window, no feedback beyond it; otherwise conforming.
    """
    if not twin.online:
        return "offline"
    if twin.desired is not None and twin.reported is not None and twin.reported != desired:
        return "reports_something_else"
    if twin.desired is not None and (
        twin.reported_at is None or twin.desired_at is None or twin.reported_at < twin.desired_at
    ):
        if twin.desired_at is not None and now - twin.desired_at > confirm_window:
            return "no_feedback"
        return "awaiting_confirmation"
    return "conforming"
