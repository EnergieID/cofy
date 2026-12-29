"""Named resources: values configured once and referenced from anywhere in a configuration."""

from typing import Any, Literal, get_args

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
    """The settings class of *type_name* among what the resource kind *kind_settings* holds - its `held_types` maps
    the name to the class itself, or to a union of them when the kind holds a family."""
    held = kind_settings.held_types().get(type_name)
    candidates = (held, *(get_args(held) if held is not None else ()))
    for candidate in candidates:
        if (
            isinstance(candidate, type)
            and issubclass(candidate, BaseSettingsModel)
            and candidate.model_fields.get("type") is not None
            and candidate.model_fields["type"].default == type_name
        ):
            return candidate
    return None
