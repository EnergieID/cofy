from collections.abc import Generator
from contextlib import contextmanager

from pydantic import TypeAdapter

from cofy.api import IntegrationSettings
from cofy.api.references import resolving


@contextmanager
def with_integrations(*integrations: dict) -> Generator[None]:
    """Build settings as a configuration holding these integrations would, for settings built on their own."""
    adapter = TypeAdapter(IntegrationSettings.union_type())
    with resolving([], [adapter.validate_python(item) for item in integrations]):
        yield
