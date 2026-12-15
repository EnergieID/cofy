"""The shadow report: COFY's logged decisions beside the POC's recorded signal, aligned on quarter-hours."""

import datetime as dt

import pytest
from cofy.store import Decision, SeriesRow

from cofy.dispatcher.shadow import shadow_report

START = dt.datetime(2026, 12, 10, 0, 0, tzinfo=dt.UTC)


class FakeSeries:
    def __init__(self, rows):
        self.rows = rows

    async def save(self, series_id, rows):
        raise NotImplementedError

    async def read(self, series_id, start, end, *, as_of=None):
        return [r for r in self.rows if start <= r.timestamp < end]

    async def latest_issue(self, series_id):
        return None

    async def latest(self, series_id, end):
        rows = [r for r in self.rows if r.timestamp < end]
        return max(rows, key=lambda r: r.timestamp, default=None)


class FakeDecisions:
    def __init__(self, decisions):
        self.decisions = decisions

    async def append(self, decision):
        self.decisions.append(decision)
        return decision

    async def list(self, *, since=None, group=None, limit=None):
        return [d for d in self.decisions if (since is None or d.at >= since) and (group is None or d.group == group)]


def decision(at, group="g", curtailed=True):
    target = {"kind": "power_limit", "percent": 0.0} if curtailed else {"kind": "power_limit", "percent": 100.0}
    return Decision(at=at, group=group, inputs={"p50": -60.0}, outputs={"pv-1": target}, version="dispatch-1")


def row(minute, value):
    return SeriesRow(
        timestamp=START + dt.timedelta(minutes=minute),
        issued_at=START + dt.timedelta(minutes=minute),
        columns={"value": value},
    )


@pytest.mark.asyncio
async def test_agreements_and_divergences():
    rows = [row(0, 1.0), row(15, 1.0), row(30, 0.0), row(45, 0.0)]
    decisions = [
        decision(START + dt.timedelta(minutes=0), curtailed=True),  # poc 1: agree
        decision(START + dt.timedelta(minutes=15), curtailed=True),  # poc 1: agree
        decision(START + dt.timedelta(minutes=30), curtailed=True),  # poc 0: DIVERGE (threshold tuning)
        decision(START + dt.timedelta(minutes=45), curtailed=False),  # poc 0: agree
    ]
    report = await shadow_report(
        FakeSeries(rows),
        FakeDecisions(decisions),
        signal_series="legacy/signal/sig-1.PUB.CH1",
        start=START,
        end=START + dt.timedelta(hours=1),
    )
    assert report.compared == 4
    assert report.agreements == 3
    assert report.agreement_rate == 0.75
    assert len(report.divergences) == 1
    divergence = report.divergences[0]
    assert divergence.at == START + dt.timedelta(minutes=30)
    assert divergence.cofy_curtailed and not divergence.poc_curtailed


@pytest.mark.asyncio
async def test_missing_signal_is_skipped_not_counted_as_agreement():
    # the signal is a retained level: a decision before the first recorded value has nothing to
    # compare against - missing is never read as zero
    rows = [row(15, 1.0)]
    decisions = [decision(START, curtailed=True), decision(START + dt.timedelta(minutes=15), curtailed=True)]
    report = await shadow_report(
        FakeSeries(rows), FakeDecisions(decisions), signal_series="s", start=START, end=START + dt.timedelta(hours=1)
    )
    assert report.compared == 1  # only the minute-15 decision had a signal at or before it
    assert report.skipped_no_signal == 1
    assert report.divergences == []  # and where compared, cofy curtailed vs poc 1: agree


@pytest.mark.asyncio
async def test_group_filter_and_window():
    rows = [row(0, 1.0), row(15, 0.0)]
    decisions = [
        decision(START, group="a", curtailed=True),
        decision(START + dt.timedelta(minutes=15), group="b", curtailed=True),
        decision(START + dt.timedelta(hours=2), group="a", curtailed=True),  # outside the window
    ]
    report = await shadow_report(
        FakeSeries(rows),
        FakeDecisions(decisions),
        signal_series="s",
        start=START,
        end=START + dt.timedelta(hours=1),
        group="a",
    )
    assert report.compared == 1
    assert report.divergences == []  # group a at minute 0: cofy curtailed, poc signal 1: agree
