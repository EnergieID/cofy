"""The dispatch module: groups of assets with a strategy and a minimum hold each."""

from typing import Literal

from pydantic import Field

from cofy.api import Module, ModuleSettings

from .group import DispatchGroup, DispatchGroupSettings


class DispatchModuleSettings(ModuleSettings):
    type: Literal["dispatch"] = "dispatch"

    groups: list[DispatchGroupSettings] = Field(
        min_length=1,
        description="The groups of assets this module decides for, each by one strategy.",
    )


class DispatchModule(Module, settings=DispatchModuleSettings):
    type: str = "dispatch"
    type_description: str = (
        "Decides desired states for groups of assets from signal strategies: the planning half of dispatch, "
        "arbitrated through the safety layer stack down to each group's default. The dispatcher - the loop that "
        "commands devices - runs it and records its decisions."
    )

    def __init__(self, *, groups: list[DispatchGroup], **kwargs):
        names = [group.name for group in groups]
        duplicates = sorted({name for name in names if names.count(name) > 1})
        if duplicates:
            raise ValueError(f"Group name {duplicates[0]!r} is used more than once")
        # one asset, one commander: groups are arbitrated per group, so two groups commanding the same
        # asset could give it contradictory states with no defined winner
        seen: set[str] = set()
        for group in groups:
            for asset in group.assets:
                if asset.name in seen:
                    raise ValueError(
                        f"Asset {asset.name!r} is in more than one group ({group.name!r} and the earlier one); "
                        "an asset is commanded by one group only"
                    )
                seen.add(asset.name)
        self.groups = groups
        super().__init__(**kwargs)

    def init_routes(self):
        """No routes of its own: the dispatcher runs this module's planning and serves the loop's endpoints."""
