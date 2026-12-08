"""The API's lifespan: what it holds - its integrations, then its modules - starts before use and stops after."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from cofy.api import CofyAPI
from cofy.integrations.demo import DemoIntegration

ENTSOE = {"type": "entsoe", "api_key": {"value": "k"}}


def config(modules: list[dict], integrations: list[dict]) -> dict:
    return {"type": "cofy_api", "modules": modules, "integrations": integrations}


def tariff(name: str, source: dict) -> dict:
    return {"type": "tariff", "name": name, "source": source}


def record(instance, events: list[str], label: str) -> None:
    """Replace one object's start/stop with ones that note they ran."""

    async def start():
        events.append(f"{label}.start")

    async def stop():
        events.append(f"{label}.stop")

    instance.start = start
    instance.stop = stop


def recorded(cofy: CofyAPI, events: list[str]) -> None:
    record(cofy.integrations[0], events, "integration")
    record(cofy.modules[0], events, "module")


def test_start_opens_integrations_then_modules_and_stop_reverses(monkeypatch):
    cofy = CofyAPI.create(config([tariff("be", {"type": "entsoe_day_ahead"})], [ENTSOE]))
    events: list[str] = []
    recorded(cofy, events)

    asyncio.run(cofy.start())
    asyncio.run(cofy.stop())

    assert events == ["integration.start", "module.start", "module.stop", "integration.stop"]


def test_sources_sharing_an_integration_start_it_once(monkeypatch):
    cofy = CofyAPI.create(
        config(
            [
                tariff("be", {"type": "entsoe_day_ahead", "country_code": "BE"}),
                tariff("nl", {"type": "entsoe_day_ahead", "country_code": "NL"}),
            ],
            [ENTSOE],
        )
    )
    events: list[str] = []
    record(cofy.integrations[0], events, "integration")

    asyncio.run(cofy.start())

    assert len(cofy.integrations) == 1
    assert events == ["integration.start"]


def test_an_integration_nothing_references_is_never_adopted():
    cofy = CofyAPI.create(
        config(
            [tariff("be", {"type": "entsoe_day_ahead"})],
            [ENTSOE, {"type": "entsoe", "name": "other", "api_key": {"value": "other-key"}}],
        )
    )

    assert len(cofy.integrations) == 1


def test_the_asgi_lifespan_starts_and_stops_what_the_api_holds(monkeypatch):
    cofy = CofyAPI.create(config([tariff("be", {"type": "entsoe_day_ahead"})], [ENTSOE]))
    events: list[str] = []
    recorded(cofy, events)

    with TestClient(cofy):
        assert events == ["integration.start", "module.start"]
    assert events == ["integration.start", "module.start", "module.stop", "integration.stop"]


def test_starting_twice_starts_once_and_stopping_without_start_is_safe(monkeypatch):
    cofy = CofyAPI.create(config([tariff("be", {"type": "entsoe_day_ahead"})], [ENTSOE]))
    events: list[str] = []
    recorded(cofy, events)

    asyncio.run(cofy.start())
    asyncio.run(cofy.start())
    assert events.count("integration.start") == 1

    fresh = CofyAPI.create(config([tariff("be", {"type": "entsoe_day_ahead"})], [ENTSOE]))
    record(fresh.integrations[0], events, "integration")
    asyncio.run(fresh.stop())
    assert events.count("integration.stop") == 0


def test_a_module_that_fails_to_start_leaves_what_started_released_by_stop(monkeypatch):
    cofy = CofyAPI.create(config([tariff("be", {"type": "entsoe_day_ahead"})], [ENTSOE]))
    events: list[str] = []
    record(cofy.integrations[0], events, "integration")

    async def failing():
        raise RuntimeError("no")

    cofy.modules[0].start = failing

    with pytest.raises(RuntimeError):
        asyncio.run(cofy.start())

    asyncio.run(cofy.stop())
    assert events == ["integration.start", "integration.stop"]


def test_a_demo_integration_defaults_to_no_lifecycle():
    integration = DemoIntegration()

    assert asyncio.run(integration.start()) is None
    assert asyncio.run(integration.stop()) is None


def test_start_and_stop_do_not_break_a_module_free_api():
    cofy = CofyAPI.create({"type": "cofy_api", "modules": [], "integrations": []})

    asyncio.run(cofy.start())
    asyncio.run(cofy.stop())
