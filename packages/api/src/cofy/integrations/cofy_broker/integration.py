"""The `cofy_broker` integration: COFY's own MQTT broker, provisioned from the fleet settings.

The integration holds the connection settings and the two COFY accounts: the controller's (writes
leases, reads reports) and the provisioner's (drives the dynamic-security control topic only - no
superuser). Per-asset credentials live on the assets. On start - which the runner runs on every
settings rebuild - it brings the broker to match the fleet and verifies the live ACLs; `check` verifies
read-only. aiomqtt is needed only for those and for the channel, so it is imported lazily and the types
register without the `broker` extra.
"""

import logging
from typing import TYPE_CHECKING, Literal

from pydantic import Field

from cofy.api import Integration, IntegrationSettings, Secret, SourceError
from cofy.api.asset import NAME_PATTERN

from .provision import AssetSpec, provisioning_commands

if TYPE_CHECKING:
    from .asset import BrokerRelay
    from .channel import BrokerChannel

logger = logging.getLogger(__name__)


class CofyBrokerSettings(IntegrationSettings):
    type: Literal["cofy_broker"] = "cofy_broker"

    community: str = Field(
        pattern=NAME_PATTERN,
        description="The community's slug: the topic root is cofy/<community>/..., and the broker's ACLs scope per community.",
    )
    host: str = Field(description="The broker's host.")
    port: int = Field(8883, description="The TLS listener's port; 1883 when tls is off (local development only).")
    tls: bool = Field(True, description="Verify the broker's certificate; plaintext MQTT is forbidden in production.")
    ca_cert: str | None = Field(
        None, description="The PEM of the CA that signed the broker's certificate; the system's CAs when omitted."
    )
    controller_username: str = Field(description="The controller account's username.")
    controller_password: Secret = Field(description="The controller account's password.")
    provisioning_username: str = Field(
        description="The provisioning account's username; its ACLs cover only the control topic."
    )
    provisioning_password: Secret = Field(description="The provisioning account's password.")
    bootstrap_client: str | None = Field(
        "bootstrap",
        description="The initial client shipped in services/mosquitto's dynamic-security.json; deleted once the "
        "provisioner is in place. Set to null when the deployed config has none.",
    )


class CofyBrokerIntegration(Integration, settings=CofyBrokerSettings):
    """COFY's own broker: assets speaking the MQTT contract, provisioned from the fleet settings."""

    def __init__(
        self,
        *,
        community: str,
        host: str,
        port: int = 8883,
        tls: bool = True,
        ca_cert: str | None = None,
        controller_username: str,
        controller_password: str,
        provisioning_username: str,
        provisioning_password: str,
        bootstrap_client: str | None = "bootstrap",
    ):
        self.community = community
        self.host = host
        self.port = port
        self.tls = tls
        self.ca_cert = ca_cert
        self.controller_username = controller_username
        self.controller_password = controller_password
        self.provisioning_username = provisioning_username
        self.provisioning_password = provisioning_password
        self.bootstrap_client = bootstrap_client
        self._assets: list[BrokerRelay] = []

    @property
    def assets(self) -> tuple["BrokerRelay", ...]:
        """The assets that resolved to this integration, adopted at resolve()."""
        return tuple(self._assets)

    def adopt(self, asset: "BrokerRelay") -> None:
        if asset not in self._assets:
            self._assets.append(asset)

    def specs(self) -> list[AssetSpec]:
        """The fleet's broker specs, passwords revealed - needs the secrets' decryption key in context."""
        return [spec for asset in self._assets if (spec := asset.broker_spec()) is not None]

    def _connect(self, username: str, password: str, will: tuple[str, bytes, bool] | None = None):
        from .mqtt import MqttEndpoint, client

        async def connect() -> MqttEndpoint:
            return await MqttEndpoint.connect(
                client(self.host, self.port, username, password, tls=self.tls, ca_cert=self.ca_cert, will=will)
            )

        return connect

    async def provision(self, assets: list["BrokerRelay"] | None = None) -> None:
        """Bring the broker to match the fleet: apply the provisioning commands over the control topic,
        then drop any device client the fleet no longer holds - a deleted asset's credential must not
        outlive the asset."""
        from .mqtt import apply_commands, drop_stale_clients

        fleet = assets if assets is not None else list(self._assets)
        specs = [spec for asset in fleet if (spec := asset.broker_spec()) is not None]
        commands = provisioning_commands(
            self.community,
            specs,
            (self.controller_username, self.controller_password),
            (self.provisioning_username, self.provisioning_password),
            self.bootstrap_client,
        )
        connect = self._connect(self.provisioning_username, self.provisioning_password)
        await apply_commands(connect, commands)
        keep = {spec.username for spec in specs} | {self.controller_username, self.provisioning_username}
        dropped = await drop_stale_clients(connect, self.community, keep)
        if dropped:
            logger.warning(
                "Dropped %d device client(s) no longer in the fleet of community %r: %s",
                len(dropped),
                self.community,
                ", ".join(dropped),
            )
        logger.info("Provisioned %d asset client(s) for community %r", len(specs), self.community)

    async def verify(self) -> list[str]:
        """Probe the live ACLs against the fleet - empty when the broker matches. Read-only: connects as the
        devices and only ever subscribes or publishes where it must be denied."""
        from .mqtt import probe

        return await probe(self, self.community, self.specs())

    async def check(self) -> bool:
        drift = await self.verify()
        if drift:
            raise SourceError(f"the broker's ACLs drifted from the fleet: {'; '.join(drift)}")
        return True

    async def start(self) -> None:
        await self.provision()
        drift = await self.verify()
        if drift:
            # config as code wins: refuse to run on drifted ACLs - leases expire on the devices, the fail-safe
            raise SourceError(f"the broker's ACLs drifted from the fleet: {'; '.join(drift)}")

    def channel(self) -> "BrokerChannel":
        """The dispatch channel over this broker, as the controller account."""
        from .channel import BrokerChannel

        return BrokerChannel(self)
