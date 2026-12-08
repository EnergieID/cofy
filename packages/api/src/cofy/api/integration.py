"""Integrations: connections to outside systems, configured once, and what they offer to configure on top of them.

What an integration offers - types of source, kinds of community data - is whatever has an `integration` field
typed `IntegrationRef[<its settings>]`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar, Generic, Literal, TypeVar

from pydantic import Field, GetJsonSchemaHandler, model_validator
from pydantic_core import core_schema
from starlette.types import ASGIApp

from .from_settings_mixin import BaseSettingsModel, FromSettingsMixin
from .references import Items, NamedRef, _a
from .secret import NAME_PATTERN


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
        """What a reference to this integration stands for: the integration, built, under this settings' name."""
        integration = self.convert()
        integration.name = self.name
        return integration


if TYPE_CHECKING:
    # Published at runtime by finalize(); the base class is the static stand-in.
    AnyIntegrationSettings = IntegrationSettings


class Integration(FromSettingsMixin, settings=IntegrationSettings, abstract=True):
    """A connection to an outside system, with what everything reading from it shares, such as its credentials."""

    name: str = ""
    """The name this integration is configured under; set when it is resolved from settings."""

    async def check(self) -> bool:
        """Whether the outside system was checked: raise a `SourceError` when it can't be used with these settings, and
        return False when there is nothing to check."""
        return False

    async def start(self) -> None:
        """Open what this integration holds for its lifetime, such as a client or a pool, before anything uses it."""
        return None

    async def stop(self) -> None:
        """Release what start() opened; safe to run when it never started."""
        return None

    def routes(self) -> ASGIApp | None:
        """The app to mount on the community API at `/ingest/<name>`, for what this integration receives, such as
        pushed data; None when it adds no routes.

        A mounted app does not run the API's auth: whatever it receives is this integration's to admit, so it must
        check credentials itself.
        """
        return None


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
