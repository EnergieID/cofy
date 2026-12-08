"""The forecast_push integration's lifecycle: what check sees, what start opens, what stop releases."""

import pytest

from cofy.api import SourceError
from cofy.integrations.forecast_push import ForecastPushIntegration
from tests.mocks.series_repository import MemorySeriesRepository

UNREACHABLE_DSN = "postgresql+asyncpg://postgres:postgres@localhost:1/store"


@pytest.mark.asyncio
async def test_check_reports_nothing_to_check_without_a_store_dsn(monkeypatch):
    monkeypatch.delenv("COFY_STORE_DSN", raising=False)

    assert await ForecastPushIntegration(ingest_key="k").check() is False


@pytest.mark.asyncio
async def test_check_raises_when_the_store_cannot_be_reached(monkeypatch):
    monkeypatch.setenv("COFY_STORE_DSN", UNREACHABLE_DSN)

    with pytest.raises(SourceError, match="store"):
        await ForecastPushIntegration(ingest_key="k").check()


@pytest.mark.asyncio
async def test_an_injected_repository_survives_start_and_stop():
    repository = MemorySeriesRepository()
    integration = ForecastPushIntegration(ingest_key="k", repository=repository)

    await integration.start()
    await integration.stop()

    assert integration.repository is repository


@pytest.mark.asyncio
async def test_start_opens_the_store_and_stop_releases_it(monkeypatch):
    monkeypatch.setenv("COFY_STORE_DSN", UNREACHABLE_DSN)
    integration = ForecastPushIntegration(ingest_key="k")

    with pytest.raises(SourceError, match="has not started"):
        integration.repository  # noqa: B018

    await integration.start()
    opened = integration.repository
    await integration.stop()

    assert opened is not None
    with pytest.raises(SourceError, match="has not started"):
        integration.repository  # noqa: B018
