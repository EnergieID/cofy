"""What a community may configure of one family - module types or resource kinds - with their JSON Schemas.

A catalog is the frontend's entry point for building any module or resource UI. Its schemas leave out the types the
community may not use, as the routers storing modules and resources check writes against the same restrictions. They
are generated here rather than leaving clients to mine `/openapi.json`, because `mode="validation"` names the one
schema that governs writes and keeps every `$ref` local to the schema it appears in.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated, Any, get_args

from cofy.api import (
    BaseSettingsModel,
    IntegrationSettings,
    ModuleSettings,
    OutputGroup,
    ResourceSettings,
    SelectContext,
    inject_options,
    integration_of,
    outputs_of,
    resources_of,
)
from fastapi import Path
from pydantic import BaseModel, ConfigDict, Field

from ..auth.access import Subject
from ..domain.allowed import AllowedTypes, describe
from ..persitance.integrations import IntegrationsPersistence
from ..persitance.resources import ResourcesPersistence
from ..policies.policy import Policy, PolicyRouter


class Offer(BaseModel):
    """A kind of resource an integration offers, or one type of what a kind holds - each type of source, say."""

    kind: str = Field(description="The kind of resource.")
    type: str | None = Field(None, description="The type it holds, for a kind holding several.")


def offers(integration: str) -> list[Offer]:
    """What the type of *integration* offers: whatever reads from it, by kind of resource and type held."""
    found = []
    for kind, settings in sorted(ResourceSettings.registry().items()):
        if integration_of(settings) == integration:
            found.append(Offer(kind=kind))
        found += [
            Offer(kind=kind, type=name)
            for name, held in sorted(settings.held_types().items())
            if name != kind
            and isinstance(held, type)
            and issubclass(held, BaseSettingsModel)
            and integration_of(held) == integration
        ]
    return found


class CatalogOutput(BaseModel):
    """A ready-made module an integration type offers: the module to create, and the source to serve in it."""

    name: str = Field(description="What the output is called, and the name of the module serving it.")
    module: str = Field(description="The type of module serving the source.")
    source: dict[str, Any] = Field(description="The source's settings, on top of the defaults its type gives them.")
    description: str = Field(description="What the output is, shown beside its switch.")
    integration: str | None = Field(
        None, description="The type of integration the source reads from, when it has an `integration` field."
    )
    group: OutputGroup | None = Field(
        None, description="The group this output is a variant of, shown under the group's name and description."
    )


def integration_outputs(integration: str) -> list[CatalogOutput]:
    """The ready-made modules the type of *integration* offers, checked against the types registered.

    A misdeclared output is a configuration error, so it is reported rather than served.
    """
    modules = ModuleSettings.registry()
    found = []
    for output in outputs_of(integration):
        if output.module not in modules:
            raise ValueError(
                f"Integration {integration!r} offers output {output.name!r} served by unknown module type {output.module!r}"
            )
        source_type = output.source.get("type")
        settings = _held_settings(source_type)
        if settings is None:
            raise ValueError(
                f"Integration {integration!r} offers output {output.name!r} with unknown source type {source_type!r}"
            )
        if integration_of(settings) != integration:
            raise ValueError(
                f"Integration {integration!r} offers output {output.name!r} whose source {source_type!r} reads from another integration"
            )
        served = _served_by(modules[output.module], settings)
        if not served:
            raise ValueError(
                f"Module type {output.module!r} does not serve source {source_type!r}, offered as output {output.name!r} of integration {integration!r}"
            )
        offered = {resource.name for resource in resources_of(integration)}
        for ref in _refs_in(output.source):
            if ref not in offered:
                raise ValueError(
                    f"Integration {integration!r} offers output {output.name!r} referencing resource {ref!r}, which it doesn't offer"
                )
        found.append(
            CatalogOutput(
                name=output.name,
                module=output.module,
                source=output.source,
                description=output.description or describe(settings),
                integration=integration,
                group=output.group,
            )
        )
    return found


def _refs_in(value: Any) -> Iterator[str]:
    """Every resource reference's name in *value*, at any depth."""
    if isinstance(value, dict):
        if value.get("type") == "resource" and isinstance(value.get("name"), str):
            yield value["name"]
        for item in value.values():
            yield from _refs_in(item)
    elif isinstance(value, list):
        for item in value:
            yield from _refs_in(item)


def _held_settings(type_name: Any) -> type[BaseSettingsModel] | None:
    """The settings class of the resource value of *type_name*, across every kind of resource."""
    if not isinstance(type_name, str):
        return None
    for settings in ResourceSettings.registry().values():
        held = settings.held_types()
        if type_name in held and isinstance(held[type_name], type):
            return held[type_name]
    return None


def _served_by(module_settings: type[BaseSettingsModel], source_settings: type[BaseSettingsModel]) -> bool:
    """Whether the module's `source` field accepts *source_settings*."""
    field = module_settings.model_fields.get("source")
    if field is None:
        return False
    annotation = field.annotation
    # Annotated[union, ...metadata] keeps its union as the first arg; a bare union is its own members.
    union = get_args(annotation)[0] if hasattr(annotation, "__metadata__") else annotation
    members = get_args(union) or (union,)  # a single member isn't wrapped in a union
    return source_settings in members


class CatalogEntry(BaseModel):
    """A module type or resource kind a community may configure."""

    model_config = ConfigDict(populate_by_name=True)

    type: str = Field(description="Machine name, and the discriminator value in a payload of this type.")
    description: str = Field(description="What the type is for.")
    offers: list[Offer] | None = Field(
        None, description="For a type of integration, what it offers to configure on top of it."
    )
    outputs: list[CatalogOutput] | None = Field(
        None, description="For a type of integration, the ready-made modules it offers, to switch on and off."
    )
    json_schema: dict[str, Any] = Field(
        alias="schema",
        description="Self-contained JSON Schema for a full payload of this type, as the community may configure it.",
    )


class CatalogRouter:
    """The catalog of *family*, at `catalog/{path}` of each community, seen by whoever may see what it configures.

    What reads from an integration is only in it while the community has an integration of that type.
    """

    def __init__(
        self,
        allowed: AllowedTypes,
        integrations: IntegrationsPersistence,
        resources: ResourcesPersistence,
        family: type[BaseSettingsModel],
        *,
        subject: Subject,
        path: str,
        tag: str,
    ):
        self.allowed = allowed
        self.integrations = integrations
        self.resources = resources
        self.family = family
        self.router = PolicyRouter(subject=subject, prefix="/management/communities/{slug}/catalog", tags=[tag])
        self.router.add_api_route(
            f"/{path}", self.all, methods=["GET"], rule=Policy.all, response_model_exclude_none=True
        )

    def all(self, slug: Annotated[str, Path(description="Community slug")]) -> list[CatalogEntry]:
        """List what this community may configure, with the select options its own configuration offers."""
        active = frozenset(integration.type for integration in self.integrations.all(slug))
        restrictions = self.allowed.restrictions(slug, active)
        select_context = SelectContext(
            slug=slug, resources=self.resources.all(slug), integrations=self.integrations.all(slug)
        )
        return [
            CatalogEntry(
                type=name,
                description=describe(settings),
                offers=offers(name) if self.family is IntegrationSettings else None,
                outputs=integration_outputs(name) if self.family is IntegrationSettings else None,
                schema=inject_options(restrictions.schema(settings), select_context),
            )
            for name, settings in restrictions.catalog(self.family).items()
        ]
