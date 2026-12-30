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


def impact_of(
    integration: str, modules: list[ModuleSettings], resources: list[Any]
) -> tuple[list[ModuleSettings], list[Any]]:
    """The modules and resources that deleting `integration` would leave dangling, transitively: what references
    it, what references those, and so on. Modules are leaves - nothing references them."""
    impacted_modules: list[ModuleSettings] = []
    impacted_resources: list[Any] = []
    resource_names: set[str] = set()
    changed = True
    while changed:
        changed = False
        for module in modules:
            if module in impacted_modules:
                continue
            if any(ref.name == integration for ref in references_in(module, "integration")) or any(
                ref.name in resource_names for ref in references_in(module, "resource")
            ):
                impacted_modules.append(module)
                changed = True
        for resource in resources:
            if resource.name in resource_names:
                continue
            if any(ref.name == integration for ref in references_in(resource, "integration")) or any(
                ref.name in resource_names for ref in references_in(resource, "resource")
            ):
                impacted_resources.append(resource)
                resource_names.add(resource.name)
                changed = True
    return impacted_modules, impacted_resources
