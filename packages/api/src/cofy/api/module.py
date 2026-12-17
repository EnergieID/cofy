from abc import ABC, abstractmethod
from enum import Enum
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import Field

from .errors import problem_response
from .from_settings_mixin import BaseSettingsModel, FromSettingsMixin


class ModuleSettings(BaseSettingsModel):
    type: Literal["module"] = "module"
    name: str = Field(
        "default",
        description="Part of the module's URL, so letters, digits, - and _ only. Must differ between modules of the "
        "same type. When empty, the management API generates one from the module's source or its type.",
        pattern=r"^[a-z0-9_-]*$",
    )
    display_name: str | None = Field(
        None,
        description="The name shown to API users. Defaults to the name.",
    )
    description: str | None = Field(
        None,
        description="What this module offers, shown to API users. Defaults to a description of the module type.",
    )


class Module(APIRouter, FromSettingsMixin, ABC, settings=ModuleSettings, abstract=True):
    type: str = "module"
    type_description: str = "Generic module"

    def __init__(
        self,
        *,
        name: str = "default",
        description: str | None = None,
        display_name: str | None = None,
        prefix: str | None = None,
        tags: list[str | Enum] | None = None,
        **kwargs,
    ):
        # A standalone configuration that leaves the name empty gets the default one; the management API fills an
        # empty name in before it stores a module, so it never reaches here empty.
        name = name or "default"
        self._name = name
        self._description = description
        self._display_name = display_name
        super().__init__(
            prefix=prefix if prefix is not None else f"/{self.type}/{self.name}/{self.version}",
            tags=tags if tags is not None else [self.id],
            **kwargs,
        )
        self.init_routes()

    @abstractmethod
    def init_routes(self):
        """Initialize the routes of the module."""

    def add_api_route(
        self,
        path: str,
        endpoint: Any,
        *args,
        operation_id: str | None = None,
        responses: dict[int | str, dict[str, Any]] | None = None,
        **kwargs,
    ):
        """Add an API route to the module, documenting the problem document of a request that failed validation."""
        operation_id = f"{self.id}:{operation_id or endpoint.__name__}"
        responses = {422: problem_response("Validation failed"), **(responses or {})}

        super().add_api_route(path, endpoint, *args, operation_id=operation_id, responses=responses, **kwargs)

    @property
    def name(self) -> str:
        """The name of the module instance, e.g. "entsoe_tariff", "openweather", etc.
        Use it to differentiate between multiple instances/implementations of the same module type.
        """
        return self._name

    @property
    def id(self) -> str:
        """The unique identifier of the module instance, e.g. "tariff:entsoe_tariff" """
        return f"{self.type}:{self.name}"

    @property
    def version(self) -> str:
        """The version of the module."""
        return "v1"

    @property
    def tag(self) -> dict[str, Any]:
        """The tag info of the implementation."""
        return {
            "name": self.id,
            "description": self._description if self._description is not None else self.type_description,
            "x-module-type": self.type,
            "x-version": self.version,
            "x-display-name": self._display_name if self._display_name is not None else self.name,
        }
