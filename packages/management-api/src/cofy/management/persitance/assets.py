from __future__ import annotations

from abc import ABC, abstractmethod

from cofy.api import AssetSettings


class AssetsPersistence(ABC):
    @abstractmethod
    def all(self, slug: str) -> list[AssetSettings]:
        """List all assets of a community."""

    @abstractmethod
    def get(self, slug: str, name: str) -> AssetSettings:
        """Get one asset by community slug and the name it is referred to by."""

    @abstractmethod
    def create(self, slug: str, asset: AssetSettings) -> AssetSettings:
        """Create one asset for a community."""

    @abstractmethod
    def replace(self, slug: str, name: str, asset: AssetSettings) -> AssetSettings:
        """Replace one asset of a community."""

    @abstractmethod
    def delete(self, slug: str, name: str) -> None:
        """Delete one asset of a community."""
