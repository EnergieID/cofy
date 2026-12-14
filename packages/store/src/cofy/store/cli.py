"""The `cofy-store-migrate` command: apply the store's migrations, by hand, from a one-off container.

The app entrypoints never migrate and never write to the mounted data dir; this command is the
one thing that touches the schema, run deliberately: backup first, then
`docker compose run --rm <service> cofy-store-migrate`, with the services running - migrations
are expand/contract and never require a stop.
"""

import sys
from pathlib import Path

from alembic import command
from alembic.config import Config

from .settings import StoreSettings

MIGRATIONS = Path(__file__).parent / "migrations"


def migrate(settings: StoreSettings) -> None:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS))
    config.set_main_option("sqlalchemy.url", settings.dsn)
    config.set_main_option("cofy.schema", settings.schema)
    command.upgrade(config, "head")


def main(argv: list[str] | None = None) -> int:
    try:
        settings = StoreSettings.from_env()
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    migrate(settings)
    return 0
