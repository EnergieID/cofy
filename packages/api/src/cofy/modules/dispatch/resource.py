"""A named strategy, which the groups that follow it reference."""

from typing import TYPE_CHECKING, Literal

from pydantic import Field

from cofy.api import Resource, ResourceSettings

if TYPE_CHECKING:
    # Published at runtime by finalize(); the base class is the static stand-in.
    from .strategies import StrategySettings as AnyStrategySettings


class StrategyResourceSettings(ResourceSettings):
    type: Literal["strategy"] = "strategy"

    value: "AnyStrategySettings" = Field(description="The strategy.")


class StrategyResource(Resource, settings=StrategyResourceSettings):
    """A named strategy, so several groups can follow one without repeating it."""
