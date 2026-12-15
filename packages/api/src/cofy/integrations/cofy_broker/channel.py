"""The dispatch channel over MQTT: COFY's side of the contract, as the controller account.

Leases go out retained with a message expiry of the lease's lifetime; reports come in on the state and
status subscriptions. The connection is supervised: on a broker outage it reconnects with a delay, and
while it is down `available` is False - the loop then sends nothing and the devices fall back by
themselves when their leases expire. The controller's own status is retained online with a last will of
offline, so sites see a controller handover at once. Needs `cofy-api[broker]`."""

import asyncio
import contextlib
import datetime as dt
import logging
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from cofy.dispatch_protocol import (
    ControllerStatus,
    LeaseMessage,
    Report,
    StateMessage,
    StatusMessage,
    controller_topic,
    lease_topic,
    parse,
    state_filter,
    status_filter,
)
from cofy.dispatch_protocol.topics import STATE, STATUS

if TYPE_CHECKING:
    import aiomqtt

    from .integration import CofyBrokerIntegration

logger = logging.getLogger(__name__)

RECONNECT_DELAY = 5.0
"""How long to wait before reconnecting to the broker after a connection loss."""


class BrokerChannel:
    """`DeviceChannel` over the cofy_broker integration: commands as retained leases, reports collected."""

    def __init__(self, broker: "CofyBrokerIntegration", *, now: Callable[[], dt.datetime] | None = None):
        self._broker = broker
        self._now = now or (lambda: dt.datetime.now(dt.UTC))
        self._task: asyncio.Task | None = None
        self._client: aiomqtt.Client | None = None
        self._connected = False
        self._pending: list[Report] = []
        self._applied: dict[str, dict[str, Any]] = {}
        self._online: dict[str, bool] = {}

    @property
    def available(self) -> bool:
        return self._connected

    async def start(self) -> None:
        """Provision the broker from the fleet and verify the live ACLs, then connect.

        Drift refuses the start: config as code wins, and the devices fall back on lease expiry - the fail-safe.
        """
        from cofy.api import SourceError

        await self._broker.provision()
        drift = await self._broker.verify()
        if drift:
            raise SourceError(f"the broker's ACLs drifted from the fleet: {'; '.join(drift)}")
        self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    def _mqtt(self) -> "aiomqtt.Client":
        if self._client is None or not self._connected:
            raise ConnectionError("the broker is not connected")
        return self._client

    async def command(self, asset_id: str, target: dict[str, Any], seq: int, until: dt.datetime, reason: str) -> None:
        expiry = max(1, round((until - self._now()).total_seconds()))
        message = LeaseMessage(seq=seq, target=target, until=until, reason=reason)
        await self._mqtt().publish(
            lease_topic(self._broker.community, asset_id),
            message.model_dump_json().encode(),
            qos=1,
            retain=True,
            properties=_expiry(expiry),
        )

    async def release(self, asset_id: str, seq: int) -> None:
        message = LeaseMessage.release(seq, self._now())
        await self._mqtt().publish(
            lease_topic(self._broker.community, asset_id), message.model_dump_json().encode(), qos=1, retain=True
        )

    async def collect(self) -> list[Report]:
        """The reports received since the last call: one per state or status message."""
        pending, self._pending = self._pending, []
        return pending

    # --- the supervised connection ------------------------------------------------------------------

    async def _run(self) -> None:
        import aiomqtt

        will = (
            controller_topic(self._broker.community),
            ControllerStatus(online=False).model_dump_json().encode(),
            True,
        )
        while True:
            try:
                async with aiomqtt.Client(
                    self._broker.host,
                    self._broker.port,
                    username=self._broker.controller_username,
                    password=self._broker.controller_password,
                    will=aiomqtt.Will(topic=will[0], payload=will[1], retain=will[2]),
                    tls_context=_tls(self._broker) if self._broker.tls else None,
                    protocol=aiomqtt.ProtocolVersion.V5,
                ) as mqtt_client:
                    self._client = mqtt_client
                    self._connected = True
                    await mqtt_client.subscribe(state_filter(self._broker.community))
                    await mqtt_client.subscribe(status_filter(self._broker.community))
                    await mqtt_client.publish(
                        controller_topic(self._broker.community),
                        ControllerStatus(online=True, version="cofy").model_dump_json().encode(),
                        retain=True,
                    )
                    logger.info("Broker channel connected for community %r", self._broker.community)
                    async for message in mqtt_client.messages:
                        self._handle(str(message.topic), bytes(message.payload))
            except asyncio.CancelledError:
                raise
            except Exception as error:
                logger.warning("Broker connection lost for community %r: %s", self._broker.community, error)
            finally:
                self._connected = False
                self._client = None
            await asyncio.sleep(RECONNECT_DELAY)

    def _handle(self, topic: str, payload: bytes) -> None:
        # one malformed message from any device must not tear down the connection: a compromised
        # device has write access to its own topics, so drop bad payloads and carry on
        try:
            self._handle_checked(topic, payload)
        except Exception:
            logger.warning("Dropping a malformed message on %s", topic, exc_info=True)

    def _handle_checked(self, topic: str, payload: bytes) -> None:
        parsed = parse(topic)
        if parsed is None:
            return
        _, asset, leaf = parsed
        now = self._now()
        if leaf == STATE:
            state = StateMessage.model_validate_json(payload)
            self._applied[asset] = state.applied
            self._pending.append(
                Report(asset_id=asset, state=state.applied, at=now, online=self._online.get(asset, True))
            )
        elif leaf == STATUS:
            status = StatusMessage.model_validate_json(payload)
            self._online[asset] = status.online
            self._pending.append(
                Report(asset_id=asset, state=self._applied.get(asset, {}), at=now, online=status.online)
            )


def _expiry(seconds: int):
    from paho.mqtt.packettypes import PacketTypes
    from paho.mqtt.properties import Properties

    properties = Properties(PacketTypes.PUBLISH)
    properties.MessageExpiryInterval = seconds
    return properties


def _tls(broker: "CofyBrokerIntegration"):
    from .mqtt import tls_context

    return tls_context(broker.ca_cert)
