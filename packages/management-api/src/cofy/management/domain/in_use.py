"""Refusing to delete a resource or integration that is still referenced."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from cofy.api import AssetSettings
from cofy.api.module import ModuleSettings
from cofy.api.references import references_in
from cofy.api.resource import ResourceSettings

from ..errors import ResourceInUseError


def check_unused(collection: str, name: str, *holders: Sequence[Any]) -> None:
    """Refuse to delete the item `name` of `collection` while a module, resource or asset references it."""
    users = [f"{_label(settings)}" for settings in _all(holders) if _references(settings, collection, name)]
    if users:
        raise ResourceInUseError(f"{collection.capitalize()} {name!r} is still referenced by {', '.join(users)}")


def _all(holders: tuple[Sequence[Any], ...]) -> list[Any]:
    return [item for holder in holders for item in holder]


def _label(settings: Any) -> str:
    if isinstance(settings, ModuleSettings):
        return f"module {settings.type}:{settings.name}"
    if isinstance(settings, AssetSettings):
        return f"asset {settings.name}"
    if isinstance(settings, ResourceSettings):
        return f"resource {settings.name}"
    return f"{getattr(settings, 'type', 'item')} {getattr(settings, 'name', '?')}"


def _references(settings: Any, collection: str, name: str) -> bool:
    return any(ref.name == name for ref in references_in(settings, collection))
