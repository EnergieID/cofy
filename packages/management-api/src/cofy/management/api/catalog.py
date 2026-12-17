"""What a community may configure of one family - module types or resource kinds - with their JSON Schemas.

A catalog is the frontend's entry point for building any module or resource UI. Its schemas leave out the types the
community may not use, as the routers storing modules and resources check writes against the same restrictions. They
are generated here rather than leaving clients to mine `/openapi.json`, because `mode="validation"` names the one
schema that governs writes and keeps every `$ref` local to the schema it appears in.
"""

from __future__ import annotations

from typing import Annotated, Any

from cofy.api import (
    BaseSettingsModel,
    IntegrationSettings,
    ResourceSettings,
    SelectContext,
    inject_options,
    integration_of,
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


class CatalogEntry(BaseModel):
    """A module type or resource kind a community may configure."""

    model_config = ConfigDict(populate_by_name=True)

    type: str = Field(description="Machine name, and the discriminator value in a payload of this type.")
    description: str = Field(description="What the type is for.")
    offers: list[Offer] | None = Field(
        None, description="For a type of integration, what it offers to configure on top of it."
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
                schema=inject_options(restrictions.schema(settings), select_context),
            )
            for name, settings in restrictions.catalog(self.family).items()
        ]
