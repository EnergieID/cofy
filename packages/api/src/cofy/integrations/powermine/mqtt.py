"""The MQTT client for listening to the legacy broker: TLS with certificate verification, MQTT 5.

Deliberately smaller than `cofy_broker`'s endpoint: the shadow listener only subscribes and receives -
it never publishes, so it needs no will, no reason-code probing. Needs `cofy-api[powermine]` (aiomqtt)."""

import asyncio
import ssl
from collections.abc import Awaitable, Callable

import aiomqtt


def tls_context(ca_cert: str | None) -> ssl.SSLContext:
    """An SSL context that verifies the broker's certificate; *ca_cert* is the PEM of the CA, None for the system's."""
    context = ssl.create_default_context(cadata=ca_cert)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return context


def client(host: str, port: int, username: str, password: str, *, tls: bool, ca_cert: str | None) -> aiomqtt.Client:
    """An MQTT 5 client, TLS with certificate verification when *tls*."""
    import logging

    kwargs: dict = {"protocol": aiomqtt.ProtocolVersion.V5}
    if tls:
        kwargs["tls_context"] = tls_context(ca_cert)
    else:
        logging.getLogger(__name__).warning("powermine without TLS: plaintext MQTT is for local development only")
    return aiomqtt.Client(host, port, username=username, password=password, **kwargs)


class ListenEndpoint:
    """One connection to the broker as a read-only listener: subscribe and receive, never publish."""

    def __init__(self, mqtt_client: aiomqtt.Client):
        self._client = mqtt_client

    @classmethod
    async def connect(cls, mqtt_client: aiomqtt.Client) -> "ListenEndpoint":
        endpoint = cls(mqtt_client)
        await mqtt_client.__aenter__()
        return endpoint

    async def subscribe(self, topic_filter: str) -> None:
        await self._client.subscribe(topic_filter)

    async def receive(self, timeout: float | None = 5.0) -> tuple[str, bytes]:
        message = await asyncio.wait_for(anext(self._client.messages), timeout)
        return str(message.topic), bytes(message.payload)

    async def disconnect(self) -> None:
        await self._client.__aexit__(None, None, None)


Connect = Callable[[], Awaitable[ListenEndpoint]]
