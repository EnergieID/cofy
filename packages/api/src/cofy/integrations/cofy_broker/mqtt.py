"""MQTT plumbing for the broker integration: one v5 client factory, the conformance `Endpoint` over it,
and the dynamic-security control channel. Needs `cofy-api[broker]` (aiomqtt); imported lazily by the
integration so the types register without the extra."""

import asyncio
import contextlib
import json
import logging
import ssl
from collections.abc import Awaitable, Callable
from typing import Any

import aiomqtt
from cofy.dispatch_protocol import NotAuthorizedError
from paho.mqtt.packettypes import PacketTypes
from paho.mqtt.properties import Properties

logger = logging.getLogger(__name__)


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
            # the last will, without the TCP connection being dropped under the client. This goes through
            # paho's private attribute (aiomqtt 2.5 wraps it as Client._client) - if that ever changes, say
            # so loudly rather than silently falling back to a clean disconnect that skips the will
            from paho.mqtt.reasoncodes import ReasonCode

            try:
                self._client._client.disconnect(reasoncode=ReasonCode(PacketTypes.DISCONNECT, identifier=0x04))
            except Exception:
                logger.warning("abrupt disconnect failed; the last will was not sent with a reason code", exc_info=True)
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
    while True:
        # a stray retained message on the response topic must not fail the request
        response_topic, payload = await endpoint.receive(timeout)
        if response_topic == RESPONSE_TOPIC:
            break
    try:
        responses = json.loads(payload).get("responses", [])
    except json.JSONDecodeError as error:
        raise ProvisionError(f"unparseable control response: {payload!r}") from error
    if not isinstance(responses, list):
        raise ProvisionError(f"unexpected control response: {payload!r}")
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


def _probe_client(
    host: str,
    port: int,
    username: str,
    password: str,
    *,
    connect_allowed: bool,
    subs: dict[str, bool],
    pubs: dict[str, bool],
    tls: bool,
    ca_cert: str | None,
    timeout: float = 10.0,
) -> list[str]:
    """Connect as one account with a raw paho v5 client (aiomqtt hides broker reason codes) and check
    every entry of *subs* (topic or filter -> must be allowed) and *pubs* (topic -> must be allowed).

    Returns the drift found. `connect_allowed=False` expects the credential refused at connect.
    """
    import threading

    import paho.mqtt.client as paho

    events: dict[str, Any] = {}
    labels: dict[int, tuple[str, str]] = {}
    done = threading.Event()
    expected = 1 + len(subs) + len(pubs)

    client_ = paho.Client(callback_api_version=paho.CallbackAPIVersion.VERSION2, protocol=paho.MQTTv5)
    if tls:
        client_.tls_set_context(tls_context(ca_cert))
    client_.username_pw_set(username, password)

    def on_connect(client, userdata, flags, reason_code, properties):
        events["connect"] = reason_code
        if reason_code.is_failure:
            done.set()
            return
        for topic in subs:
            _, mid = client.subscribe(topic, qos=0)
            labels[mid] = ("subscribe", topic)
        for topic in pubs:
            info = client.publish(topic, b"{}", qos=1)
            labels[info.mid] = ("publish", topic)

    def on_subscribe(client, userdata, mid, reason_codes, properties):
        kind, topic = labels[mid]
        events[f"{kind} {topic}"] = reason_codes[0] if isinstance(reason_codes, list) else reason_codes
        if len(events) >= expected:
            done.set()

    def on_publish(client, userdata, mid, reason_code, properties):
        kind, topic = labels[mid]
        events[f"{kind} {topic}"] = reason_code
        if len(events) >= expected:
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
        return [f"{username}: no answer from the broker"]
    if connect_rc.is_failure:
        return [] if not connect_allowed else [f"{username}: credential refused ({connect_rc})"]
    if not connect_allowed:
        return [f"{username}: revoked credential still accepted"]
    for topic, allowed in subs.items():
        rc = events.get(f"subscribe {topic}")
        if rc is None:
            drift.append(f"{username}: no answer for subscribing to {topic!r}")
        elif rc.is_failure and allowed:
            drift.append(f"{username}: may not subscribe to {topic!r} ({rc})")
        elif not rc.is_failure and not allowed:
            drift.append(f"{username}: may subscribe to {topic!r}")
    for topic, allowed in pubs.items():
        rc = events.get(f"publish {topic}")
        if rc is None:
            drift.append(f"{username}: no answer for publishing into {topic!r}")
        elif rc.is_failure and allowed:
            drift.append(f"{username}: may not publish into {topic!r} ({rc})")
        elif not rc.is_failure and not allowed:
            drift.append(f"{username}: may publish into {topic!r}")
    return drift


def _probe_asset(
    host: str,
    port: int,
    community: str,
    asset,
    forbidden: list[str],
    forbidden_subscribes: list[str],
    *,
    tls: bool,
    ca_cert: str | None,
) -> list[str]:
    """One asset's live ACLs: it may read its own lease and the controller's status and write its own
    state/status; everything in *forbidden* (subscribe and publish) and *forbidden_subscribes* must be denied."""
    from cofy.dispatch_protocol.topics import controller_topic, lease_topic, state_topic, status_topic

    subs = {lease_topic(community, asset.name): True, controller_topic(community): True}
    subs.update({topic: False for topic in forbidden})
    subs.update({topic: False for topic in forbidden_subscribes})
    pubs = {state_topic(community, asset.name): True, status_topic(community, asset.name): True}
    pubs.update({topic: False for topic in forbidden})
    return _probe_client(
        host,
        port,
        asset.username,
        asset.password,
        connect_allowed=not asset.revoked,
        subs=subs,
        pubs=pubs,
        tls=tls,
        ca_cert=ca_cert,
    )


