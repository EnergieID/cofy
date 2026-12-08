import os
from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class StoreSettings:
    """Where the store's Postgres lives, and which schema holds the tables.

    One schema per community; the tables are always schema-qualified, so a process only ever
    sees the community it was configured for.
    """

    dsn: str
    schema: str = "public"

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "StoreSettings":
        environment = os.environ if env is None else env
        dsn = environment.get("COFY_STORE_DSN")
        if not dsn:
            raise ValueError(
                "COFY_STORE_DSN is not set: the store needs a Postgres DSN, e.g. postgresql+asyncpg://user:pass@host/db"
            )
        return cls(dsn=dsn, schema=environment.get("COFY_STORE_SCHEMA", "public"))
