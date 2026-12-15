"""Assets: installations a device integration commands, defined once for dispatch and for reporting.

An asset type is offered by the device integration that reaches the device, the way a source type is offered by the
integration it reads from: its settings hold an `integration` field typed `IntegrationRef[<that integration>]`. What
an asset can be told is its family - a power limit, later operating modes and storage - which strategies take assets
by.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any, ClassVar, Literal

from pydantic import Field

from .from_settings_mixin import BaseSettingsModel, FromSettingsMixin
from .integration import Integration

if TYPE_CHECKING:
    from .families import Capability

NAME_PATTERN = r"^[a-z0-9_-]+$"
"""The same rule a resource's name follows: assets are named collection items too."""

Fallback = Literal["device", "site", "nowhere"]
"""Where the fallback is enforced when no lease is alive: a timer on the device, a site agent, or nowhere.

Nowhere is a vendor cloud API that only takes "set to X": driving such an asset away from its default takes a waiver
on the asset, for nothing but COFY's own connection would return it.
"""


class AssetSettings(BaseSettingsModel):
    type: Literal["asset"] = "asset"
    name: str = Field(
        description="The name modules refer to this asset by; letters, digits, - and _ only.",
        pattern=NAME_PATTERN,
    )
    description: str | None = Field(None, description="What this asset is, shown when picking it elsewhere.")
    fallback: Fallback = Field(
        "device",
        description="Where this asset's fallback is enforced when no lease is alive. Its type knows, and is the "
        "default; record another where the site differs - a site agent behind a cloud API, say.",
    )
    fallback_waiver: str | None = Field(
        None,
        description="Why this asset may be driven away from its default although nothing enforces its fallback "
        "(`fallback: nowhere`); the dispatcher refuses without it.",
        pattern=r"\S",
        json_schema_extra={"x-advanced": True},
    )

    _not_converted: ClassVar[frozenset[str]] = frozenset({"type", "description"})

    def resolve(self) -> Any:
        """What a reference to this asset stands for: the asset, built."""
        return self.convert()

    def prepared_for_create(self, community: str) -> AssetSettings:
        """What the management API turns the asset into on create - e.g. generating credentials - inside its
        secret-storing context, so a generated value is stored encrypted. No-op by default."""
        return self


class Asset(FromSettingsMixin, ABC, settings=AssetSettings, abstract=True):
    """An installation a device integration can command: what it can be told depends on its family."""

    name: str
    """The name this asset is configured under; modules refer to it by."""

    @abstractmethod
    def capability(self) -> Capability:
        """What this asset can be told: one of the family capabilities, which the family base classes provide."""

    fallback: Fallback = "device"
    fallback_waiver: str | None = None

    integration: Integration | None = None
    """The device integration this asset is reached through, built; set when it is resolved from settings."""

    def __init__(
        self,
        name: str,
        integration: Integration | None = None,
        fallback: Fallback = "device",
        fallback_waiver: str | None = None,
    ):
        self.name = name
        self.integration = integration
        self.fallback = fallback
        self.fallback_waiver = fallback_waiver

    @property
    def may_leave_default(self) -> bool:
        """Whether this asset may be driven away from its default: something enforces its fallback, or a waiver is
        recorded (D4). A blank waiver is none, as validation's pattern also says."""
        return self.fallback != "nowhere" or bool(self.fallback_waiver and self.fallback_waiver.strip())
