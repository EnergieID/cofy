import pytest

from cofy.store import StoreSettings


def test_from_env_needs_a_dsn():
    with pytest.raises(ValueError):
        StoreSettings.from_env({})


def test_from_env_reads_the_dsn_and_defaults_the_schema():
    settings = StoreSettings.from_env({"COFY_STORE_DSN": "postgresql+asyncpg://u:p@h/db"})

    assert settings.dsn == "postgresql+asyncpg://u:p@h/db"
    assert settings.schema == "public"


def test_from_env_takes_the_schema_from_the_environment():
    settings = StoreSettings.from_env({"COFY_STORE_DSN": "postgresql+asyncpg://u:p@h/db", "COFY_STORE_SCHEMA": "cofy"})

    assert settings.schema == "cofy"
