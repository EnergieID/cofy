"""Named resources: values configured once and referenced from anywhere in a configuration."""

from typing import Any, Literal

from pydantic import BaseModel, Field

from .from_settings_mixin import BaseSettingsModel, FromSettingsMixin


class ResourceSettings(BaseSettingsModel):
    type: Literal["resource"] = "resource"
    name: str = Field(
        description="The name other settings refer to this resource by; letters, digits, - and _ only.",
        pattern=r"^[a-z0-9_-]+$",
    )
    description: str | None = Field(None, description="What this resource is, shown when picking it elsewhere.")
    # Every kind holds a value; the base declares it generically, and each kind narrows it to what it holds.
    value: Any = Field(description="What the resource holds, as settings of the kind's held types.")

    @classmethod
    def held_types(cls) -> "dict[str, type[BaseModel]]":
        """The types of value a resource of this kind holds, by name: its value's, under the kind's own name."""
        return {cls.model_fields["type"].default: cls.model_fields["value"].annotation}

    def resolve(self) -> Any:
        """What a reference to this resource stands for: its value, built."""
        return self.convert().value


class Resource(FromSettingsMixin, settings=ResourceSettings, abstract=True):
    """A named value that can be referenced from anywhere in a configuration."""

    def __init__(self, name: str, value: Any, description: str | None = None):
        self.name = name
        self.value = value
        self.description = description


def held_settings(kind_settings: type[ResourceSettings], type_name: Any) -> type[BaseSettingsModel] | None:
    """The settings class of *type_name* among what the resource kind *kind_settings* holds, or None.

    Kinds holding a family override `held_types` to return its registry - keyed by type name, so the lookup
    hits the class directly. The base shape maps the kind's own name to its value's annotation, which only
    matches when *type_name* is the kind's name; a value that isn't settings (a tariff, say) is not held
    settings either way.
    """
    held = kind_settings.held_types().get(type_name)
    return held if isinstance(held, type) and issubclass(held, BaseSettingsModel) else None
