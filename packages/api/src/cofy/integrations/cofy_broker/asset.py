"""The `relay` asset type the cofy_broker integration offers: a device that speaks COFY's MQTT contract.

Its broker credentials live on the asset, encrypted like any secret: generated when the asset is created
through the management API, handed to the installer, and rotatable or revocable by the community's
admins. Revocation is the device-side break-glass: the broker drops the client at the next provisioning,
so a revoked asset loses the control plane even if COFY itself is compromised.
"""

import secrets
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from cofy.api import AssetSettings, IntegrationRef, Secret, integration_field
from cofy.api.asset import Fallback
from cofy.api.families import PowerLimitAsset

from .integration import CofyBrokerIntegration, CofyBrokerSettings

if TYPE_CHECKING:
    from .provision import AssetSpec

USERNAME_PATTERN = r"^[A-Za-z0-9_.:-]+$"
"""What a broker username may hold."""


class DeviceCredentials(BaseModel):
    """One device's broker credential, as the asset stores it: the password only ever encrypted."""

    model_config = ConfigDict(extra="forbid")

    username: str = Field(
        "", pattern=USERNAME_PATTERN, description="The broker username of this device; generated on create when empty."
    )
    password: Secret | None = Field(None, description="The broker password, as its value or encrypted.")
    revoked: bool = Field(
        False,
        description="Revoked: the broker refuses this credential at the next provisioning and drops any live "
        "connection - the device-side break-glass.",
    )

    @model_validator(mode="after")
    def _both_or_neither(self) -> "DeviceCredentials":
        if (self.username == "") != (self.password is None):
            raise ValueError("a device's credentials are a username and a password, both or neither")
        return self


class BrokerRelaySettings(AssetSettings):
    type: Literal["relay"] = "relay"

    integration: IntegrationRef[CofyBrokerSettings] = integration_field(
        "The cofy_broker integration this relay is reached through."
    )
    credentials: DeviceCredentials | None = Field(
        None,
        description="The device's broker credentials, generated on create when omitted; rotate or revoke here.",
    )

    def resolve(self) -> "BrokerRelay":
        asset = self.convert()
        if isinstance(asset.integration, CofyBrokerIntegration):
            asset.integration.adopt(asset)
        return asset

    def prepared_for_create(self, community: str) -> "BrokerRelaySettings":
        """Generate the device's credentials when they were not given: username from community and name,
        password random - inside the management API's secret-storing context, so the value is stored encrypted."""
        credentials = self.credentials
        if credentials is not None and credentials.username and credentials.password is not None:
            return self
        from .provision import device_username

        data = self.model_dump(mode="json", round_trip=True)
        username = (credentials.username if credentials is not None else "") or device_username(community, self.name)
        data["credentials"] = {
            "username": username,
            "password": {"value": secrets.token_urlsafe(32)},
            "revoked": bool(credentials.revoked) if credentials is not None else False,
        }
        return type(self).model_validate(data)


class BrokerRelay(PowerLimitAsset, settings=BrokerRelaySettings):
    """A device on COFY's broker: a relay or site agent speaking the contract; what it can be told is a power limit."""

    def __init__(
        self,
        name: str,
        integration: CofyBrokerIntegration | None = None,
        credentials: DeviceCredentials | None = None,
        fallback: Fallback = "device",
        fallback_waiver: str | None = None,
    ):
        super().__init__(name, integration, fallback, fallback_waiver)
        self.credentials = credentials

    def broker_spec(self) -> "AssetSpec | None":
        """This asset as a provisioning spec, with the password revealed; None when it has no credentials."""
        from .provision import AssetSpec

        if self.credentials is None or self.credentials.password is None:
            return None
        return AssetSpec(
            name=self.name,
            username=self.credentials.username,
            password=self.credentials.password.reveal(),
            revoked=self.credentials.revoked,
        )
