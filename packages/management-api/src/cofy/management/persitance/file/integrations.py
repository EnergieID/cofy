from cofy.api import IntegrationSettings

from ...errors import ResourceAlreadyExistsError, ResourceNotFoundError
from ..integrations import IntegrationsPersistence
from .base import CommunityFileStore


class FileIntegrationsPersistence(CommunityFileStore, IntegrationsPersistence):
    def all(self, slug: str) -> list[IntegrationSettings]:
        with self._open_community_config(slug, "read") as config:
            return config.integrations

    def get(self, slug: str, name: str) -> IntegrationSettings:
        with self._open_community_config(slug, "read") as config:
            for integration in config.integrations:
                if integration.name == name:
                    return integration
            raise ResourceNotFoundError(f"Integration {name!r} not found")

    def create(self, slug: str, integration: IntegrationSettings) -> IntegrationSettings:
        with self._open_community_config(slug, "write") as config:
            if any(existing.name == integration.name for existing in config.integrations):
                raise ResourceAlreadyExistsError(f"Integration {integration.name!r} already exists")
            config.integrations = config.integrations + [integration]
            return integration

    def replace(self, slug: str, name: str, integration: IntegrationSettings) -> IntegrationSettings:
        with self._open_community_config(slug, "write") as config:
            index = next((i for i, existing in enumerate(config.integrations) if existing.name == name), None)
            if index is None:
                raise ResourceNotFoundError(f"Integration {name!r} not found")
            config.integrations[index] = integration
            return integration

    def delete(self, slug: str, name: str) -> None:
        with self._open_community_config(slug, "write") as config:
            for i, integration in enumerate(config.integrations):
                if integration.name == name:
                    del config.integrations[i]
                    return
            raise ResourceNotFoundError(f"Integration {name!r} not found")
