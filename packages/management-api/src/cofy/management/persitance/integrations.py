from __future__ import annotations

from abc import ABC, abstractmethod

from cofy.api import IntegrationSettings


class IntegrationsPersistence(ABC):
    @abstractmethod
    def all(self, slug: str) -> list[IntegrationSettings]:
        """List all integrations of a community."""

    @abstractmethod
    def get(self, slug: str, name: str) -> IntegrationSettings:
        """Get one integration by community slug and the name it is referred to by."""

    @abstractmethod
    def create(self, slug: str, integration: IntegrationSettings) -> IntegrationSettings:
        """Create one integration for a community."""

    @abstractmethod
    def replace(self, slug: str, name: str, integration: IntegrationSettings) -> IntegrationSettings:
        """Replace one integration of a community."""

    @abstractmethod
    def delete(self, slug: str, name: str) -> None:
        """Delete one integration of a community."""
