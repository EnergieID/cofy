"""CRUD over a community's integrations, whose secrets are written encrypted and only ever reported by their id."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import TYPE_CHECKING, Annotated

from cofy.api import IntegrationSettings, ResourceSettings, Secret, materialize_templates, storing_secrets
from cofy.api.references import iter_models
from cofy.modules.discovery import discover_all_types
from fastapi import Depends, Path
from pydantic import BaseModel, Field

from ..auth.access import Subject
from ..domain.allowed import AllowedTypes
from ..domain.in_use import impact_of
from ..domain.requirements import provided_by_default, required_integrations
from ..errors import ResourceInUseError, ResourceNotFoundError
from ..persitance.integrations import IntegrationsPersistence
from ..persitance.modules import ModulesPersistence
from ..persitance.resources import ResourcesPersistence
from ..policies.policy import Policy, PolicyRouter

# Import every installed type, so the union below is complete.
discover_all_types()
if TYPE_CHECKING:
    # The runtime unions below aren't static types; the base classes are the stand-ins.
    AnyIntegrationSettings = IntegrationSettings
    AnyResourceSettings = ResourceSettings
else:
    AnyIntegrationSettings = IntegrationSettings.union_type()
    AnyResourceSettings = ResourceSettings.union_type()


class TemplateSelection(BaseModel):
    """The templates of an integration's type to add as resources."""

    templates: list[str] | None = Field(
        None, description="The templates to add, by name; every one of them when omitted."
    )


class IntegrationsRouter:
    """A community's integrations. A secret is reported by its id, which keeps it in a write; a value replaces it."""

    def __init__(
        self,
        persistence: IntegrationsPersistence,
        modules: ModulesPersistence,
        resources: ResourcesPersistence,
        allowed: AllowedTypes,
        encryption_key: str,
    ):
        self.persistence = persistence
        self.modules = modules
        self.resources = resources
        self.allowed = allowed
        self.encryption_key = encryption_key
        self.router = PolicyRouter(
            subject=Subject.integrations, prefix="/management/communities/{slug}/integrations", tags=["Integrations"]
        )
        self.router.add_api_route("", self.all, methods=["GET"], rule=Policy.all, response_model_exclude_unset=True)
        self.router.add_api_route(
            "/{name}", self.get, methods=["GET"], rule=Policy.get, response_model_exclude_unset=True
        )
        storing = [Depends(self.storing)]
        self.router.add_api_route(
            "",
            self.create,
            methods=["POST"],
            rule=Policy.create,
            status_code=201,
            response_model_exclude_unset=True,
            dependencies=storing,
        )
        self.router.add_api_route(
            "/{name}",
            self.put,
            methods=["PUT"],
            rule=Policy.put,
            response_model_exclude_unset=True,
            dependencies=storing,
        )
        self.router.add_api_route("/{name}", self.delete, methods=["DELETE"], rule=Policy.delete, status_code=204)
        self.router.add_api_route(
            "/{name}/resources",
            self.add_resources,
            methods=["POST"],
            rule=Policy.create,
            status_code=201,
            response_model_exclude_unset=True,
        )

    def all(self, slug: Annotated[str, Path(description="Community slug")]) -> list[AnyIntegrationSettings]:
        return self.persistence.all(slug)

    def get(self, slug: str, name: str) -> AnyIntegrationSettings:
        return self.persistence.get(slug, name)

    def create(self, slug: str, payload: AnyIntegrationSettings) -> AnyIntegrationSettings:
        self.allowed.restrictions(slug).check(payload)
        created = self.persistence.create(slug, payload)
        self._provide_required(slug, type(payload))
        return created

    def put(self, slug: str, name: str, payload: AnyIntegrationSettings) -> AnyIntegrationSettings:
        if payload.name != name:
            raise ValueError(f"Integration name in body ({payload.name!r}) must match the URL path ({name!r})")
        self.allowed.restrictions(slug).check(payload)
        stored = self.persistence.get(slug, name)
        if stored.type != payload.type:
            raise ValueError(f"Integration {name!r} is {stored.type!r}; its type can't change")
        replaced = self.persistence.replace(slug, name, payload)
        self._provide_required(slug, type(payload))
        return replaced

    def _provide_required(self, slug: str, settings: type[IntegrationSettings]) -> None:
        """Create the integrations *settings* references that need no configuration and are missing.

        One the community may not use is left out, and one that needs configuration of its own is left to the
        person configuring the community - the catalog still leaves its types out for them to add it by hand.
        """
        restrictions = self.allowed.restrictions(slug)
        disallowed = {type_.name for type_ in restrictions.disallowed if type_.group == "integration"}
        stored = self.persistence.all(slug)
        present = {integration.type for integration in stored}
        for type_name in required_integrations(settings) - present - disallowed:
            if not provided_by_default(type_name):
                continue
            # Created under its type's name, which a stored integration of another type may already hold.
            conflict = next((integration for integration in stored if integration.name == type_name), None)
            if conflict is not None:
                raise ValueError(
                    f"An integration of type {type_name!r} is created automatically for "
                    f"{settings.model_fields['type'].default!r}, but that name is taken by an integration of type "
                    f"{conflict.type!r}; rename that one first"
                )
            self.persistence.create(slug, IntegrationSettings.registry()[type_name]())

    async def storing(self, slug: str, name: str | None = None) -> AsyncIterator[None]:
        """While the body is validated, store its secrets: values encrypted, and ids taken for the integration's own."""
        try:
            stored = self.persistence.get(slug, name) if name is not None else None
        except ResourceNotFoundError:
            stored = None
        with storing_secrets(self.encryption_key, [m for m in iter_models(stored) if isinstance(m, Secret)]):
            yield

    def add_resources(self, slug: str, name: str, payload: TemplateSelection) -> list[AnyResourceSettings]:
        """Add the resources the integration's type provides as templates, stored as real resources."""
        integration = self.persistence.get(slug, name)
        created = materialize_templates(
            integration, payload.templates, self.resources.all(slug), self.persistence.all(slug)
        )
        restrictions = self.allowed.restrictions(slug)
        for resource in created:
            restrictions.check(resource)
            self.resources.create(slug, resource)
        return created

    def delete(self, slug: str, name: str, cascade: bool = False) -> None:
        stored = self.persistence.get(slug, name)
        modules = self.modules.all(slug)
        resources = self.resources.all(slug)
        impacted_modules, impacted_resources = impact_of(name, modules, resources)
        if impacted_modules or impacted_resources:
            if not cascade:
                users = [f"module {module.type}:{module.name}" for module in impacted_modules]
                users += [f"resource {resource.name}" for resource in impacted_resources]
                raise ResourceInUseError(
                    f"Integration {name!r} is still used by {', '.join(users)}; pass cascade=true to delete it with them"
                )
            for module in impacted_modules:
                self.modules.delete(slug, module.type, module.name)
            for resource in impacted_resources:
                self.resources.delete(slug, resource.name)
        for integration in self.persistence.all(slug):
            if (
                integration.name != name
                and stored.type in required_integrations(type(integration))
                and provided_by_default(stored.type)
            ):
                raise ValueError(
                    f"Integration {name!r} provides what {integration.name!r} references and is created "
                    f"automatically while it exists; delete {integration.name!r} first"
                )
        self.persistence.delete(slug, name)
