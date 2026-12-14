from sqlalchemy.ext.asyncio import AsyncEngine, async_engine_from_config

from .settings import StoreSettings


def create_engine(settings: StoreSettings) -> AsyncEngine:
    """An engine for the store's Postgres, with a modest pool: one process, one community."""
    config = {
        "sqlalchemy.url": settings.dsn,
        "sqlalchemy.pool_size": "5",
        "sqlalchemy.max_overflow": "5",
        "sqlalchemy.pool_pre_ping": "true",
    }
    return async_engine_from_config(config)
