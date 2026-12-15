"""The dispatch module's routes: twins, overrides and decisions over the store, and the override role gate."""

import datetime as dt
import json
from dataclasses import replace

from cofy.store import (
    Decision,
    DecisionRepository,
    Lease,
    LeaseRepository,
    Override,
    OverrideRepository,
    OverrideState,
    Twin,
    TwinRepository,
)
from fastapi import FastAPI
from fastapi.testclient import TestClient

from cofy.api.errors import EXCEPTION_HANDLERS
from cofy.api.families import PowerLimit
from cofy.modules.dispatch import DispatchGroup, DispatchModule, ThresholdStrategy
from tests.cofy.api.asset_test import StubDeviceSettings  # noqa: F401  (registers the test device)
from tests.cofy.modules.dispatch.stubs import TestRelay  # noqa: F401  (registers the relay asset)

NOW = dt.datetime(2026, 12, 14, 12, 0, tzinfo=dt.UTC)


def _utc(value: dt.datetime) -> dt.datetime:
    return value.replace(tzinfo=dt.UTC) if value.tzinfo is None else value.astimezone(dt.UTC)


class MemoryTwins(TwinRepository):
    def __init__(self):
        self.rows: dict[str, Twin] = {}

    async def upsert(self, twin: Twin) -> None:
        self.rows[twin.asset_id] = twin

    async def get(self, asset_id: str) -> Twin | None:
        return self.rows.get(asset_id)

    async def list(self) -> list[Twin]:
        return sorted(self.rows.values(), key=lambda twin: twin.asset_id)

    async def set_reported(self, asset_id: str, reported: dict, at: dt.datetime, online: bool) -> None:
        twin = self.rows.get(asset_id) or Twin(asset_id=asset_id)
        self.rows[asset_id] = replace(twin, reported=reported, reported_at=_utc(at), online=online)


class MemoryLeases(LeaseRepository):
    async def issue(self, asset_id: str, target: dict, until: dt.datetime, reason: str) -> Lease:
        raise NotImplementedError  # the API never issues leases; the dispatcher does

    async def latest(self, asset_id: str) -> Lease | None:
        return None


class MemoryOverrides(OverrideRepository):
    def __init__(self):
        self.rows: dict[str, Override] = {}

    async def request(self, *, id, scope, layer, target, reason, requested_by, end_at, now) -> Override:
        override = Override(
            id=id,
            scope=scope,
            layer=layer,
            target=target,
            reason=reason,
            state="requested",
            requested_by=requested_by,
            requested_at=_utc(now),
            end_at=_utc(end_at),
        )
        self.rows[id] = override
        return override

    async def list(self, *, states: tuple[OverrideState, ...] | None = None) -> list[Override]:
        rows = sorted(self.rows.values(), key=lambda o: o.requested_at)
        return [o for o in rows if states is None or o.state in states]

    async def decide(self, id: str, state, reason: str, now: dt.datetime) -> None:
        current = self.rows[id]
        self.rows[id] = replace(current, state=state, decided_at=_utc(now), decided_reason=reason)

    async def cancel(self, id: str, now: dt.datetime) -> Override | None:
        current = self.rows.get(id)
        if current is None or current.state not in ("requested", "active"):
            return None
        cancelled = replace(current, state="cancelled", decided_at=_utc(now), decided_reason="cancelled")
        self.rows[id] = cancelled
        return cancelled


class MemoryDecisions(DecisionRepository):
    def __init__(self):
        self.rows: list[Decision] = []

    async def append(self, decision: Decision) -> Decision:
        stored = replace(decision, id=len(self.rows) + 1)
        self.rows.append(stored)
        return stored

    async def list(
        self, *, since: dt.datetime | None = None, group: str | None = None, limit: int | None = None
    ) -> list[Decision]:
        rows = [d for d in self.rows if (since is None or d.at >= _utc(since)) and (group is None or d.group == group)]
        return rows[-limit:] if limit is not None else rows


class MemoryState:
    """The four repositories in memory, as one bundle the way `dispatch_state()` gives them."""

    def __init__(self):
        self.twins = MemoryTwins()
        self.leases = MemoryLeases()
        self.overrides = MemoryOverrides()
        self.decisions = MemoryDecisions()


