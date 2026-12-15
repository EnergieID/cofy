"""Tests for CommunityRunner: what it serves for each settings file, and what it serves once that file changes."""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
import time
from pathlib import Path

import pytest
import yaml
from cofy.api import CofyAPI, encrypt_secret, generate_keypair, issue_community_token
from fastapi.testclient import TestClient
from opentelemetry import trace
from opentelemetry.trace import NonRecordingSpan, SpanContext
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.types import Receive, Scope, Send

from cofy.runner import CommunityRunner
from cofy.runner.runner import log_communities


def write(directory: Path, slug: str, settings: dict) -> None:
    """Replaced as the management API replaces it, so the change shows even within one clock tick."""
    staged = directory / f".{slug}.yaml.tmp"
    staged.write_text(yaml.safe_dump(settings))
    staged.replace(directory / f"{slug}.yaml")


def community(revision: int, title: str = "Demo") -> dict:
    return {
        "type": "cofy_api",
        "title": title,
        "revision": revision,
        "modules": [{"type": "billing", "name": "default"}],
    }


BROKEN = {"type": "cofy_api", "modules": [{"type": "no_such_module", "name": "x"}]}


def refreshed(runner: CommunityRunner) -> TestClient:
    asyncio.run(runner.refresh())
    return TestClient(runner)


def test_serves_each_community_under_its_slug(tmp_path: Path):
    write(tmp_path, "demo", community(1, "Demo"))
    write(tmp_path, "other", community(4, "Other"))
    client = refreshed(CommunityRunner(tmp_path))

    demo = client.get("/demo/openapi.json").json()
    other = client.get("/other/openapi.json").json()

    assert (demo["info"]["title"], demo["info"]["version"].split("+")[1]) == ("Demo", "1")
    assert (other["info"]["title"], other["info"]["version"].split("+")[1]) == ("Other", "4")
    assert demo["servers"] == [{"url": "/demo"}]
    assert list(demo["paths"]) == ["/billing/default/v2"]


def test_health_is_the_communitys_own(tmp_path: Path):
    write(tmp_path, "demo", community(3))
    client = refreshed(CommunityRunner(tmp_path))

    r = client.get("/demo/health")

    assert (r.status_code, r.json()) == (200, {"status": "ok", "revision": 3})


def test_a_change_is_built_and_swapped_in(tmp_path: Path):
    write(tmp_path, "demo", community(1, "Before"))
    runner = CommunityRunner(tmp_path)
    client = refreshed(runner)

    write(tmp_path, "demo", community(2, "After"))
    asyncio.run(runner.refresh())

    assert client.get("/demo/health").json() == {"status": "ok", "revision": 2}
    assert client.get("/demo/openapi.json").json()["info"]["title"] == "After"


def test_an_unchanged_file_is_not_built_again(tmp_path: Path):
    write(tmp_path, "demo", community(1))
    runner = CommunityRunner(tmp_path)
    asyncio.run(runner.refresh())
    built = runner.community("demo")

    asyncio.run(runner.refresh())

    assert runner.community("demo") is built


def test_settings_that_fail_keep_the_previous_api_serving(tmp_path: Path):
    write(tmp_path, "demo", community(1, "Working"))
    runner = CommunityRunner(tmp_path)
    client = refreshed(runner)

    write(tmp_path, "demo", BROKEN)
    asyncio.run(runner.refresh())

    assert client.get("/demo/health").json() == {"status": "ok", "revision": 1}
    assert client.get("/demo/openapi.json").json()["info"]["title"] == "Working"


def test_fixed_settings_are_current_again(tmp_path: Path):
    write(tmp_path, "demo", community(1))
    runner = CommunityRunner(tmp_path)
    client = refreshed(runner)
    write(tmp_path, "demo", BROKEN)
    asyncio.run(runner.refresh())

    write(tmp_path, "demo", community(3))
    asyncio.run(runner.refresh())

    assert client.get("/demo/health").json() == {"status": "ok", "revision": 3}


@pytest.mark.parametrize("content", [yaml.safe_dump(BROKEN), "", "modules: [unclosed"])
def test_settings_that_never_built_are_unavailable(tmp_path: Path, content: str, caplog: pytest.LogCaptureFixture):
    (tmp_path / "demo.yaml").write_text(content)
    client = refreshed(CommunityRunner(tmp_path))

    health = client.get("/demo/health")

    assert health.status_code == 503
    assert client.get("/demo/openapi.json").status_code == 503
    assert "'demo' failed to build" in caplog.text


