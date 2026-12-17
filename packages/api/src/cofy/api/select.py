"""String fields whose valid values a provider supplies at runtime, as options when schemas are built.

A `Select` annotation marks the field: its schema carries `format: "select"` and `x-select: <provider key>`. Where a
schema is built for one community, `inject_options` asks the provider registered under that key for the community's
options and adds them to the node as `x-options` (value and label each) and `enum`. Providers register with
`option_provider`, at import, like the types themselves.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, Field, GetJsonSchemaHandler

from .integration import IntegrationSettings
from .resource import ResourceSettings


class Option(BaseModel):
    """One selectable value, with the label shown for it."""

    value: str = Field(description="What is stored when this option is chosen.")
    label: str = Field(description="What is shown for it.")


@dataclass(frozen=True)
class SelectContext:
    """What a provider of select options may read: one community's stored configuration."""

    slug: str
    resources: Sequence[ResourceSettings] = ()
    integrations: Sequence[IntegrationSettings] = ()


@dataclass(frozen=True)
class Select:
    """Annotates a string field whose options the provider registered under `provider` supplies."""

    provider: str

    def __get_pydantic_json_schema__(self, schema: Any, handler: GetJsonSchemaHandler) -> Any:
        json_schema = handler(schema)
        json_schema["format"] = "select"
        json_schema["x-select"] = self.provider
        return json_schema


_providers: dict[str, Callable[[SelectContext], Sequence[Option]]] = {}


def option_provider(
    key: str,
) -> Callable[[Callable[[SelectContext], Sequence[Option]]], Callable[[SelectContext], Sequence[Option]]]:
    """Register the provider of the select options *key*: called with the context of the community whose schemas are
    being built, it returns the options to offer."""

    def register(provider: Callable[[SelectContext], Sequence[Option]]) -> Callable[[SelectContext], Sequence[Option]]:
        _providers[key] = provider
        return provider

    return register


def options_for(key: str, context: SelectContext) -> list[Option]:
    """The options the provider registered under *key* offers for *context*."""
    provider = _providers.get(key)
    if provider is None:
        raise KeyError(f"No select options provider is registered under {key!r}")
    return list(provider(context))


def inject_options(schema: dict[str, Any], context: SelectContext) -> dict[str, Any]:
    """Add every node of *schema* marked with `x-select` its provider's options, in place, as `x-options` and `enum`."""
    for node in _nodes(schema):
        key = node.get("x-select")
        if isinstance(key, str):
            options = options_for(key, context)
            node["x-options"] = [option.model_dump() for option in options]
            node["enum"] = [option.value for option in options]
    return schema


def _nodes(value: Any) -> Iterator[dict[str, Any]]:
    """Every schema node in *value*, at any depth - `propertyNames` and `$defs` included."""
    if isinstance(value, dict):
        yield value
        for item in value.values():
            yield from _nodes(item)
    elif isinstance(value, list):
        for item in value:
            yield from _nodes(item)
