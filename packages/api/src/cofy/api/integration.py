"""Integrations: connections to outside systems, configured once, and what they offer to configure on top of them.

What an integration offers - types of source, kinds of community data - is whatever has an `integration` field
typed `IntegrationRef[<its settings>]`. What it provides ready-made - resources its type declares as templates -
is added on its page and stored as real resources of the community.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Any, ClassVar, Generic, Literal, TypeVar

from pydantic import BaseModel, Field, GetJsonSchemaHandler, model_validator
from pydantic_core import core_schema

from .from_settings_mixin import BaseSettingsModel, FromSettingsMixin
from .references import Items, NamedRef, _a
from .resource import ResourceSettings, held_settings
from .secret import NAME_PATTERN


class ResourceTemplate(BaseModel):
    """A resource an integration type provides, as prefilled settings.

    Added on the integration's page, it is stored as a real resource of the community, which can then be changed
    like any other. References in its value are scoped to the integration instance on addition.
    """

    type: str = Field(description="The kind of resource, such as `source`.")
    name: str = Field(
        pattern=NAME_PATTERN, description="What the resource is called, before scoping to the integration instance."
    )
    value: dict[str, Any] = Field(description="The resource's value, as prefilled settings.")
    description: str | None = Field(None, description="What the resource is, shown where it is offered.")
    reads: tuple[str, ...] = Field(
        (), description="The sibling templates this one references, materialized first when they are missing."
    )


def templates_of(integration: str) -> tuple[ResourceTemplate, ...]:
    """The resources the type of *integration* provides, in declaration order."""
    settings = IntegrationSettings.registry().get(integration)
    model = getattr(settings, "_model", None) if settings is not None else None
    return getattr(model, "resource_templates", ())


def materialize_templates(
    integration: IntegrationSettings,
    names: Sequence[str] | None,
    resources: Sequence[ResourceSettings],
    integrations: Sequence[IntegrationSettings] = (),
) -> list[ResourceSettings]:
    """The resources to store when templates of *integration* are added: *names*, or all of them when None.

    References in a template's value are scoped to the instance - its `integration` ref, and refs to the sibling
    templates declared in its `reads`, which are materialized first when missing and referenced when they exist. A
    requested template whose scoped name is taken is refused; *None* for *names* skips the ones already there.
    References to anything else must resolve against *resources* and *integrations*, or a ValueError is raised.
    """
    available = {template.name: template for template in templates_of(integration.type)}
    taken = {resource.name for resource in resources}
    integration_names = {item.name for item in integrations} | {integration.name}
    created: list[ResourceSettings] = []

    def scoped(name: str) -> str:
        # Always prefixed with the integration's name, so two instances of one type never collide.
        return f"{integration.name}-{name}"

    def add(template: ResourceTemplate) -> None:
        name = scoped(template.name)
        if name in taken:
            raise ValueError(f"Resource {name!r} already exists; delete it first or rename it")
        for dependency in template.reads:
            if dependency not in available:
                raise ValueError(
                    f"Template {template.name!r} declares reading from {dependency!r}, "
                    f"which integration {integration.type!r} provides no template of"
                )
            if scoped(dependency) not in taken:
                add(available[dependency])
        value = _scope_value(template.value, integration, available, scoped, template)
        settings = ResourceSettings.registry().get(template.type)
        if settings is None:
            raise ValueError(
                f"Integration {integration.type!r} provides template {template.name!r} of unknown resource kind "
                f"{template.type!r}"
            )
        held = held_settings(settings, value.get("type"))
        if held is not None:
            reads_from = integration_of(held)
            if reads_from is not None and reads_from != integration.type:
                raise ValueError(
                    f"Template {template.name!r} of integration {integration.type!r} holds {value.get('type')!r}, "
                    f"which reads from integration {reads_from!r}"
                )
            if reads_from == integration.type and "integration" not in value:
                # A value whose type reads from this integration refers to it by default; scoped to the instance.
                value = {**value, "integration": {"type": "integration", "name": integration.name}}
        _check_refs(value, template, taken, integration_names)
        data: dict[str, Any] = {"type": template.type, "name": name, "value": value}
        if template.description is not None:
            data["description"] = template.description
        created.append(settings.model_validate(data))
        taken.add(name)

    requested = list(available) if names is None else list(names)
    for name in requested:
        if name not in available:
            raise ValueError(f"Integration {integration.type!r} provides no template {name!r}")
        if names is None and scoped(name) in taken:
            continue  # adding all skips what is already there
        add(available[name])
    return created


def _scope_value(
    value: Any,
    integration: IntegrationSettings,
    available: dict[str, ResourceTemplate],
    scoped: Callable[[str], str],
    template: ResourceTemplate,
) -> Any:
    """*value* with its references scoped to the instance: integration refs to it, sibling template refs to their
    scoped names. A ref to a sibling template must be declared in the template's `reads`."""
    if isinstance(value, dict):
        if value.get("type") == "integration":
            return {**value, "name": integration.name}
        if value.get("type") == "resource" and isinstance(value.get("name"), str):
            name = value["name"]
            if name in available:
                if name not in template.reads:
                    raise ValueError(
                        f"Template {template.name!r} references the sibling template {name!r} "
                        "without declaring it in `reads`"
                    )
                return {**value, "name": scoped(name)}
            return value
        return {key: _scope_value(item, integration, available, scoped, template) for key, item in value.items()}
    if isinstance(value, list):
        return [_scope_value(item, integration, available, scoped, template) for item in value]
    return value