def test_one_broken_community_leaves_the_others_alone(tmp_path: Path):
    write(tmp_path, "broken", BROKEN)
    write(tmp_path, "demo", community(1))
    client = refreshed(CommunityRunner(tmp_path))

    assert client.get("/demo/health").json() == {"status": "ok", "revision": 1}


def with_encrypted_secret(settings: dict, public_key: str) -> dict:
    """*settings* with a source whose integration holds an encrypted secret."""
    return settings | {
        "integrations": [{"type": "entsoe", "api_key": {"encrypted": encrypt_secret("real", public_key)}}],
        "resources": [{"type": "source", "name": "prices", "value": {"type": "entsoe_day_ahead"}}],
        "modules": [{"type": "tariff", "name": "spot", "source": {"type": "resource", "name": "prices"}}],
    }


def test_encrypted_secrets_are_decrypted_with_the_runners_key(tmp_path: Path):
    private_key, public_key = generate_keypair()
    write(tmp_path, "demo", with_encrypted_secret(community(1), public_key))
    client = refreshed(CommunityRunner(tmp_path, decryption_key=private_key))

    assert client.get("/demo/health").status_code == 200


def test_encrypted_secrets_dont_build_without_the_runners_key(tmp_path: Path, caplog: pytest.LogCaptureFixture):
    _, public_key = generate_keypair()
    write(tmp_path, "demo", with_encrypted_secret(community(1), public_key))
    client = refreshed(CommunityRunner(tmp_path))

    assert client.get("/demo/health").status_code == 503
    assert "is encrypted, but no key was given" in caplog.text


def test_a_community_token_is_accepted_on_its_own_community_only(tmp_path: Path):
    """The runner gives each build its key and its slug, so a management-issued token works there and nowhere else."""
    key = "ab" * 32
    with_token_auth = community(1) | {"auth": {"type": "token", "tokens": [{"name": "demo", "key": "demokey"}]}}
    write(tmp_path, "demo", with_token_auth)
    write(tmp_path, "other", with_token_auth)
    client = refreshed(CommunityRunner(tmp_path, community_token_key=key))
    mine = issue_community_token(key=key, slug="demo", role="community_editor", sub="person")
    other = issue_community_token(key=key, slug="other", role="community_editor", sub="person")

    # 422: the request reaches the billing route's body validation, so it authenticated.
    assert client.post("/demo/billing/default/v2", headers={"Authorization": f"Bearer {mine}"}).status_code == 422
    assert client.post("/demo/billing/default/v2", headers={"Authorization": f"Bearer {other}"}).status_code == 401
    # The community's own API keys keep working beside it.
    assert client.post("/demo/billing/default/v2", headers={"Authorization": "Bearer demokey"}).status_code == 422


def test_a_removed_community_is_no_longer_served(tmp_path: Path):
    write(tmp_path, "demo", community(1))
    runner = CommunityRunner(tmp_path)
    client = refreshed(runner)

    (tmp_path / "demo.yaml").unlink()
    asyncio.run(runner.refresh())

    assert client.get("/demo/health").status_code == 404
    assert client.get("/demo/openapi.json").status_code == 404


@pytest.fixture
def logging_communities():
    factory = logging.getLogRecordFactory()
    log_communities()
    yield
    logging.setLogRecordFactory(factory)


def logging_api(settings: dict, context: dict | None = None, **overrides) -> Starlette:
    """An API whose /health logs a warning."""

    async def health(request: Request) -> JSONResponse:
        logging.getLogger("test").warning("checked")
        return JSONResponse({})

    async def noop() -> None:
        return None

    api = Starlette(routes=[Route("/health", health)])
    api.revision = settings["revision"]  # ty: ignore[missing-attribute]
    api.start = noop  # ty: ignore[missing-attribute]
    api.stop = noop  # ty: ignore[missing-attribute]
    return api


@pytest.mark.usefixtures("logging_communities")
def test_records_say_which_communitys_request_they_were_logged_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    monkeypatch.setattr("cofy.runner.runner.CofyAPI.create", logging_api)
    write(tmp_path, "demo", community(1))
    client = refreshed(CommunityRunner(tmp_path))
    logging.getLogger("test").warning("outside")

    assert client.get("/demo/health").status_code == 200
    assert [(r.getMessage(), r.context) for r in caplog.records if r.name == "test"] == [  # ty: ignore[missing-attribute]
        ("outside", ""),
        ("checked", " [demo]"),
    ]


