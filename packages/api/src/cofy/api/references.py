"""References to the named resources and integrations of a configuration, and how they are checked and resolved."""

from __future__ import annotations

from collections.abc import Generator, Iterator, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, Field, GetCoreSchemaHandler, GetJsonSchemaHandler, PrivateAttr
from pydantic_core import core_schema

from .from_settings_mixin import BaseSettingsModel


class NamedRef(BaseSettingsModel):
    """A reference to an item of one of a configuration's named collections, which its `type` names."""

    type: str
    name: str = Field(description="The name of the referenced item.")

    def convert(self) -> Any:
        return current_resolver(f"Reference to {self.type} {self.name!r}").resolve(self)

    def check(self, items: Items) -> None:
        """Check that the item it refers to, which exists, fits where it is used."""


Items = Mapping[str, Mapping[str, Any]]
"""A configuration's named items, by collection - `resource`, `integration` - and name."""


class RefSettings(NamedRef):
    """A reference to a named resource: by name, or, left empty, the configuration's only resource of the kind the field accepts."""

    type: Literal["resource"] = "resource"
    name: str = Field(
        "",
        description="The name of the referenced resource; when empty, the only resource of the kind the field accepts.",
    )

    # Stamped by the field it was validated for, which knows what it accepts.
    _field: Referable | None = PrivateAttr(default=None)

    def check(self, items: Items) -> None:
        if self._field is not None:
            self._field.check(self, items)

    def named(self, items: Items) -> str:
        """The name this reference resolves to: its own, or, when empty, the only resource fitting the field."""
        if self.name:
            return self.name
        field = self._field
        if field is None:
            raise ValueError("A reference to a resource needs a name where it doesn't accept one of a kind")
        resources = items["resource"]
        candidates = sorted(name for name, resource in resources.items() if field.fits(resource, resources))
        if not candidates:
            types = field.types()
            held = f" holding one of {', '.join(types)}" if types is not None else ""
            raise ValueError(f"No resource of kind {field.kind!r}{held} for a reference without a name to pick")
        if len(candidates) > 1:
            raise ValueError(
                f"A reference without a name is ambiguous: {', '.join(candidates)} are {field.kind}; name one"
            )
        return candidates[0]


def _is_ref(value: Any) -> bool:
    return isinstance(value, RefSettings) or (isinstance(value, dict) and value.get("type") == "resource")


@dataclass(frozen=True)
class Referable:
    """Annotates a field whose value can also be a reference to a resource of `kind`.

    For a field holding a member of `family`, only resources holding one of its members fit.
    """

    kind: str
    family: type[BaseSettingsModel] | None = None

    def types(self) -> list[str] | None:
        """The types of value a resource must hold to fit, or None if any does."""
        return sorted(self.family.registry()) if self.family is not None else None

    def held_type(self, resource: Any, resources: Mapping[str, Any]) -> Any:
        """The type of value *resource* holds, at the end of a chain of resources each referencing the next -
        a resource can itself just reference another one. None where a link of the chain is unknown."""
        seen: set[str] = set()
        while isinstance(resource.value, RefSettings) and resource.value.name and resource.value.name not in seen:
            seen.add(resource.value.name)
            resource = resources.get(resource.value.name)
            if resource is None:
                return None
        return getattr(resource.value, "type", None)

    def fits(self, resource: Any, resources: Mapping[str, Any]) -> bool:
        """Whether *resource* is of this field's kind and holds one of the types it accepts."""
        if resource.type != self.kind:
            return False
        types = self.types()
        return types is None or self.held_type(resource, resources) in types

    def check(self, ref: RefSettings, items: Items) -> None:
        """Check that the resource *ref* refers to fits this field."""
        resources = items["resource"]
        resource = resources[ref.name]
        if resource.type != self.kind:
            raise ValueError(f"Resource {ref.name!r} is {_a(resource.type)}, where {_a(self.kind)} is expected")
        held = self.held_type(resource, resources)
        types = self.types()
        if types is not None and held not in types:
            raise ValueError(
                f"Resource {ref.name!r} holds {_a(f'{held} {self.kind}')}, where one of {', '.join(types)} is expected"
            )

    def __get_pydantic_core_schema__(self, source: Any, handler: GetCoreSchemaHandler) -> core_schema.CoreSchema:
        def stamp(ref: RefSettings) -> RefSettings:
            ref._field = self
            return ref

        return core_schema.tagged_union_schema(
            {
                "value": handler(source),
                "ref": core_schema.no_info_after_validator_function(stamp, handler.generate_schema(RefSettings)),
            },
            discriminator=lambda value: "ref" if _is_ref(value) else "value",
        )

    def __get_pydantic_json_schema__(self, schema: core_schema.CoreSchema, handler: GetJsonSchemaHandler) -> Any:
        json_schema = handler(schema)
        types = self.types()
        # The value is the first of the two branches, the reference the second.
        json_schema["x-referable"] = {"kind": self.kind} | ({"types": types} if types is not None else {})
        return json_schema


