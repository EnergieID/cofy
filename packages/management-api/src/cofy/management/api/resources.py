from __future__ import annotations

from typing import TYPE_CHECKING, Annotated

from cofy.api import ResourceSettings, offered_resources
from cofy.modules.discovery import discover_all_types
from fastapi import Path

from ..auth.access import Subject
from ..domain.allowed import AllowedTypes
from ..domain.in_use import check_unused
from ..errors import ResourceNotFoundError
from ..persitance.integrations import IntegrationsPersistence
from ..persitance.modules import ModulesPersistence
from ..persitance.resources import ResourcesPersistence
from ..policies.policy import Policy, PolicyRouter

# Import every installed module/source/format type,
discover_all_types()
if TYPE_CHECKING:
    # The runtime union below isn't a static type; the base class is the stand-in.
    AnyResourceSettings = ResourceSettings
else:
    AnyResourceSettings = ResourceSettings.union_type()


class ResourcesRouter:
    """A community's resources at `path`: every one of them, or those of one *kind*."""

    def __init__(
        self,
        persistence: ResourcesPersistence,
        modules: ModulesPersistence,
        allowed: AllowedTypes,
        *,
        integrations: IntegrationsPersistence | None = None,
        kind: str | None = None,
        path: str = "resources",
        tag: str = "Resources",
    ):
        self.persistence = persistence
        self.allowed = allowed
        self.modules = modules
        self.integrations = integrations
        self.kind = kind
        self.router = PolicyRouter(
            subject=Subject.resources, prefix=f"/management/communities/{{slug}}/{path}", tags=[tag]
        )
        self._register_routes()

    def _register_routes(self) -> None:
        self.router.add_api_route("", self.all, methods=["GET"], rule=Policy.all, response_model_exclude_unset=True)
        self.router.add_api_route(
            "/{name}", self.get, methods=["GET"], rule=Policy.get, response_model_exclude_unset=True
        )
        self.router.add_api_route(
            "", self.create, methods=["POST"], rule=Policy.create, status_code=201, response_model_exclude_unset=True
        )
        self.router.add_api_route(
            "/{name}", self.put, methods=["PUT"], rule=Policy.put, response_model_exclude_unset=True
        )
        self.router.add_api_route("/{name}", self.delete, methods=["DELETE"], rule=Policy.delete, status_code=204)

    def all(
        self,
        slug: Annotated[str, Path(description="Community slug")],
    ) -> list[AnyResourceSettings]:
        return [resource for resource in self._all(slug) if self._of_kind(resource)]

    def get(self, slug: str, name: str) -> AnyResourceSettings:
        return self._get(slug, name)

    def create(self, slug: str, payload: AnyResourceSettings) -> AnyResourceSettings:
        self._check_kind(payload)
        self._refuse_offered(slug, payload.name)
        self.allowed.restrictions(slug).check(payload)
        return self.persistence.create(slug, payload)

    def put(self, slug: str, name: str, payload: AnyResourceSettings) -> AnyResourceSettings:
        if payload.name != name:
            raise ValueError(f"Resource name in body ({payload.name!r}) must match the URL path ({name!r})")
        self._get(slug, name)
        self._refuse_offered(slug, name)
        self._check_kind(payload)
        self.allowed.restrictions(slug).check(payload)
        return self.persistence.replace(slug, name, payload)

    def delete(self, slug: str, name: str) -> None:
        self._get(slug, name)
        self._refuse_offered(slug, name)
        check_unused("resource", name, self.modules.all(slug), self._all(slug))
        self.persistence.delete(slug, name)
        return None

    def _of_kind(self, resource: ResourceSettings) -> bool:
        return self.kind is None or resource.type == self.kind

    def _all(self, slug: str) -> list[ResourceSettings]:
        """The stored resources, plus the ones the community's integrations offer ready-made; a stored one wins."""
        stored = self.persistence.all(slug)
        offered = offered_resources(self.integrations.all(slug)) if self.integrations is not None else []
        names = {resource.name for resource in stored}
        return [*stored, *(resource for resource in offered if resource.name not in names)]

    def _offered(self, slug: str) -> list[ResourceSettings]:
        return offered_resources(self.integrations.all(slug)) if self.integrations is not None else []

    def _refuse_offered(self, slug: str, name: str) -> None:
        """An offered resource belongs to its integration; it can be read, but not stored over or removed."""
        stored = {resource.name for resource in self.persistence.all(slug)}
        if name not in stored and any(resource.name == name for resource in self._offered(slug)):
            raise ValueError(f"Resource {name!r} is offered by an integration and can't be changed or deleted")

    def _get(self, slug: str, name: str) -> ResourceSettings:
        for resource in self._all(slug):
            if resource.name == name:
                if not self._of_kind(resource):
                    break
                return resource
        raise ResourceNotFoundError(f"Resource {name!r} not found")

    def _check_kind(self, payload: ResourceSettings) -> None:
        if not self._of_kind(payload):
            raise ValueError(f"A {payload.type} resource doesn't belong here")