def module(state: MemoryState) -> DispatchModule:
    group = DispatchGroup(
        name="pv",
        assets=[TestRelay("pv-1")],
        strategy=ThresholdStrategy(
            signal="p50", below=-50.0, confirm=[], active=PowerLimit(percent=0.0), inactive=PowerLimit(percent=100.0)
        ),
    )
    return DispatchModule(groups=[group], state=state)


def client(
    state: MemoryState, role: str | None = "operator", scheme: str = "community-token", authenticated: bool = True
) -> TestClient:
    app = FastAPI(exception_handlers=EXCEPTION_HANDLERS)
    if authenticated:

        @app.middleware("http")
        async def set_auth(request, call_next):
            info = {"scheme": scheme, "subject": "user@example.com"}
            if role is not None:
                info["role"] = role
            request.state.auth_info = info
            return await call_next(request)

    app.include_router(module(state))
    return TestClient(app)


def test_twins_listed_and_read_one():
    state = MemoryState()
    state.twins.rows["pv-1"] = Twin(
        asset_id="pv-1",
        desired={"kind": "power_limit", "percent": 0.0},
        desired_layer="strategy",
        verdict="conforming",
        online=True,
    )
    c = client(state)
    response = c.get("/dispatch/default/v1/twins")
    assert response.status_code == 200
    assert [t["asset_id"] for t in response.json()] == ["pv-1"]
    assert response.json()[0]["verdict"] == "conforming"

    one = c.get("/dispatch/default/v1/twins/pv-1")
    assert one.status_code == 200
    assert one.json()["desired"] == {"kind": "power_limit", "percent": 0.0}

    missing = c.get("/dispatch/default/v1/twins/nope")
    assert missing.status_code == 404