def _by_name(resources: Sequence[Any], integrations: Sequence[Any]) -> dict[str, list[Any]]:
    return {"resource": list(resources), "integration": list(integrations)}


class Resolver:
    """Resolves each named item once, the first time it is referenced, so every reference shares it.

    An item resolves itself, through its `resolve()`: a resource builds its value, an integration itself.
    """

    def __init__(self, resources: Sequence[Any], integrations: Sequence[Any] = ()):
        self._items = {
            collection: {item.name: item for item in items}
            for collection, items in _by_name(resources, integrations).items()
        }
        self._resolved: dict[tuple[str, str], Any] = {}
        self._resolving: list[tuple[str, str]] = []

    def resolve(self, ref: NamedRef) -> Any:
        if isinstance(ref, RefSettings) and not ref.name:
            ref.name = ref.named(self._items)
        key = (ref.type, ref.name)
        if key not in self._resolved:
            if key in self._resolving:
                raise ValueError(f"{ref.type.capitalize()} {ref.name!r} references itself")
            self._resolving.append(key)
            try:
                self._resolved[key] = self._items[ref.type][ref.name].resolve()
            finally:
                self._resolving.pop()
        return self._resolved[key]


_resolver: ContextVar[Resolver | None] = ContextVar("resolver", default=None)


def current_resolver(what: str) -> Resolver:
    """The resolver of the configuration being built, for resolving `what`."""
    resolver = _resolver.get()
    if resolver is None:
        raise RuntimeError(f"{what} can only be resolved while its configuration is built")
    return resolver


@contextmanager
def resolving(resources: Sequence[Any], integrations: Sequence[Any] = ()) -> Generator[None]:
    """Resolve references to `resources` and `integrations` while the block builds a configuration."""
    token = _resolver.set(Resolver(resources, integrations))
    try:
        yield
    finally:
        _resolver.reset(token)


def iter_models(value: Any) -> Iterator[BaseModel]:
    """Every model in `value`, at any depth."""
    if isinstance(value, BaseModel):
        yield value
        for name in type(value).model_fields:
            yield from iter_models(getattr(value, name))
    elif isinstance(value, list | tuple):
        for item in value:
            yield from iter_models(item)
    elif isinstance(value, dict):
        for item in value.values():
            yield from iter_models(item)


def references_in(value: Any, collection: str = "resource") -> list[NamedRef]:
    """Every reference to an item of `collection` in `value`, at any depth."""
    return [model for model in iter_models(value) if isinstance(model, NamedRef) and model.type == collection]


def check_references(resources: Sequence[Any], integrations: Sequence[Any], *configured: Any) -> None:
    """Check that resources and integrations have unique names, and every reference fits one of them."""
    items: dict[str, dict[str, Any]] = {}
    for collection, listed in _by_name(resources, integrations).items():
        names = [item.name for item in listed]
        duplicates = sorted({name for name in names if names.count(name) > 1})
        if duplicates:
            raise ValueError(f"{collection.capitalize()} name {duplicates[0]!r} is used more than once")
        items[collection] = {item.name: item for item in listed}

    refs = [model for model in iter_models([*configured, *resources, *integrations]) if isinstance(model, NamedRef)]
    # An empty name picks the configuration's only resource of the kind the field accepts, so that a configuration
    # with a single setup doesn't have to name it. The checks below then see, and report, the name it picked.
    for ref in refs:
        if isinstance(ref, RefSettings):
            ref.name = ref.named(items)
    for ref in refs:
        if ref.name not in items[ref.type]:
            raise ValueError(f"Reference to unknown {ref.type} {ref.name!r}")

    uses = {resource.name: {ref.name for ref in references_in(resource.value)} for resource in resources}
    for name in uses:
        _check_acyclic(name, uses, [])

    for ref in refs:
        ref.check(items)


def _a(noun: str) -> str:
    return f"{'an' if noun[0] in 'aeiou' else 'a'} {noun}"


def _check_acyclic(name: str, uses: dict[str, set[str]], path: list[str]) -> None:
    if name in path:
        raise ValueError(f"Resources reference each other in a cycle: {' -> '.join([*path[path.index(name) :], name])}")
    for used in sorted(uses[name]):
        _check_acyclic(used, uses, [*path, name])
