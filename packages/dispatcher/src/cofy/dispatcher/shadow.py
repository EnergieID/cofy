"""The shadow report: COFY's decisions beside what the legacy PowerMine POC did, over the same window.

While the fleet is still the POC's, the dispatcher runs in shadow: its threshold strategy reads
Ecopower's forecast (pushed through `forecast_push`) and its decisions are logged in the store,
while the `powermine` integration records the POC's own 0/1 signals as a series. This module aligns
the two on quarter-hours and reports where they diverge - the evidence for the cutover decision.

A COFY decision counts as curtailed when its strategy target is a power limit of 0 percent; the POC's
signal counts as curtailment when its value is 1. Missing signal at a decision's moment (the series
ends where the shortest input ends - missing is never zero) counts as no comparison, not agreement.
"""

import datetime as dt
from bisect import bisect_right
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from cofy.store import Decision, SeriesRepository, SeriesRow

if TYPE_CHECKING:
    from cofy.store import DecisionRepository

QUARTER = dt.timedelta(minutes=15)


@dataclass(frozen=True)
class Divergence:
    """One moment where COFY's decision and the POC's signal disagree."""

    at: dt.datetime
    group: str
    cofy_curtailed: bool
    poc_curtailed: bool


@dataclass
class ShadowReport:
    """The comparison over a window: how many decisions agreed, and where they did not."""

    start: dt.datetime
    end: dt.datetime
    signal_series: str
    compared: int = 0
    skipped_no_signal: int = 0
    divergences: list[Divergence] = field(default_factory=list)

    @property
    def agreements(self) -> int:
        return self.compared - len(self.divergences)

    @property
    def agreement_rate(self) -> float | None:
        return (self.agreements / self.compared) if self.compared else None


def _curtailed(decision: Decision) -> bool:
    """Whether a decision curtailed its group: any asset target at 0 percent power."""
    return any(
        isinstance(target, dict) and target.get("kind") == "power_limit" and target.get("percent") == 0
        for target in decision.outputs.values()
        if target is not None
    )


def _signal_at(rows: list[SeriesRow], timestamps: list[dt.datetime], at: dt.datetime) -> float | None:
    """The newest signal value issued at or before *at* - what the POC was doing at that moment."""
    index = bisect_right(timestamps, at)
    for row in reversed(rows[:index]):
        value = row.columns.get("value")
        if isinstance(value, int | float) and not isinstance(value, bool):
            return float(value)
    return None


async def shadow_report(
    series: SeriesRepository,
    decisions_repo: "DecisionRepository",
    *,
    signal_series: str,
    start: dt.datetime,
    end: dt.datetime,
    group: str | None = None,
) -> ShadowReport:
    """Compare the logged decisions with the POC's signal series over [start, end)."""
    rows = await series.read(signal_series, start, end)
    timestamps = [row.timestamp for row in rows]
    decisions = await decisions_repo.list(since=start, group=group)
    report = ShadowReport(start=start, end=end, signal_series=signal_series)
    for decision in decisions:
        if not (start <= decision.at < end):
            continue
        signal = _signal_at(rows, timestamps, decision.at)
        if signal is None:
            report.skipped_no_signal += 1
            continue
        report.compared += 1
        cofy = _curtailed(decision)
        poc = signal != 0
        if cofy != poc:
            report.divergences.append(
                Divergence(
                    at=decision.at.replace(minute=decision.at.minute // 15 * 15, second=0, microsecond=0),
                    group=decision.group,
                    cofy_curtailed=cofy,
                    poc_curtailed=poc,
                )
            )
    return report