@pytest.mark.usefixtures("logging_communities")
def test_records_say_which_trace_they_were_logged_in(caplog: pytest.LogCaptureFixture):
    with trace.use_span(NonRecordingSpan(SpanContext(trace_id=0xABC, span_id=0x1, is_remote=False))):
        logging.getLogger("test").warning("inside")
    logging.getLogger("test").warning("outside")

    assert [(r.getMessage(), r.trace) for r in caplog.records if r.name == "test"] == [  # ty: ignore[missing-attribute]
        ("inside", f" trace_id={0xABC:032x}"),
        ("outside", ""),
    ]


def test_an_unknown_community_is_not_found(tmp_path: Path):
    client = refreshed(CommunityRunner(tmp_path))

    assert client.get("/nope/health").status_code == 404
    assert client.get("/nope/openapi.json").status_code == 404


def test_only_the_listed_communities_are_served(tmp_path: Path):
    write(tmp_path, "demo", community(1))
    write(tmp_path, "other", community(1))
    client = refreshed(CommunityRunner(tmp_path, communities=frozenset({"other"})))

    assert client.get("/demo/health").status_code == 404
    assert client.get("/other/health").status_code == 200


def test_files_other_than_settings_are_ignored(tmp_path: Path):
    write(tmp_path, "demo", community(1))
    (tmp_path / ".demo.yaml.lock").write_text("")
    (tmp_path / "notes.txt").write_text("")
    runner = CommunityRunner(tmp_path)

    asyncio.run(runner.refresh())

    assert runner.community("demo") is not None
    assert runner.community(".demo.yaml") is None
    assert runner.community("notes") is None


def test_serving_builds_every_community_and_keeps_checking_for_changes(tmp_path: Path):
    write(tmp_path, "demo", community(1))

    with TestClient(CommunityRunner(tmp_path, poll_interval=dt.timedelta(milliseconds=20))) as client:
        assert client.get("/demo/health").json()["revision"] == 1

        write(tmp_path, "demo", community(2))
        deadline = time.monotonic() + 5
        while client.get("/demo/health").json()["revision"] != 2:
            assert time.monotonic() < deadline, "the change was never picked up"
            time.sleep(0.02)


ENTSOE = {"type": "entsoe", "api_key": {"value": "k"}}


def lifecycled(revision: int, title: str) -> dict:
    """Settings holding an integration with a connection, so its start/stop shows in the swap."""
    return {
        "type": "cofy_api",
        "title": title,
        "revision": revision,
        "integrations": [ENTSOE],
        "modules": [{"type": "tariff", "name": "spot", "source": {"type": "entsoe_day_ahead"}}],
    }


def spy_lifecycle(monkeypatch: pytest.MonkeyPatch, events: list[str]) -> None:
    async def start(self: CofyAPI):
        events.append(f"start {self.title}")

    async def stop(self: CofyAPI):
        events.append(f"stop {self.title}")

    monkeypatch.setattr(CofyAPI, "start", start)
    monkeypatch.setattr(CofyAPI, "stop", stop)


