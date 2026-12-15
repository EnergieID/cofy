"""The `powermine` integration: COFY listening to the legacy PowerMine fleet during the migration.

Today's fleet (ELAN and Shelly relays) is commanded by the PowerMine POC over its EMQX broker. Until
those devices move to COFY's own contract, this integration holds ONE per-community credential for
that broker and only ever listens: it subscribes to the devices' state topics (twins fill from the
existing traffic) and to the signal sources' topics (recorded as series, so the shadow report can
compare COFY's decisions with what the POC did). The credential's blast radius is broader than
per-asset credentials - the interim trade-off the threat model names; it is created out of band in
EMQX, and this integration never provisions or commands anything: `PowerMineChannel.command` is a no-op
by construction, and there is no provisioning path at all. Needs `cofy-api[powermine]` (aiomqtt);
imported lazily so the types register without the extra.
"""

import contextlib
import datetime as dt
import logging
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Literal

from cofy.store import PostgresSeriesRepository, SeriesRepository, SeriesRow, StoreSettings, create_engine
from pydantic import Field, field_validator

from cofy.api import Integration, IntegrationSettings, Secret, SourceError

if TYPE_CHECKING:
    from .asset import LegacyRelay
    from .channel import PowerMineChannel

logger = logging.getLogger(__name__)

RECONNECT_DELAY = 5.0
"""How long to wait before reconnecting to the legacy broker after a connection loss."""


class PowerMineSettings(IntegrationSettings):
    type: Literal["powermine"] = "powermine"

    host: str = Field(description="The legacy broker's host.")
    port: int = Field(8883, description="The TLS listener's port; 1883 when tls is off (local development only).")
    tls: bool = Field(True, description="Verify the broker's certificate; plaintext MQTT is forbidden in production.")
    ca_cert: str | None = Field(
        None, description="The PEM of the CA that signed the broker's certificate; the system's CAs when omitted."
    )
    username: str = Field(description="The one per-community listen credential's username, created in EMQX.")
    password: Secret = Field(description="The listen credential's password.")
    signal_sources: list[str] = Field(
        default_factory=list,
        description="The signal source topics to listen to and record as series (the POC's 0/1 signals); "
        "each a literal topic, never a wildcard.",
    )

    @field_validator("signal_sources")
    @classmethod
    def _signal_topics_are_literal(cls, topics: list[str]) -> list[str]:
        for topic in topics:
            if not topic or any(wildcard in topic for wildcard in ("+", "#")):
                raise ValueError(f"a signal source topic is a literal topic, never a wildcard, got {topic!r}")
        return topics


class PowerMineIntegration(Integration, settings=PowerMineSettings):
    """The legacy PowerMine broker, listened to: state into twins, signals recorded as series."""

    def __init__(
        self,
        *,
        host: str,
        port: int = 8883,
        tls: bool = True,
        ca_cert: str | None = None,
        username: str,
        password: str,
        signal_sources: list[str] | None = None,
        store: StoreSettings | None = None,
        repository: SeriesRepository | None = None,
    ):
        self.host = host
        self.port = port
        self.tls = tls
        self.ca_cert = ca_cert
        self.username = username
        self.password = password
        self.signal_sources = list(signal_sources or [])
        self._assets: list[LegacyRelay] = []
        self._store_settings = store
        self._repository = repository
        self._engine = None

    @property
    def assets(self) -> tuple["LegacyRelay", ...]:
        """The legacy assets that resolved to this integration, adopted at resolve()."""
        return tuple(self._assets)

    def adopt(self, asset: "LegacyRelay") -> None:
        if asset not in self._assets:
            self._assets.append(asset)

    def signal_series_id(self, topic: str) -> str:
        """The series id a signal source's values are recorded under; `/` percent-escaped so two topics can never collide."""
        return f"{self.name}/signal/{topic.replace('%', '%25').replace('/', '%2F')}"

    def _connect(self) -> Callable[[], Awaitable]:
        from .mqtt import ListenEndpoint, client

        async def connect() -> ListenEndpoint:
            return await ListenEndpoint.connect(
                client(self.host, self.port, self.username, self.password, tls=self.tls, ca_cert=self.ca_cert)
            )

        return connect

    async def record_signal(self, topic: str, value: float, at: dt.datetime) -> None:
        """Record one signal value as the series of its source, issued when it was seen."""
        if self._repository is None:
            raise SourceError("the powermine integration has not started, so its store is not open")
        await self._repository.save(
            self.signal_series_id(topic), [SeriesRow(timestamp=at, issued_at=at, columns={"value": value})]
        )

    async def check(self) -> bool:
        """Read-only check: the credential can connect and subscribe to the fleet's filters."""
        endpoint = await self._connect()()
        try:
            filters = [f for asset in self._assets for f in asset.state_filters()] + list(self.signal_sources)
            for topic in filters:
                await endpoint.subscribe(topic)
        except Exception as exc:
            raise SourceError(f"the legacy broker refused the listen credential: {exc}") from exc
        finally:
            with contextlib.suppress(Exception):
                await endpoint.disconnect(abrupt=False)
        return True

    async def start(self) -> None:
        """Open the store the signal series are recorded in. The listening itself is the channel's start."""
        if self._repository is None:
            store = self._store_settings or StoreSettings.from_env()
            self._engine = create_engine(store)
            self._repository = PostgresSeriesRepository(self._engine, store.schema)

    async def stop(self) -> None:
        if self._engine is not None:
            await self._engine.dispose()
            self._engine = None
            self._repository = None

    def channel(self) -> "PowerMineChannel":
        """The listen-only dispatch channel over the legacy broker."""
        from .channel import PowerMineChannel

        return PowerMineChannel(self)
