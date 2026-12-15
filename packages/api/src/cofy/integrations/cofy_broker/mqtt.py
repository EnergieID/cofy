"""MQTT plumbing for the broker integration: one v5 client factory, the conformance `Endpoint` over it,
and the dynamic-security control channel. Needs `cofy-api[broker]` (aiomqtt); imported lazily by the
integration so the types register without the extra."""

import asyncio
import contextlib
import json
import ssl
from collections.abc import Awaitable, Callable
from typing import Any

import aiomqtt
from cofy.dispatch_protocol import NotAuthorizedError
from paho.mqtt.packettypes import PacketTypes
from paho.mqtt.properties import Properties


def tls_context(ca_cert: str | None) -> ssl.SSLContext | None:
    """An SSL context that verifies the broker's certificate; *ca_cert* is the PEM of the CA, None for the system's."""
    context = ssl.create_default_context(cadata=ca_cert)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return context


def client(
    host: str,
    port: int,
    username: str,
    password: str,
    *,
    tls: bool,
    ca_cert: str | None,
    will: tuple[str, bytes, bool] | None = None,
    identifier: str | None = None,
) -> aiomqtt.Client:
    """An MQTT 5 client, TLS with certificate verification when *tls*; the will is (topic, payload, retained)."""
    kwargs: dict = {}
    if tls:
        kwargs["tls_context"] = tls_context(ca_cert)
    else:
        import logging

        logging.getLogger(__name__).warning("cofy_broker without TLS: plaintext MQTT is for local development only")
    if will is not None:
        kwargs["will"] = aiomqtt.Will(topic=will[0], payload=will[1], retain=will[2])
    # MQTT 5: the contract's message expiry, and error reason codes on denied publishes/subscribes
    kwargs["protocol"] = aiomqtt.ProtocolVersion.V5
    return aiomqtt.Client(host, port, username=username, password=password, identifier=identifier, **kwargs)


class MqttEndpoint:
    """One MQTT connection as the conformance suite's `Endpoint`: run the suite over real MQTT with this."""

    def __init__(self, mqtt_client: aiomqtt.Client):
        self._client = mqtt_client
        self._connected = False

    @classmethod
    async def connect(cls, mqtt_client: aiomqtt.Client) -> "MqttEndpoint":
        endpoint = cls(mqtt_client)
        await mqtt_client.__aenter__()
        endpoint._connected = True
        return endpoint

    @property
    def connected(self) -> bool:
        return self._connected

    async def publish(
        self, topic: str, payload: bytes, *, qos: int = 1, retained: bool = False, expiry: int | None = None
    ) -> None:
        properties = None
        if expiry is not None:
            properties = Properties(PacketTypes.PUBLISH)
            properties.MessageExpiryInterval = expiry
        # a denied publish (ACL) comes back as an error reason code in the PUBACK, which aiomqtt raises
        await self._client.publish(topic, payload, qos=qos, retain=retained, properties=properties)

    async def publish_raw(self, topic: str, payload: bytes, *, qos: int = 1) -> None:
        """Publish without the conformance wrapper's properties handling - for control-topic traffic."""
        await self._client.publish(topic, payload, qos=qos)

    async def subscribe(self, topic_filter: str) -> None:
        reason_codes = await self._client.subscribe(topic_filter)
        failures = [rc for rc in reason_codes if getattr(rc, "is_failure", False)]
        if failures:
            raise NotAuthorizedError(f"the broker denied the subscription to {topic_filter!r}: {failures[0]}")

    async def receive(self, timeout: float | None = 5.0) -> tuple[str, bytes]:
        message = await asyncio.wait_for(anext(self._client.messages), timeout)
        topic = message.topic
        return (topic.value if hasattr(topic, "value") else str(topic)), bytes(message.payload)

    async def disconnect(self, *, abrupt: bool = True) -> None:
        self._connected = False
        if abrupt:
            # MQTT 5's DISCONNECT with reason 0x04 (disconnect with will message): the broker delivers
            # the last will, without the TCP connection being dropped under the client
            from paho.mqtt.packettypes import PacketTypes
            from paho.mqtt.reasoncodes import ReasonCode

            with contextlib.suppress(Exception):
                self._client._client.disconnect(reasoncode=ReasonCode(PacketTypes.DISCONNECT, identifier=0x04))
        await self._client.__aexit__(None, None, None)


Connect = Callable[[], Awaitable[MqttEndpoint]]


class ProvisionError(Exception):
    """The broker refused a provisioning command."""


async def control_request(endpoint: MqttEndpoint, commands: list[dict], timeout: float = 15.0) -> list[dict]:
    """Send *commands* to the dynamic-security control topic and return their per-command responses.

    Raises `ProvisionError` naming the commands the broker refused, except those in
    `provision.TOLERATED_COMMANDS` ('not found' is their goal).
    """
    from .provision import CONTROL_TOPIC, RESPONSE_TOPIC, TOLERATED_COMMANDS

    await endpoint.subscribe(RESPONSE_TOPIC)
    await endpoint.publish_raw(CONTROL_TOPIC, json.dumps({"commands": commands}).encode(), qos=1)
    response_topic, payload = await endpoint.receive(timeout)
    assert response_topic == RESPONSE_TOPIC
    responses = json.loads(payload).get("responses", [])
    refused = [
        f"{response.get('command')}: {response.get('error')}"
        for response in responses
        if "error" in response and response.get("command") not in TOLERATED_COMMANDS
    ]
    if refused:
        raise ProvisionError("; ".join(refused))
    return responses


