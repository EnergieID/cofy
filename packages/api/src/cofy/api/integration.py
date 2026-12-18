"""Integrations: connections to outside systems, configured once, and what they offer to configure on top of them.

What an integration offers - types of source, kinds of community data - is whatever has an `integration` field
typed `IntegrationRef[<its settings>]`.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, ClassVar, Generic, Literal, TypeVar

from pydantic import BaseModel, Field, GetJsonSchemaHandler, model_validator
from pydantic_core import core_schema

from .from_settings_mixin import BaseSettingsModel, FromSettingsMixin
from .references import Items, NamedRef, _a
from .resource import ResourceSettings
from .secret import NAME_PATTERN


class Output(BaseModel):
    """A module an integration offers ready-made: switched on, it is created with this source, nothing else to set.

    The source's `type` names a source reading from the integration; the rest of it holds what differs from the
    defaults its type gives it.
    """

    name: str = Field(
        description="What the output is called, and the name of the module serving it.",
        pattern=NAME_PATTERN,
    )
    module: str = Field(description="The type of module serving the source.")
    source: dict[str, Any] = Field(description="The source's settings, on top of the defaults its type gives them.")
    description: str | None = Field(
        None, description="What the output is, shown beside its switch. Defaults to the source type's own."
    )


_outputs: dict[str, tuple[Output, ...]] = {}


def register_outputs(integration: str, outputs: Sequence[Output]) -> None:
    """Declare the ready-made modules the type of *integration* offers, by integration type.

    Called where the integration's sources are defined, so installing them is what offers the outputs.
    """
    _outputs[integration] = tuple(outputs)


def outputs_of(integration: str) -> tuple[Output, ...]:
    """The ready-made modules the type of *integration* offers."""
    return _outputs.get(integration, ())


def offered_resources(integrations: Sequence[Any]) -> list[Any]:
    """The resources the integrations offer ready-made, as resource settings: one per output of each integration's
    type, holding the output's source and referred to that integration, so modules can reference it instead of
    configuring the source themselves. A stored resource of the same name wins."""
    offered = []
    for integration in integrations:
        for output in outputs_of(integration.type):
            kind = _kind_holding(output.source.get("type"))
            if kind is None:
                continue
            settings = ResourceSettings.registry()[kind]
            value = {**output.source, "integration": {"type": "integration", "name": integration.name}}
            offered.append(settings.model_validate({"type": kind, "name": output.name, "value": value}))
    return offered


def _kind_holding(type_name: Any) -> str | None:
    """The kind of resource holding a value of *type_name*, across every kind of resource."""
    if not isinstance(type_name, str):
        return None
    for kind, settings in ResourceSettings.registry().items():
        if type_name in settings.held_types():
            return kind
    return None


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