def _check_refs(
    value: Any,
    template: ResourceTemplate,
    taken: set[str],
    integration_names: set[str],
) -> None:
    """Refuse a materialized value whose references resolve to nothing that exists or is being created."""
    missing = _missing_refs(value, taken, integration_names)
    if missing:
        raise ValueError(
            f"Template {template.name!r} references {', '.join(missing)}, which doesn't exist; add it first"
        )


def _missing_refs(value: Any, taken: set[str], integration_names: set[str]) -> list[str]:
    missing: list[str] = []
    if isinstance(value, dict):
        kind, name = value.get("type"), value.get("name")
        if kind == "resource" and isinstance(name, str) and name not in taken:
            missing.append(f"resource {name!r}")
        elif kind == "integration" and isinstance(name, str) and name not in integration_names:
            missing.append(f"integration {name!r}")
        for item in value.values():
            missing.extend(_missing_refs(item, taken, integration_names))
    elif isinstance(value, list):
        for item in value:
            missing.extend(_missing_refs(item, taken, integration_names))
    return missing


class IntegrationSettings(BaseSettingsModel):
    type: Literal["integration"] = "integration"
    name: str = Field(
        "",
        pattern=NAME_PATTERN,
        description="The name what reads from it refers to it by; when empty, its type. Only needed for a second "
        "integration of the same type.",
        # What is left empty is named after its type before the pattern is checked, so what is published - which the
        # console validates what it holds against - accepts an empty name, where the pattern alone wouldn't.
        json_schema_extra={"x-advanced": True, "pattern": rf"({NAME_PATTERN})|^$"},
    )
    description: str | None = Field(
        None,
        description="What this integration is, shown when picking it elsewhere. Only needed beside a second integration "
        "of the same type.",
        json_schema_extra={"x-advanced": True},
    )

    _not_converted: ClassVar[frozenset[str]] = frozenset({"type", "name", "description"})

    @model_validator(mode="before")
    @classmethod
    def _name_after_type(cls, data: Any) -> Any:
        if isinstance(data, dict) and not data.get("name"):
            return {**data, "name": data.get("type") or cls.model_fields["type"].default}
        return data

    def resolve(self) -> Any:
        """What a reference to this integration stands for: the integration, built."""
        return self.convert()


if TYPE_CHECKING:
    # Published at runtime by finalize(); the base class is the static stand-in.
    AnyIntegrationSettings = IntegrationSettings


class Integration(FromSettingsMixin, settings=IntegrationSettings, abstract=True):
    """A connection to an outside system, with what everything reading from it shares, such as its credentials."""

    resource_templates: ClassVar[tuple[ResourceTemplate, ...]] = ()
    """The resources this integration type provides, as prefilled settings, in declaration order."""

    requires: ClassVar[frozenset[str]] = frozenset()
    """The types of integration this type's settings reference, provided automatically while they are missing."""

    @classmethod
    def add_resource_templates(cls, *templates: ResourceTemplate) -> None:
        """Extend what this type provides - called from packages owning source types its own package doesn't know."""
        cls.resource_templates = (*cls.resource_templates, *templates)

    async def check(self) -> bool:
        """Whether the outside system was checked: raise a `SourceError` when it can't be used with these settings, and
        return False when there is nothing to check."""
        return False


S = TypeVar("S", bound=IntegrationSettings)


class IntegrationRef(NamedRef, Generic[S]):
    """A reference to one of a configuration's integrations: by name, or, left empty, the one named after its type.

    Typed `IntegrationRef[<settings>]`, it takes an integration of the type *settings* configure, which makes what holds
    it part of what that integration offers.
    """

    type: Literal["integration"] = "integration"
    name: str = Field("", description="The name of the integration; when empty, the one named after its type.")

    @classmethod
    def integration_type(cls) -> str | None:
        """The type of integration it takes, or None when it isn't typed."""
        args = cls.__pydantic_generic_metadata__["args"]
        return args[0].model_fields["type"].default if args else None

    @model_validator(mode="before")
    @classmethod
    def _name_after_type(cls, data: Any) -> Any:
        if isinstance(data, dict) and not data.get("name"):
            if (integration_type := cls.integration_type()) is None:
                raise ValueError("A reference to an integration needs a name where it doesn't take one type")
            return {**data, "name": integration_type}
        return data

    def check(self, items: Items) -> None:
        expected = type(self).integration_type()
        integration = items["integration"][self.name]
        if expected is not None and integration.type != expected:
            raise ValueError(f"Integration {self.name!r} is {_a(integration.type)}, where {_a(expected)} is expected")

    @classmethod
    def __get_pydantic_json_schema__(cls, schema: core_schema.CoreSchema, handler: GetJsonSchemaHandler) -> Any:
        json_schema = handler(schema)
        if (integration_type := cls.integration_type()) is not None:
            handler.resolve_ref_schema(json_schema)["x-integration"] = {"type": integration_type}
        return json_schema


def integration_field(description: str) -> Any:
    """The default of an `integration` field: the integration named after its type."""
    return Field(default_factory=dict, validate_default=True, description=description)


def integration_of(settings: type[BaseSettingsModel]) -> str | None:
    """The type of integration *settings* read from through their `integration` field, or None."""
    field = settings.model_fields.get("integration")
    annotation = field.annotation if field is not None else None
    if isinstance(annotation, type) and issubclass(annotation, IntegrationRef):
        return annotation.integration_type()
    return None