def test_a_swap_starts_the_new_app_and_stops_the_replaced_one(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    events: list[str] = []
    spy_lifecycle(monkeypatch, events)
    write(tmp_path, "demo", lifecycled(1, "Before"))
    runner = CommunityRunner(tmp_path)
    client = refreshed(runner)
    previous = runner.community("demo")
    assert previous is not None and previous.app is not None

    write(tmp_path, "demo", lifecycled(2, "After"))
    asyncio.run(runner.refresh())

    assert events == ["start Before", "start After", "stop Before"]
    assert runner.community("demo") is not previous
    assert previous.closed
    assert client.get("/demo/health").json() == {"status": "ok", "revision": 2}


def test_a_new_app_that_fails_to_start_keeps_the_previous_serving(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    events: list[str] = []
    spy_lifecycle(monkeypatch, events)
    write(tmp_path, "demo", lifecycled(1, "Before"))
    runner = CommunityRunner(tmp_path)
    client = refreshed(runner)
    previous = runner.community("demo")
    assert previous is not None and previous.app is not None

    async def refusing(self: CofyAPI):
        raise RuntimeError("no")

    monkeypatch.setattr(CofyAPI, "start", refusing)
    write(tmp_path, "demo", lifecycled(2, "After"))
    asyncio.run(runner.refresh())

    assert events == ["start Before", "stop After"]
    assert runner.community("demo") is previous
    assert not previous.closed
    assert client.get("/demo/health").json() == {"status": "ok", "revision": 1}


def test_retiring_a_community_with_a_request_in_flight_leaves_the_stopping_to_dispatch(tmp_path: Path):
    from cofy.runner.runner import Community

    events: list[str] = []

    class StubApp:
        async def stop(self):
            events.append("stop")

    replaced = Community(app=StubApp(), signature=(0, 0, 0), inflight=1)  # ty: ignore[invalid-argument-type]
    runner = CommunityRunner(tmp_path)

    asyncio.run(runner._retire(replaced))
    assert events == []


def test_retiring_twice_stops_once_and_retiring_a_never_built_community_stops_nothing(tmp_path: Path):
    from cofy.runner.runner import Community

    events: list[str] = []

    class StubApp:
        async def stop(self):
            events.append("stop")

    replaced = Community(app=StubApp(), signature=(0, 0, 0))  # ty: ignore[invalid-argument-type]
    never_built = Community(app=None, signature=(0, 0, 0))
    runner = CommunityRunner(tmp_path)

    asyncio.run(runner._retire(replaced))
    asyncio.run(runner._retire(replaced))
    asyncio.run(runner._retire(never_built))

    assert events == ["stop"]


def test_a_failed_build_keeps_the_previous_records_inflight_accounting(tmp_path: Path):
    from cofy.runner.runner import Community

    events: list[str] = []
    runner = CommunityRunner(tmp_path)

    class StubApp:
        async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
            events.append("serve")
            write(tmp_path, "demo", BROKEN)
            await runner.refresh()  # the rebuild fails, mid-request

            assert runner.community("demo") is replaced

            write(tmp_path, "demo", community(3))
            await runner.refresh()  # a good build swaps in and retires this app

            assert runner.community("demo") is not replaced
            assert events == ["serve"]

        async def stop(self):
            events.append("stop")

    replaced = Community(app=StubApp(), signature=(0, 0, 0))  # ty: ignore[invalid-argument-type]
    runner._served["demo"] = replaced

    async def receive():
        return {"type": "http.request"}

    async def send(message):
        pass

    asyncio.run(runner.dispatch({"type": "http", "path_params": {"slug": "demo"}}, receive, send))

    assert events == ["serve", "stop"]


def test_a_community_replaced_mid_request_stops_once_its_last_request_is_done(tmp_path: Path):
    from cofy.runner.runner import Community

    events: list[str] = []
    runner = CommunityRunner(tmp_path)

    class StubApp:
        async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
            events.append("serve")
            await runner._retire(replaced)

        async def stop(self):
            events.append("stop")

    replaced = Community(app=StubApp(), signature=(0, 0, 0))  # ty: ignore[invalid-argument-type]
    runner._served["demo"] = replaced

    async def receive():
        return {"type": "http.request"}

    async def send(message):
        pass

    asyncio.run(runner.dispatch({"type": "http", "path_params": {"slug": "demo"}}, receive, send))

    assert events == ["serve", "stop"]


def test_cors_origins_reach_the_built_community_api(tmp_path: Path):
    write(tmp_path, "demo", community(1))
    client = refreshed(CommunityRunner(tmp_path, cors_origins=["https://host.example"]))

    allowed = client.options(
        "/demo/health",
        headers={"Origin": "https://host.example", "Access-Control-Request-Method": "GET"},
    )
    assert allowed.headers["access-control-allow-origin"] == "https://host.example"
    refused = client.options(
        "/demo/health",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
    )
    assert "access-control-allow-origin" not in refused.headers


def test_cors_wildcard_by_default(tmp_path: Path):
    write(tmp_path, "demo", community(1))
    client = refreshed(CommunityRunner(tmp_path))
    preflight = client.options(
        "/demo/health",
        headers={"Origin": "https://any.example", "Access-Control-Request-Method": "GET"},
    )
    assert preflight.headers["access-control-allow-origin"] == "*"
