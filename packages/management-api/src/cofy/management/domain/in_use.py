"""Refusing to delete a resource or integration that is still referenced."""

from __future__ import annotations

from typing import Any

from cofy.api.module import ModuleSettings
from cofy.api.references import references_in

from ..errors import ResourceInUseError


def check_unused(collection: str, name: str, modules: list[ModuleSettings], resources: list[Any]) -> None:
    """Refuse to delete the item `name` of `collection` while a module or resource references it."""
    users = [f"module {module.type}:{module.name}" for module in modules if _references(module, collection, name)]
    users += [f"resource {resource.name}" for resource in resources if _references(resource, collection, name)]
    if users:
        raise ResourceInUseError(f"{collection.capitalize()} {name!r} is still referenced by {', '.join(users)}")


def _references(settings: Any, collection: str, name: str) -> bool:
    return any(ref.name == name for ref in references_in(settings, collection))


def check_unused_offered(integration: str, offered: list[Any], modules: list[ModuleSettings]) -> None:
    """Refuse to delete `integration` while a module references one of the resources it offers, by name."""
    names = {resource.name for resource in offered}
    users = [
        f"module {module.type}:{module.name}"
        for module in modules
        if any(ref.name in names for ref in references_in(module, "resource"))
    ]
    if users:
        raise ResourceInUseError(
            f"Integration {integration!r} is still used through its offered resources by {', '.join(users)}"
        )
