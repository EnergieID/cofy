from __future__ import annotations

import logging
import sys
from functools import reduce
from operator import or_
from typing import Annotated, Any, ClassVar, Self

from pydantic import BaseModel, ConfigDict, Field, SecretStr
from pydantic.fields import FieldInfo

from .json_schema import Nothing
from .secret import Secret

logger = logging.getLogger(__name__)


def _resolve(value: Any) -> Any:
    """Recursively convert any BaseSettingsModel instances to their actual objects."""
    if isinstance(value, BaseSettingsModel):
        return value.convert()
    if isinstance(value, Secret):
        return value.reveal()
    if isinstance(value, SecretStr):
        # A `Secret` field masks itself on every dump; the object being built needs the real
        # value, so unwrap it here rather than making every runtime constructor accept
        # `str | SecretStr` and remember to reveal it.
        return value.get_secret_value()
    if isinstance(value, list):
        return [_resolve(v) for v in value]
    if isinstance(value, dict):
        return {_resolve(k): _resolve(v) for k, v in value.items()}
    return value


# Every settings model wired to a FromSettingsMixin class, in registration order.
_registered_settings: list[type[BaseSettingsModel]] = []
# How many of those were already reflected in the published unions, so that finalize() can
# tell whether anything registered since it last ran.
_resolved_count = 0
_resolving = False


def _describe_in_schema(schema: dict[str, Any], cls: type[BaseSettingsModel]) -> None:
    if "description" not in schema and (description := cls.describe()):
        schema["description"] = description


class BaseSettingsModel(BaseModel):
    # Settings without a docstring of their own are described by the class built from them.
    model_config = ConfigDict(json_schema_extra=_describe_in_schema)

    _model: ClassVar[Any]  # wired automatically on registration
    # Fields that aren't passed on to the object being built.
    _not_converted: ClassVar[frozenset[str]] = frozenset({"type"})

    def model_post_init(self, context: Any, /) -> None:
        # Always serialised, also with `exclude_unset`: the type selects which settings a payload holds.
        if "type" in type(self).model_fields:
            self.__pydantic_fields_set__.add("type")

    @classmethod
    def describe(cls) -> str:
        """What the class built from these settings is for, as it says itself."""
        model = getattr(cls, "_model", None)
        if model is None:
            return ""
        return getattr(model, "type_description", None) or (model.__doc__ or "").strip()

    def convert(self, **overrides: Any) -> Any:
        fields = self.__class__.model_fields
        kwargs = {name: _resolve(getattr(self, name)) for name in fields if name not in self._not_converted}
        return self._model(**kwargs, **overrides)

    @classmethod
    def union_annotations(cls) -> tuple[Any, ...]:
        """Annotations applied to the union of this family, e.g. to make its members referable."""
        return ()

    @classmethod
    def union_type(cls) -> Any:
        """Return a discriminated union of every settings model registered under `cls`."""
        finalize()
        members: list[Any] = list(getattr(cls._model, "_registry", {}).values())
        if not members:
            # A union with no members can't be expressed, so a field of this type holds nothing - which its schema
            # says too. Nothing can be configured for the family, so this must not pass silently.
            logger.warning(
                "Nothing is registered under the abstract %s, so nothing can be configured for %s: either give it "
                "a settings-constructible implementation, or drop its settings.",
                cls._model.__name__,
                cls.__name__,
            )
            annotations = cls.union_annotations()
            return Annotated[Nothing, *annotations] if annotations else Nothing
        union = reduce(or_, members)
        return Annotated[union, Field(discriminator="type"), *cls.union_annotations()]

    @classmethod
    def registry(cls) -> dict[str, type[Self]]:
        """Every settings model registered under `cls`, keyed by its type tag."""
        finalize()
        return dict(getattr(cls._model, "_registry", {}))

    @classmethod
    def union_alias(cls) -> str:
        """Name under which `settings`' discriminated union is published to settings modules."""
        return f"Any{cls.__name__}"


def finalize(*, force: bool = False) -> None:
    """Publish the `Any<Name>` union aliases and rebuild every settings model.

    Runs automatically whenever a resolved model is needed - reading a union via
    `union_type()`, or building an object via `create()` - and returns immediately if
    nothing has registered since it last ran. Calling it explicitly after discovery is
    therefore optional, and mainly serves to make an application's startup order obvious.

    It is deliberately not run per registration: that would rebuild every settings model
    once per registered type, and would publish unions that are still missing the types
    imported later in the same discovery pass.

    Note that a union already *captured* into a variable is a snapshot - a type registered
    afterwards will not appear in it, so read `union_type()` after discovery, not before.
    """
    global _resolved_count, _resolving

    if _resolving:
        return  # re-entered via union_type() while publishing; the outer call completes it
    if not force and _resolved_count == len(_registered_settings):
        return  # nothing registered since the last run

    _resolving = True
    try:
        settings_models = list(_registered_settings)
        aliases = {settings.union_alias(): settings.union_type() for settings in settings_models}
        modules = {sys.modules[settings.__module__] for settings in settings_models}

        # Bind every alias everywhere first: a settings model may reference a union whose
        # members live in other modules, so all names must exist before anything is rebuilt.
        for module in modules:
            for name, union in aliases.items():
                setattr(module, name, union)

        for settings in settings_models:
            _reresolve_alias_fields(settings, aliases)
            module = sys.modules[settings.__module__]
            # A forced rebuild re-collects fields, re-evaluating the raw annotations; pydantic's
            # own parent-namespace snapshot is stale once an alias was re-bound, so hand it the
            # declaring module's globals with the fresh aliases on top.
            settings.model_rebuild(force=True, _types_namespace={**module.__dict__, **aliases})

        _resolved_count = len(settings_models)
    finally:
        _resolving = False


