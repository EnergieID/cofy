"""The ingest route: what a good push stores, and what a bad one gets back."""

import datetime as dt

from fastapi.testclient import TestClient

from cofy.integrations.forecast_push import ForecastPushIntegration
from cofy.integrations.forecast_push.ingest import (
    MAX_FAILED_AUTH_PER_MINUTE,
    MAX_PUSHES_PER_MINUTE,
    ingest_app,
)
from tests.mocks.series_repository import MemorySeriesRepository

KEY = "ingest-key"
NOW = dt.datetime.now(dt.UTC)


def integration(repository: MemorySeriesRepository | None = None) -> ForecastPushIntegration:
    built = ForecastPushIntegration(ingest_key=KEY, repository=repository or MemorySeriesRepository())
    # the API names a built integration after its settings (resolve()); the ingest app and series ids use it
    built.name = "forecast_push"
    return built


def record(**overrides) -> dict:
    body = {
        "source": "ecopower",
        "issued_at": (NOW - dt.timedelta(minutes=5)).isoformat(),
        "start": (NOW - dt.timedelta(minutes=15)).isoformat(),
        "duration": "PT15M",
        "unit": "EUR/MWh",
        "value": 42.0,
    }
    body.update(overrides)
    return body


def push(body, key: str = KEY) -> TestClient:
    client = TestClient(ingest_app(integration()))
    return client.post("/", json=body, headers={"Authorization": f"Bearer {key}"})


def test_a_push_is_stored_under_the_series_its_source_names():
    repository = MemorySeriesRepository()
    client = TestClient(ingest_app(integration(repository)))

    response = client.post("/", json=record(), headers={"Authorization": f"Bearer {KEY}"})

    assert response.status_code == 202
    assert response.json() == {"stored": 1}
    assert repository.saved[0][0] == "forecast_push/ecopower"
    row = repository.saved[0][1][0]
    assert row.timestamp == NOW - dt.timedelta(minutes=15)
    assert row.issued_at == NOW - dt.timedelta(minutes=5)
    assert row.columns == {"unit": "EUR/MWh", "duration": "PT15M", "value": 42.0}


def test_a_push_of_records_is_stored_per_series():
    repository = MemorySeriesRepository()
    client = TestClient(ingest_app(integration(repository)))
    body = [
        record(source="ecopower", value=1.0),
        record(source="ecopower", start=(NOW - dt.timedelta(minutes=30)).isoformat(), value=2.0),
        record(source="elia", value=3.0),
    ]

    response = client.post("/", json=body, headers={"Authorization": f"Bearer {KEY}"})

    assert response.status_code == 202
    assert response.json() == {"stored": 3}
    assert {series for series, _ in repository.saved} == {"forecast_push/ecopower", "forecast_push/elia"}


def test_a_push_of_quantiles_only_stores_them_as_pushed():
    repository = MemorySeriesRepository()
    client = TestClient(ingest_app(integration(repository)))
    body = record(value=None, p50=40.0, p10=35.0, p90=45.0)

    response = client.post("/", json=body, headers={"Authorization": f"Bearer {KEY}"})

    assert response.status_code == 202
    assert repository.saved[0][1][0].columns == {
        "unit": "EUR/MWh",
        "duration": "PT15M",
        "p10": 35.0,
        "p50": 40.0,
        "p90": 45.0,
    }


def test_a_push_without_a_timezone_is_taken_as_utc():
    repository = MemorySeriesRepository()
    client = TestClient(ingest_app(integration(repository)))
    body = record(issued_at=(NOW - dt.timedelta(minutes=5)).replace(tzinfo=None).isoformat())

    response = client.post("/", json=body, headers={"Authorization": f"Bearer {KEY}"})

    assert response.status_code == 202
    assert repository.saved[0][1][0].issued_at.tzinfo is dt.UTC


def test_a_push_without_a_bearer_token_is_refused():
    client = TestClient(ingest_app(integration()))

    response = client.post("/", json=record())

    assert response.status_code == 401


def test_a_push_with_the_wrong_key_is_refused():
    response = push(record(), key="not-the-key")

    assert response.status_code == 401


def test_a_push_with_an_unknown_field_is_refused():
    response = push(record(what="ever"))

    assert response.status_code == 422


def test_a_push_issued_long_ago_is_refused():
    response = push(record(issued_at=(NOW - dt.timedelta(days=8)).isoformat()))

    assert response.status_code == 422


def test_a_push_issued_far_ahead_is_refused():
    response = push(record(issued_at=(NOW + dt.timedelta(days=2)).isoformat()))

    assert response.status_code == 422


def test_a_push_without_a_value_or_a_median_is_refused():
    response = push(record(value=None))

    assert response.status_code == 422


def test_a_push_with_an_empty_interval_is_refused():
    response = push(record(duration="PT0S"))

    assert response.status_code == 422


def test_a_push_of_a_non_finite_value_is_refused():
    client = TestClient(ingest_app(integration()))
    body = str(record(value="NaN")).replace("'", '"').encode()

    response = client.post(
        "/",
        content=body,
        headers={"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"},
    )

    assert response.status_code == 422


def test_too_many_pushes_get_a_retry_after():
    client = TestClient(ingest_app(integration()))

    for _ in range(MAX_PUSHES_PER_MINUTE):
        assert client.post("/", json=record(), headers={"Authorization": f"Bearer {KEY}"}).status_code == 202
    throttled = client.post("/", json=record(), headers={"Authorization": f"Bearer {KEY}"})

    assert throttled.status_code == 429
    assert int(throttled.headers["Retry-After"]) >= 1


def test_failed_authentications_have_their_own_smaller_budget():
    client = TestClient(ingest_app(integration()))

    for _ in range(MAX_FAILED_AUTH_PER_MINUTE):
        assert client.post("/", json=record(), headers={"Authorization": "Bearer wrong"}).status_code == 401
    throttled = client.post("/", json=record(), headers={"Authorization": "Bearer wrong"})

    assert throttled.status_code == 429


def test_failed_authentications_do_not_spend_the_pushers_budget():
    client = TestClient(ingest_app(integration()))

    for _ in range(MAX_FAILED_AUTH_PER_MINUTE):
        client.post("/", json=record(), headers={"Authorization": "Bearer wrong"})

    assert client.post("/", json=record(), headers={"Authorization": f"Bearer {KEY}"}).status_code == 202


def test_a_bearer_scheme_is_taken_in_any_case():
    repository = MemorySeriesRepository()
    client = TestClient(ingest_app(integration(repository)))

    response = client.post("/", json=record(), headers={"Authorization": f"bearer {KEY}"})

    assert response.status_code == 202


def test_a_start_far_from_its_issue_time_is_refused():
    response = push(record(start=(NOW + dt.timedelta(days=400)).isoformat()))

    assert response.status_code == 422
