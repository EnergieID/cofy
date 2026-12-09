"""The ingest mount on a built API: reachable with the ingest key alone, while the API's routes keep their auth."""

import datetime as dt

from fastapi.testclient import TestClient

from cofy.api import CofyAPI
from cofy.integrations.forecast_push import ForecastPushIntegrationSettings
from tests.mocks.series_repository import MemorySeriesRepository

NOW = dt.datetime.now(dt.UTC)
CONFIG = {
    "type": "cofy_api",
    "auth": {"type": "token", "tokens": [{"name": "t", "key": "community-token"}]},
    "modules": [{"type": "timeseries", "source": {"type": "pushed_forecast", "series": "ecopower"}}],
    "integrations": [{"type": "forecast_push", "ingest_key": {"value": "ingest-key"}}],
}


def api() -> CofyAPI:
    cofy = CofyAPI.create(CONFIG)
    # Built from settings, the integration opens its store in start(); the mount's auth behaviour is what this
    # pins, and it holds before that: the repository it would store through is the only thing missing.
    cofy.integrations[0]._repository = MemorySeriesRepository()  # noqa: SLF001
    return cofy


def record() -> dict:
    return {
        "source": "ecopower",
        "issued_at": (NOW - dt.timedelta(minutes=5)).isoformat(),
        "start": (NOW - dt.timedelta(minutes=15)).isoformat(),
        "duration": "PT15M",
        "unit": "EUR/MWh",
        "value": 42.0,
    }


def test_a_push_reaches_the_integration_without_the_apis_auth():
    client = TestClient(api())

    response = client.post("/ingest/forecast_push/", json=record(), headers={"Authorization": "Bearer ingest-key"})

    assert response.status_code == 202
    assert response.json() == {"stored": 1}


def test_a_push_without_the_ingest_key_is_refused_by_the_integration():
    client = TestClient(api())

    response = client.post("/ingest/forecast_push/", json=record())

    assert response.status_code == 401


def test_the_apis_routes_still_require_the_apis_auth():
    client = TestClient(api())

    refused = client.get("/timeseries/default/v1")
    admitted = client.get("/timeseries/default/v1", headers={"Authorization": "Bearer community-token"})

    assert refused.status_code == 401
    assert admitted.status_code == 200


def test_resolve_names_the_built_integration_after_its_settings():
    named = ForecastPushIntegrationSettings.model_validate(
        {"type": "forecast_push", "ingest_key": {"value": "k"}, "name": "ecopower"}
    ).resolve()
    unnamed = ForecastPushIntegrationSettings.model_validate({"type": "forecast_push", "ingest_key": {"value": "k"}})

    assert named.name == "ecopower"
    assert unnamed.resolve().name == "forecast_push"
