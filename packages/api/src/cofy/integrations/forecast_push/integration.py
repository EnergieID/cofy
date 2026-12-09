"""Receives forecasts pushed to the community API, and reads them back as an ordinary source.

A pusher - Ecopower's forecast service, say - posts records to the ingest route this integration offers at
`/ingest/<name>` (see `ingest`), authenticating with its ingest key. What was pushed is stored in the store with the
issue time it came with, and a `pushed_forecast` source reads it back, including as it was known at any earlier moment.

The store's Postgres comes from `COFY_STORE_DSN` (and `COFY_STORE_SCHEMA`, one schema per community), read when the
integration starts; without it the integration cannot start and the community keeps its previous build.
"""

from typing import TYPE_CHECKING, Literal

from cofy.store import PostgresSeriesRepository, SeriesRepository, StoreSettings, create_engine
from fastapi import FastAPI
from pydantic import Field
from sqlalchemy import text

from cofy.api import Integration, IntegrationSettings, Secret, SourceError

from .ingest import ingest_app

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncEngine


class ForecastPushIntegrationSettings(IntegrationSettings):
    type: Literal["forecast_push"] = "forecast_push"
    ingest_key: Secret = Field(description="The key a pusher presents at the ingest route, as a bearer token.")


class ForecastPushIntegration(Integration, settings=ForecastPushIntegrationSettings):
    """The forecast push: an ingest route on the community API, and the store the pushed series are kept in.

    Series are stored under `<name>/<series>`: the integration's name, then the name the pusher's records give.
    """

    def __init__(self, ingest_key: str, store: StoreSettings | None = None, repository: SeriesRepository | None = None):
        """The forecast push.

        Args:
            ingest_key: The key pushers authenticate with, at the ingest route.
            store: Where the store's Postgres is; from `COFY_STORE_DSN` when not given.
            repository: The series repository to store in, instead of one opened from the store settings.
        """
        if not ingest_key:
            raise ValueError("ingest_key must be provided")
        self.ingest_key = ingest_key
        self.store_settings = store
        self._injected_repository = repository
        self._repository = repository
        self._engine: AsyncEngine | None = None

    @property
    def repository(self) -> SeriesRepository:
        if self._repository is None:
            raise SourceError("The forecast_push integration has not started, so its store is not open.")
        return self._repository

    def series_id(self, series: str) -> str:
        """The id a pushed series is stored under."""
        return f"{self.name}/{series}"

    async def check(self) -> bool:
        try:
            store = self.store_settings or StoreSettings.from_env()
        except ValueError:
            # The store is deployment wiring: where no DSN is configured, there is nothing to check.
            return False
        engine = create_engine(store)
        try:
            async with engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
        except Exception as exc:
            raise SourceError("The store the pushed forecasts are kept in couldn't be reached.") from exc
        finally:
            await engine.dispose()
        return True

    async def start(self) -> None:
        if self._repository is None:
            store = self.store_settings or StoreSettings.from_env()
            self._engine = create_engine(store)
            self._repository = PostgresSeriesRepository(self._engine, store.schema)

    async def stop(self) -> None:
        if self._engine is not None:
            await self._engine.dispose()
            self._engine = None
            self._repository = None

    def routes(self) -> FastAPI:
        return ingest_app(self)
