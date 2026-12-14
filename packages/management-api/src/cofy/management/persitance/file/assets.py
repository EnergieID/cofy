from cofy.api import AssetSettings

from ...errors import ResourceAlreadyExistsError, ResourceNotFoundError
from ..assets import AssetsPersistence
from .base import CommunityFileStore


class FileAssetsPersistence(CommunityFileStore, AssetsPersistence):
    def all(self, slug: str) -> list[AssetSettings]:
        with self._open_community_config(slug, "read") as config:
            return config.assets

    def get(self, slug: str, name: str) -> AssetSettings:
        with self._open_community_config(slug, "read") as config:
            for asset in config.assets:
                if asset.name == name:
                    return asset
            raise ResourceNotFoundError(f"Asset {name!r} not found")

    def create(self, slug: str, asset: AssetSettings) -> AssetSettings:
        with self._open_community_config(slug, "write") as config:
            if any(existing.name == asset.name for existing in config.assets):
                raise ResourceAlreadyExistsError(f"Asset {asset.name!r} already exists")
            config.assets = config.assets + [asset]
            return asset

    def replace(self, slug: str, name: str, asset: AssetSettings) -> AssetSettings:
        with self._open_community_config(slug, "write") as config:
            index = next((i for i, existing in enumerate(config.assets) if existing.name == name), None)
            if index is None:
                raise ResourceNotFoundError(f"Asset {name!r} not found")
            config.assets[index] = asset
            return asset

    def delete(self, slug: str, name: str) -> None:
        with self._open_community_config(slug, "write") as config:
            for i, asset in enumerate(config.assets):
                if asset.name == name:
                    del config.assets[i]
                    return
            raise ResourceNotFoundError(f"Asset {name!r} not found")