def _reresolve_alias_fields(settings: type[BaseSettingsModel], aliases: dict[str, Any]) -> None:
    """Re-evaluate the fields of `settings` that are annotated with a union alias.

    On the first pass the aliases are still unresolved names, so pydantic resolves them
    itself when the model is built. On any later pass they are already resolved to the
    union as it stood back then, and `model_rebuild()` reuses that stale annotation rather
    than re-reading the source - so a type registered afterwards would never show up. To
    pick it up, the annotation is evaluated afresh from the class that declared it.

    The annotation's original *source* is re-evaluated rather than its type structure being
    walked, so an alias nested in any container (`list[...]`, `dict[str, ...]`, `X | None`,
    and any combination) is handled without a case per container kind.

    The annotation is evaluated against the declaring module's globals, so an alias field
    on a settings class defined *inside a function* cannot also reference a name local to
    that function. That combination raises rather than silently going stale, and does not
    occur for module-level settings classes - which is what a plugin declares.
    """
    for name in settings.model_fields:
        for klass in settings.__mro__:
            raw = _raw_annotations(klass).get(name)
            if raw is None:
                continue
            if isinstance(raw, str) and any(alias in raw for alias in aliases):
                field = settings.model_fields[name]
                # Split the way pydantic splits an annotation when it first collects the field: the bare type,
                # and the metadata and discriminator its `Annotated` carries. The field keeps what it set
                # itself, but not what its previous annotation contributed, or that would be applied twice.
                fresh = FieldInfo.from_annotation(eval(raw, vars(sys.modules[klass.__module__])))  # noqa: S307
                field.annotation = fresh.annotation
                field.metadata = [*(item for item in field.metadata if item not in fresh.metadata), *fresh.metadata]
                if fresh.discriminator is not None:
                    field.discriminator = fresh.discriminator
            break


def _raw_annotations(klass: type) -> dict[str, Any]:
    """The annotations of *klass* as written, strings staying strings and nothing evaluated.

    Python 3.14 keeps them in a lazy `__annotate__` until first read, so they may be absent
    from the class `__dict__`; `annotationlib` hands them over in source form without
    evaluating bare expressions. Older Pythons store the dict directly.
    """
    if "__annotations__" not in klass.__dict__ and hasattr(klass, "__annotate__"):
        # stdlib only since 3.14; ty resolves for the 3.11 floor
        import annotationlib  # ty: ignore[import-not-found]

        return annotationlib.get_annotations(klass, format=annotationlib.Format.STRING)
    return klass.__dict__.get("__annotations__", {})


class FromSettingsMixin:
    def __init_subclass__(
        cls: type[FromSettingsMixin],
        settings: type[BaseSettingsModel] | None = None,
        abstract: bool = False,
        **kwargs,
    ):
        """Register `cls` as the class built from `settings`.

        An `abstract` class is the base of a family: it gets a registry and a published union of its
        subclasses' settings, but can't itself be configured.
        """
        super().__init_subclass__(**kwargs)
        # Not every subclass needs to be creatable from settings (e.g. test doubles).
        # If no settings model is provided, skip registration.
        if settings is None:
            return

        if "_registry" not in cls.__dict__:
            cls._registry = {}

        settings._model = cls  # wire settings -> class

        field = settings.model_fields["type"]
        type_name = field.default
        if not isinstance(type_name, str) or not type_name:
            raise TypeError(f"{settings.__name__}.type must have a non-empty string default value for registration")

        # An abstract class only roots a family, so it isn't a type of its own in any registry.
        if not abstract:
            for base in cls.__mro__:
                if "_registry" in base.__dict__:
                    registry = base.__dict__["_registry"]
                    if isinstance(registry, dict):
                        if type_name in registry:
                            raise TypeError(f"Duplicate registration for type {type_name!r}")
                        registry[type_name] = settings

        # Abstract settings are still published, so the family's union alias exists.
        if settings not in _registered_settings:
            _registered_settings.append(settings)

    @classmethod
    def create(
        cls: type[FromSettingsMixin], data: dict[str, Any], context: dict[str, Any] | None = None, **overrides: Any
    ):
        """Build an instance from its settings in *data*, validated with *context*.

        *overrides* are constructor arguments the settings do not carry - deployment-level ones, such as the
        runner's CORS origins - passed past the settings model to the object being built.
        """
        finalize()

        type_name = data.get("type")
        if not isinstance(type_name, str):
            raise ValueError("Missing or invalid 'type' in settings data")

        try:
            settings_model = cls._registry[type_name]
        except KeyError as exc:
            available = ", ".join(sorted(cls._registry.keys()))
            raise ValueError(f"Unknown type {type_name!r}. Available: {available}") from exc

        settings = settings_model.model_validate(data, context=context)
        return settings.convert(**overrides)
