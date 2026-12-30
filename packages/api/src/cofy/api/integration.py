"""Integrations: connections to outside systems, configured once, and what they offer to configure on top of them.

What an integration offers - types of source, kinds of community data - is whatever has an `integration` field
typed `IntegrationRef[<its settings>]`. What it provides ready-made - resources its type declares as templates -
is added on its page and stored as real resources of the community.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, ClassVar, Generic, Literal, TypeVar

from pydantic import BaseModel, Field, GetJsonSchemaHandler, ValidationError, model_validator
from pydantic_core import core_schema

from .from_settings_mixin import BaseSettingsModel, FromSettingsMixin
from .references import Items, NamedRef, _a, references_in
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
) -> list[ResourceSettings]:
    """The resources to store when templates of *integration* are added: *names*, or all of them when None.

    A template's value is validated as its resource kind's settings first, so structural errors surface with
    pydantic's locations; reference names are still unscoped there, which validation accepts. The references
    are then scoped over the validated model, where the existing model walk finds them: integration refs point
    at the instance (injected where the value's type reads from it, and declared nowhere else), and refs to
    sibling templates - declared in the template's `reads`, materialized first when missing - take their
    scoped names. A requested template whose scoped name is taken is refused; *None* for *names* skips the
    ones already there. References to anything else must resolve against *resources*, or a ValueError is raised.
    """
    available = {template.name: template for template in templates_of(integration.type)}
    taken = {resource.name for resource in resources}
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
        settings = ResourceSettings.registry().get(template.type)
        if settings is None:
            raise ValueError(
                f"Integration {integration.type!r} provides template {template.name!r} of unknown resource kind "
                f"{template.type!r}"
            )
        value = dict(template.value)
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
                value["integration"] = {"type": "integration", "name": integration.name}
        data: dict[str, Any] = {"type": template.type, "name": name, "value": value}
        if template.description is not None:
            data["description"] = template.description
        resource = settings.model_validate(data)
        for ref in references_in(resource.value, "integration"):
            if ref.name != integration.name:
                raise ValueError(
                    f"Template {template.name!r} declares a reference to integration {ref.name!r}; "
                    "a template's integration reference is injected, not declared"
                )
        for ref in references_in(resource.value):
            if ref.name in available:
                if ref.name not in template.reads:
                    raise ValueError(
                        f"Template {template.name!r} references the sibling template {ref.name!r} "
                        "without declaring it in `reads`"
                    )
                ref.name = scoped(ref.name)
        for ref in references_in(resource.value):
            if ref.name not in taken:
                raise ValueError(
                    f"Template {template.name!r} references resource {ref.name!r}, which doesn't exist; add it first"
                )
        created.append(resource)
        taken.add(name)

    requested = list(available) if names is None else list(names)
    for name in requested:
        if name not in available:
            raise ValueError(f"Integration {integration.type!r} provides no template {name!r}")
        if names is None and scoped(name) in taken:
            continue  # adding all skips what is already there
        add(available[name])
    return created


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

    requires: ClassVar[Requirements] = ()
    """The integration types this type's settings reference, created automatically while they are missing and
    need no configuration of their own."""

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

    _settings: ClassVar[type[IntegrationSettings]]

    resource_templates: ClassVar[tuple[ResourceTemplate, ...]] = ()
    """The resources this integration type provides, as prefilled settings, in declaration order."""

    @classmethod
    def add_resource_templates(cls, *templates: ResourceTemplate) -> None:
        """Extend what this type provides - called from packages owning source types its own package doesn't know."""
        cls.resource_templates = (*cls.resource_templates, *templates)

    @classmethod
    def type_name(cls) -> str:
        """The type tag this integration's settings are registered under."""
        return cls._settings.model_fields["type"].default

    @classmethod
    def default_settings(cls) -> IntegrationSettings | None:
        """The settings to create this integration with out of the box, or None when it needs configuration."""
        try:
            return cls._settings()
        except ValidationError:
            return None

    async def check(self) -> bool:
        """Whether the outside system was checked: raise a `SourceError` when it can't be used with these settings, and
        return False when there is nothing to check."""
        return False


Requirements = tuple[type[Integration], ...]
"""The annotation for a settings class's `requires`. An alias, not the inline `tuple[type[Integration], ...]`: a
settings class's own `type` field shadows the builtin `type` where pydantic evaluates the annotation, which breaks
the inline form in a subclass. The alias resolves from the module's globals, where `type` is the builtin."""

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