def test_override_requested_listed_and_cancelled():
    state = MemoryState()
    c = client(state, role="operator")
    end = (dt.datetime.now(dt.UTC) + dt.timedelta(hours=1)).isoformat()
    response = c.post(
        "/dispatch/default/v1/overrides",
        json={
            "scope": {"kind": "asset", "name": "pv-1"},
            "target": {"kind": "power_limit", "percent": 0.0},
            "reason": "negative prices expected",
            "end_at": end,
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert body["state"] == "requested"
    assert body["layer"] == "asset_override"  # the scope's layer, as no layer was given
    assert body["requested_by"] == "user@example.com"

    listed = c.get("/dispatch/default/v1/overrides", params={"state": "requested"})
    assert [o["id"] for o in listed.json()] == [body["id"]]
    assert c.get("/dispatch/default/v1/overrides", params={"state": "active"}).json() == []

    cancelled = c.delete(f"/dispatch/default/v1/overrides/{body['id']}")
    assert cancelled.status_code == 204
    assert c.get("/dispatch/default/v1/overrides", params={"state": "cancelled"}).json()[0]["id"] == body["id"]
    assert c.delete(f"/dispatch/default/v1/overrides/{body['id']}").status_code == 404


def test_override_write_roles():
    state = MemoryState()
    end = (dt.datetime.now(dt.UTC) + dt.timedelta(hours=1)).isoformat()
    payload = {"scope": {"kind": "community", "name": "demo"}, "reason": "grid emergency", "end_at": end}

    installer = client(state, role="installer")
    assert installer.post("/dispatch/default/v1/overrides", json=payload).status_code == 403

    api_key = client(state, role=None, scheme="header")  # an API key holds full power
    assert api_key.post("/dispatch/default/v1/overrides", json=payload).status_code == 201

    anonymous = client(state, authenticated=False)  # no auth info at all: fail closed
    assert anonymous.post("/dispatch/default/v1/overrides", json=payload).status_code == 401
    assert anonymous.delete("/dispatch/default/v1/overrides/x").status_code == 401


def test_override_end_at_is_bounded():
    state = MemoryState()
    c = client(state)
    base = {"scope": {"kind": "community", "name": "demo"}, "reason": "test"}
    now = dt.datetime.now(dt.UTC)
    assert (
        c.post(
            "/dispatch/default/v1/overrides", json={**base, "end_at": (now - dt.timedelta(hours=1)).isoformat()}
        ).status_code
        == 422
    )
    assert (
        c.post(
            "/dispatch/default/v1/overrides", json={**base, "end_at": (now + dt.timedelta(days=8)).isoformat()}
        ).status_code
        == 422
    )
    assert (
        c.post("/dispatch/default/v1/overrides", json={**base, "end_at": "2027-01-01T00:00:00"}).status_code == 422
    )  # no timezone
    assert (
        c.post(
            "/dispatch/default/v1/overrides", json={**base, "end_at": (now + dt.timedelta(days=7)).isoformat()}
        ).status_code
        == 201
    )


def test_decisions_filtered_by_group_and_since():
    state = MemoryState()
    state.decisions.rows.append(
        Decision(
            at=NOW - dt.timedelta(minutes=15),
            group="pv",
            inputs={"p50": -10.0},
            outputs={"pv-1": {"kind": "power_limit", "percent": 100.0}},
            version="dispatch-1",
            id=1,
        )
    )
    state.decisions.rows.append(
        Decision(
            at=NOW,
            group="pv",
            inputs={"p50": -80.0},
            outputs={"pv-1": {"kind": "power_limit", "percent": 0.0}},
            version="dispatch-1",
            id=2,
        )
    )
    c = client(state)
    all_decisions = c.get("/dispatch/default/v1/decisions").json()
    assert [d["id"] for d in all_decisions] == [1, 2]
    since = c.get("/dispatch/default/v1/decisions", params={"since": NOW.isoformat()}).json()
    assert [d["id"] for d in since] == [2]
    assert c.get("/dispatch/default/v1/decisions", params={"group": "other"}).json() == []


def test_live_streams_snapshot_on_connect_and_on_change(monkeypatch):
    monkeypatch.setattr(DispatchModule, "live_poll_interval", 0.02, raising=False)
    state = MemoryState()
    state.twins.rows["pv-1"] = Twin(asset_id="pv-1", verdict="conforming", online=True)
    c = client(state)
    with c.stream("GET", "/dispatch/default/v1/live") as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("application/x-ndjson")
        lines = response.iter_lines()
        first = json.loads(next(lines))
        assert [t["asset_id"] for t in first] == ["pv-1"]
        # A change reaches the stream as the next line; an unchanged poll sends nothing.
        state.twins.rows["pv-2"] = Twin(asset_id="pv-2", verdict="offline", online=False)
        second = json.loads(next(lines))
        assert [t["asset_id"] for t in second] == ["pv-1", "pv-2"]
        assert second[1]["verdict"] == "offline"


def test_cors_origins_restrict_the_preflight():
    from cofy.api import CofyAPI

    app = CofyAPI(modules=[], cors_origins=["https://host.example"])
    c = TestClient(app)
    allowed = c.options(
        "/health",
        headers={
            "Origin": "https://host.example",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization",
        },
    )
    assert allowed.status_code == 200
    assert allowed.headers["access-control-allow-origin"] == "https://host.example"
    refused = c.options(
        "/health",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
    )
    assert "access-control-allow-origin" not in refused.headers


def test_live_capped_and_unstarted_module_is_a_clean_404(monkeypatch):
    import cofy.modules.dispatch.module as dispatch_module

    state = MemoryState()
    monkeypatch.setattr(dispatch_module, "MAX_LIVE_STREAMS", 0)
    c = client(state)
    capped = c.get("/dispatch/default/v1/live")
    assert capped.status_code == 503
    assert capped.json()["code"] == "service-unavailable"

    monkeypatch.setattr(dispatch_module, "MAX_LIVE_STREAMS", 50)
    unstarted = DispatchModule(groups=[module(MemoryState()).groups[0]], state=None)
    from fastapi import FastAPI as _FastAPI

    bare = _FastAPI(exception_handlers=EXCEPTION_HANDLERS)
    bare.include_router(unstarted)
    missing = TestClient(bare).get("/dispatch/default/v1/live")
    assert missing.status_code == 404