async def apply_commands(connect: Connect, commands: list[dict]) -> None:
    """Apply *commands* over one provisioner connection."""
    import contextlib

    endpoint = await connect()
    try:
        await control_request(endpoint, commands)
    finally:
        # the connection may already be gone (a deleteClient of the account we are connected as, say)
        with contextlib.suppress(Exception):
            await endpoint.disconnect(abrupt=False)


async def drop_client(connect: Connect, username: str) -> None:
    """Delete one client without waiting for the response: deleting the account we are connected as
    can cut the connection before the response arrives. Used for the bootstrap client's one-time removal."""
    import contextlib

    from .provision import CONTROL_TOPIC, drop_commands

    endpoint = await connect()
    try:
        await endpoint.publish_raw(CONTROL_TOPIC, json.dumps({"commands": drop_commands(username)}).encode(), qos=1)
        with contextlib.suppress(Exception):
            await endpoint.receive(2.0)
    finally:
        with contextlib.suppress(Exception):
            await endpoint.disconnect(abrupt=False)


def _probe_asset(
    host: str,
    port: int,
    community: str,
    asset,
    forbidden: list[str],
    *,
    tls: bool,
    ca_cert: str | None,
    timeout: float = 10.0,
) -> list[str]:
    """One asset's live ACLs, probed with a raw paho v5 client (aiomqtt hides broker reason codes):
    connect as the device, subscribe its own lease, and try to subscribe and publish each forbidden topic.

    Returns the drift found. A revoked asset must be refused at connect.
    """
    import threading

    import paho.mqtt.client as paho
    from cofy.dispatch_protocol.topics import lease_topic

    events: dict[str, Any] = {}
    labels: dict[int, tuple[str, str]] = {}
    done = threading.Event()
    expected = 1 + len(forbidden) * 2  # the own-lease subscribe, then subscribe+publish per forbidden topic

    client_ = paho.Client(callback_api_version=paho.CallbackAPIVersion.VERSION2, protocol=paho.MQTTv5)
    if tls:
        client_.tls_set_context(tls_context(ca_cert))
    client_.username_pw_set(asset.username, asset.password)

    def on_connect(client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            events["connect"] = reason_code
            done.set()
            return
        events["connect"] = reason_code
        _, mid = client.subscribe(lease_topic(community, asset.name), qos=0)
        labels[mid] = ("subscribe", lease_topic(community, asset.name))
        for topic in forbidden:
            _, mid = client.subscribe(topic, qos=0)
            labels[mid] = ("subscribe", topic)
            info = client.publish(topic, b"{}", qos=1)
            labels[info.mid] = ("publish", topic)

    def on_subscribe(client, userdata, mid, reason_codes, properties):
        kind, topic = labels[mid]
        events[f"{kind} {topic}"] = reason_codes[0] if isinstance(reason_codes, list) else reason_codes
        if len(events) >= 1 + expected:
            done.set()

    def on_publish(client, userdata, mid, reason_code, properties):
        kind, topic = labels[mid]
        events[f"{kind} {topic}"] = reason_code
        if len(events) >= 1 + expected:
            done.set()

    client_.on_connect = on_connect
    client_.on_subscribe = on_subscribe
    client_.on_publish = on_publish
    try:
        client_.connect(host, port)
        client_.loop_start()
        done.wait(timeout)
    finally:
        client_.loop_stop()
        with contextlib.suppress(Exception):
            client_.disconnect()

    drift: list[str] = []
    connect_rc = events.get("connect")
    if connect_rc is None:
        return [f"{asset.name}: no answer from the broker"]
    if connect_rc.is_failure:
        return [] if asset.revoked else [f"{asset.name}: credential refused ({connect_rc})"]
    if asset.revoked:
        return [f"{asset.name}: revoked credential still accepted"]
    own = events.get(f"subscribe {lease_topic(community, asset.name)}")
    if own is None:
        drift.append(f"{asset.name}: no answer for its own lease subscription")
    elif own.is_failure:
        drift.append(f"{asset.name}: may not read its own lease ({own})")
    for topic in forbidden:
        sub = events.get(f"subscribe {topic}")
        if sub is None:
            drift.append(f"{asset.name}: no answer for subscribing to {topic!r}")
        elif not sub.is_failure:
            drift.append(f"{asset.name}: may subscribe to {topic!r}")
        pub = events.get(f"publish {topic}")
        if pub is None:
            drift.append(f"{asset.name}: no answer for publishing into {topic!r}")
        elif not pub.is_failure:
            drift.append(f"{asset.name}: may publish into {topic!r}")
    return drift


async def probe(broker, community: str, assets: list) -> list[str]:
    """Verify the live ACLs against the fleet, per asset; empty when the broker matches.

    Each probe connects as the device and tries to read its own lease and to subscribe/publish outside
    its subtree - another asset's lease, and the dynamic-security control topic.
    """
    from cofy.dispatch_protocol.topics import lease_topic

    from .provision import CONTROL_TOPIC

    drift: list[str] = []
    live = [a for a in assets if not a.revoked]
    for asset in assets:
        forbidden = [lease_topic(community, other.name) for other in live if other.name != asset.name]
        forbidden.append(CONTROL_TOPIC)
        drift += await asyncio.to_thread(
            _probe_asset,
            broker.host,
            broker.port,
            community,
            asset,
            forbidden,
            tls=broker.tls,
            ca_cert=broker.ca_cert,
        )
    return drift