async def list_clients(endpoint: MqttEndpoint) -> list[str]:
    """The broker's live clients, via the control topic."""
    responses = await control_request(endpoint, [{"command": "listClients"}])
    data = responses[0].get("data") if responses else None
    clients = data.get("clients") if isinstance(data, dict) else None
    if not isinstance(clients, list):
        raise ProvisionError(f"unexpected listClients response: {responses!r}")
    return [str(username) for username in clients]


async def drop_stale_clients(connect: Connect, community: str, keep: set[str]) -> list[str]:
    """Delete every device client of the community that the fleet no longer holds - a deleted asset's
    credential must not outlive the asset. Returns the dropped usernames."""
    from .provision import stale_client_commands

    endpoint = await connect()
    try:
        live = await list_clients(endpoint)
    finally:
        with contextlib.suppress(Exception):
            await endpoint.disconnect(abrupt=False)
    commands = stale_client_commands(community, keep, live)
    if not commands:
        return []
    await apply_commands(connect, commands)
    return [command["username"] for command in commands if command["command"] == "deleteClient"]


def _plain(secret_or_str: Any) -> str:
    """A password as plain text: integrations hold revealed strings, settings objects hold a Secret."""
    if isinstance(secret_or_str, str):
        return secret_or_str
    value = getattr(secret_or_str, "value", None)
    if value is None:
        raise ProvisionError("the account's password is stored encrypted; probe with the decryption key in context")
    return value.get_secret_value() if hasattr(value, "get_secret_value") else str(value)


async def probe(broker, community: str, assets: list) -> list[str]:
    """Verify the live broker against the fleet; empty when it matches.

    Per asset, connect as the device and check its subtree is its own: read of its lease and the
    controller status allowed, subscribe/publish into other assets' lease/state/status, wildcard filters,
    and the control topic denied. Then the two COFY accounts: the controller may publish leases and read
    reports but not drive the control topic, the provisioner only the control topic. Finally the client
    list: no device client may exist that the fleet does not hold.
    """
    from cofy.dispatch_protocol.topics import (
        controller_topic,
        lease_filter,
        lease_topic,
        state_filter,
        state_topic,
        status_filter,
        status_topic,
    )

    from .provision import CONTROL_TOPIC, RESPONSE_TOPIC, device_username, stale_client_commands

    drift: list[str] = []
    live = [a for a in assets if not a.revoked]
    for asset in assets:
        forbidden = [
            t
            for other in live
            if other.name != asset.name
            for t in (
                lease_topic(community, other.name),
                state_topic(community, other.name),
                status_topic(community, other.name),
            )
        ]
        forbidden.append(CONTROL_TOPIC)
        forbidden_subscribes = [
            f"cofy/{community}/#",
            lease_filter(community),
            state_filter(community),
            status_filter(community),
        ]
        drift += await asyncio.to_thread(
            _probe_asset,
            broker.host,
            broker.port,
            community,
            asset,
            forbidden,
            forbidden_subscribes,
            tls=broker.tls,
            ca_cert=broker.ca_cert,
        )
    # the COFY accounts' scopes
    first = live[0].name if live else "none"
    controller_subs = {state_filter(community): True, status_filter(community): True, controller_topic(community): True}
    controller_pubs = {lease_topic(community, first): True, CONTROL_TOPIC: False, state_topic(community, first): False}
    drift += await asyncio.to_thread(
        _probe_client,
        broker.host,
        broker.port,
        broker.controller_username,
        _plain(broker.controller_password),
        connect_allowed=True,
        subs=controller_subs,
        pubs=controller_pubs,
        tls=broker.tls,
        ca_cert=broker.ca_cert,
    )
    provisioner_subs = {RESPONSE_TOPIC: True, state_filter(community): False}
    provisioner_pubs = {CONTROL_TOPIC: True, lease_topic(community, first): False, state_topic(community, first): False}
    drift += await asyncio.to_thread(
        _probe_client,
        broker.host,
        broker.port,
        broker.provisioning_username,
        _plain(broker.provisioning_password),
        connect_allowed=True,
        subs=provisioner_subs,
        pubs=provisioner_pubs,
        tls=broker.tls,
        ca_cert=broker.ca_cert,
    )

    # the client list: no device client outside the fleet
    async def connect_provisioner() -> MqttEndpoint:
        return await MqttEndpoint.connect(
            client(
                broker.host,
                broker.port,
                broker.provisioning_username,
                _plain(broker.provisioning_password),
                tls=broker.tls,
                ca_cert=broker.ca_cert,
            )
        )

    endpoint = await connect_provisioner()
    try:
        live_clients = await list_clients(endpoint)
    finally:
        with contextlib.suppress(Exception):
            await endpoint.disconnect(abrupt=False)
    keep = (
        {device_username(community, a.name) for a in live}
        | {a.username for a in assets}
        | {broker.controller_username, broker.provisioning_username}
    )
    for command in stale_client_commands(community, keep, live_clients):
        if command["command"] == "deleteClient":
            drift.append(f"unknown device client {command['username']!r} at the broker")
    return drift
