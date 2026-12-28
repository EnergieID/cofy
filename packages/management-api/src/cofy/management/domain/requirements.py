"""The integrations a settings graph references, and providing the ones that need no setup of their own.

A referable field holds a value of some resource kind, and a kind belongs to an integration: without that
integration the kind's type is left out of what a community may configure. Saving settings that reference a kind
therefore calls for its integration to be there. One that needs no configuration of its own - no credentials, only
its type - is created automatically; one that does is left to the person configuring the community.
"""

from __future__ import annotations

import types
from typing import Annotated, Any, Union, get_args, get_origin

from cofy.api import BaseSettingsModel, IntegrationSettings, ResourceSettings, integration_of
from cofy.api.references import Referable
from pydantic import ValidationError


def required_integrations(settings: type[BaseSettingsModel]) -> set[str]:
    """The types of integration *settings* references through its referable fields, directly and nested."""
    required: set[str] = set()
    for kind in _referable_kinds(settings, set()):
        kind_settings = ResourceSettings.registry().get(kind)
        if kind_settings is not None and (integration := integration_of(kind_settings)) is not None:
            required.add(integration)
    return required


def provided_by_default(type_name: str) -> bool:
    """Whether an integration of *type_name* can be created with no configuration, only its type."""
    settings = IntegrationSettings.registry().get(type_name)
    if settings is None:
        return False
    try:
        settings()
    except ValidationError:
        return False
    return True


def _referable_kinds(annotation: Any, seen: set[type]) -> set[str]:
    """Every resource kind *annotation* references through `Referable`, walking into nested settings."""
    if get_origin(annotation) is Annotated:
        args = get_args(annotation)
        kinds = {meta.kind for meta in args[1:] if isinstance(meta, Referable)}
        return kinds | _referable_kinds(args[0], seen)
    if isinstance(annotation, type) and issubclass(annotation, BaseSettingsModel):
        if annotation in seen:
            return set()
        seen.add(annotation)
        kinds: set[str] = set()
        for field in annotation.model_fields.values():
            # Pydantic splits an Annotated field into its annotation and metadata, so both are read.
            kinds |= {meta.kind for meta in field.metadata if isinstance(meta, Referable)}
            kinds |= _referable_kinds(field.annotation, seen)
        return kinds
    if get_origin(annotation) in (Union, types.UnionType, list, dict, tuple, set, frozenset):
        kinds = set()
        for arg in get_args(annotation):
            kinds |= _referable_kinds(arg, seen)
        return kinds
    return set()
