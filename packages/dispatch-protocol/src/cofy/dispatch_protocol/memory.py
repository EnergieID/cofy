"""An in-memory bus with the MQTT semantics the contract relies on, and the simulated relay over it.

`MemoryBroker` keeps retained messages (with their expiry), wildcard subscriptions, last wills and
per-client ACLs, so the conformance suite and the demo run with no broker process. `SimulatedRelay` is
the demo's device: it applies the newest lease by seq and falls back when the lease expires on its own
monotonic timer, the rule the contract gives site devices without a trustworthy clock.
"""

import asyncio
import datetime as dt
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

from pydantic import ValidationError

from .messages import ControllerStatus, LeaseMessage, StateMessage, StatusMessage
from .topics import controller_topic, lease_topic, status_topic

logger = logging.getLogger(__name__)

READ = "read"
WRITE = "write"
READWRITE = "readwrite"


class AuthError(Exception):
    """The credentials were refused."""


class NotAuthorizedError(Exception):
    """The ACLs refuse this publish or subscription."""


def _matches(filter_: str, topic: str) -> bool:
    """MQTT topic-filter matching: `+` one level, `#` the rest."""
    parts = filter_.split("/")
    levels = topic.split("/")
    for index, part in enumerate(parts):
        if part == "#":
            return True
        if index >= len(levels):
            return False
        if part != "+" and part != levels[index]:
            return False
    return len(parts) == len(levels)


class MemoryBroker:
    """The bus: credentials, ACLs and retained messages, in memory."""

    def __init__(self) -> None:
        self.credentials: dict[str, str] = {}
        self.acls: dict[str, list[tuple[str, str]]] = {}
        self._retained: dict[str, tuple[bytes, float]] = {}  # topic -> (payload, expiry as a monotonic deadline)
        self._subscribers: list[tuple[asyncio.Queue, str, str]] = []  # (queue, filter, username)
        self._endpoints: list[MemoryEndpoint] = []

    def _authorized(self, username: str, topic: str, access: str) -> bool:
        return any(
            _matches(filter_, topic) and (rule in (READWRITE, access)) for filter_, rule in self.acls.get(username, [])
        )

    async def connect(
        self,
        username: str,
        password: str,
        *,
        will: tuple[str, bytes] | None = None,
        clean: bool = True,
    ) -> "MemoryEndpoint":
        """Connect as *username*; the will is published if the connection drops abruptly."""
        if self.credentials.get(username) != password:
            raise AuthError(f"the broker refused {username!r}")
        endpoint = MemoryEndpoint(self, username, will)
        self._endpoints.append(endpoint)
        return endpoint

    def revoke(self, username: str) -> None:
        """Revoke a credential: the next connect is refused and the live one is dropped."""
        self.credentials.pop(username, None)
        for endpoint in [e for e in self._endpoints if e.username == username]:
            endpoint._closed = True

    def _publish(self, username: str, topic: str, payload: bytes, retained: bool, expiry: int | None) -> None:
        if not self._authorized(username, topic, WRITE):
            raise NotAuthorizedError(f"{username!r} may not publish to {topic!r}")
        if retained:
            deadline = time.monotonic() + expiry if expiry is not None else time.monotonic() + 10**9
            self._retained[topic] = (payload, deadline)
        for queue, filter_, subscriber in list(self._subscribers):
            if (subscriber == username or self._authorized(subscriber, topic, READ)) and _matches(filter_, topic):
                queue.put_nowait((topic, payload))

    def _disconnect(self, endpoint: "MemoryEndpoint", abrupt: bool) -> None:
        endpoint._closed = True
        self._subscribers[:] = [s for s in self._subscribers if s[0] is not endpoint._queue]
        if abrupt and endpoint._will is not None:
            topic, payload = endpoint._will
            # the will bypasses the ACL check of the disconnecting client: the broker publishes it
            for queue, filter_, subscriber in list(self._subscribers):
                if _matches(filter_, topic) and (
                    subscriber == endpoint.username or self._authorized(subscriber, topic, READ)
                ):
                    queue.put_nowait((topic, payload))
            # wills are not retained


class MemoryEndpoint:
    """One connection to a `MemoryBroker`, as the conformance suite's `Endpoint`."""

    def __init__(self, broker: MemoryBroker, username: str, will: tuple[str, bytes] | None):
        self._broker = broker
        self.username = username
        self._will = will
        self._queue: asyncio.Queue[tuple[str, bytes]] = asyncio.Queue()
        self._closed = False

    @property
    def connected(self) -> bool:
        return not self._closed

    async def publish(
        self, topic: str, payload: bytes, *, qos: int = 1, retained: bool = False, expiry: int | None = None
    ) -> None:
        if self._closed:
            raise ConnectionError("disconnected")
        self._broker._publish(self.username, topic, payload, retained, expiry)

    async def subscribe(self, topic_filter: str) -> None:
        if self._closed:
            raise ConnectionError("disconnected")
        # as mosquitto does it: an ACL pattern must match the subscription filter itself
        if not any(
            _matches(rule_filter, topic_filter) and (rule in (READWRITE, READ))
            for rule_filter, rule in self._broker.acls.get(self.username, [])
        ):
            raise NotAuthorizedError(f"{self.username!r} may not subscribe to {topic_filter!r}")
        self._broker._subscribers.append((self._queue, topic_filter, self.username))
        # retained messages the filter matches are delivered on subscribe, as MQTT does
        now = time.monotonic()
        for topic, (payload, deadline) in list(self._broker._retained.items()):
            if deadline > now and _matches(topic_filter, topic):
                self._queue.put_nowait((topic, payload))

    async def receive(self, timeout: float | None = 5.0) -> tuple[str, bytes]:
        if timeout is None:
            return await self._queue.get()
        return await asyncio.wait_for(self._queue.get(), timeout)

    async def disconnect(self, *, abrupt: bool = True) -> None:
        self._broker._disconnect(self, abrupt)


class SimulatedRelay:
    """The demo's device: speaks the contract over any `Endpoint` factory.

    Applies the lease with the highest seq it has seen, releases on `target: null`, and falls back by
    itself when a lease expires - measured from receipt on a monotonic clock, never by comparing wall
    clocks.
    """

    def __init__(
        self,
        community: str,
        asset: str,
        fallback: dict[str, Any],
        connect: Callable[[], Awaitable[Any]],
    ):
        self._community = community
        self._asset = asset
        self._fallback = fallback
        self._connect = connect
        self._endpoint: Any = None
        self._task: asyncio.Task | None = None
        self._seq = 0
        self._applied: dict[str, Any] = fallback
        self._control_active = False
        self._lease_deadline: float | None = None
        self._controller_status: ControllerStatus | None = None

    @property
    def controller_status(self) -> ControllerStatus | None:
        return self._controller_status

    async def start(self) -> None:
        """Connect (the factory sets the last will), subscribe, announce online, and run the device loop."""
        self._endpoint = await self._connect()
        await self._endpoint.subscribe(lease_topic(self._community, self._asset))
        await self._endpoint.subscribe(controller_topic(self._community))
        await self._endpoint.publish(
            status_topic(self._community, self._asset),
            StatusMessage(online=True, versions={"relay": "sim-1"}).model_dump_json().encode(),
            retained=True,
        )
        self._task = asyncio.create_task(self._run())

    async def stop(self, *, abrupt: bool = True) -> None:
        if self._task is not None:
            self._task.cancel()
        if self._endpoint is not None:
            await self._endpoint.disconnect(abrupt=abrupt)

    async def _run(self) -> None:
        loop = asyncio.get_running_loop()
        while True:
            timeout = None if self._lease_deadline is None else max(0.0, self._lease_deadline - loop.time())
            try:
                topic, payload = await self._endpoint.receive(timeout)
            except TimeoutError:
                await self._apply(self._fallback, control_active=False, deadline=None)
                continue
            if topic == lease_topic(self._community, self._asset):
                try:
                    lease = LeaseMessage.model_validate_json(payload)
                except ValidationError:
                    logger.warning("Dropping a malformed lease on %s", topic, exc_info=True)
                    continue
                await self._on_lease(lease, loop)
            elif topic == controller_topic(self._community):
                try:
                    self._controller_status = ControllerStatus.model_validate_json(payload)
                except ValidationError:
                    logger.warning("Dropping a malformed controller status on %s", topic, exc_info=True)

    async def _on_lease(self, lease: LeaseMessage, loop: asyncio.AbstractEventLoop) -> None:
        if lease.seq <= self._seq:
            return  # replayed or stale: the fence holds
        self._seq = lease.seq
        if lease.target is None:
            await self._apply(self._fallback, control_active=False, deadline=None)
            return
        # expiry measured from receipt on a monotonic timer; `until` is for people
        lifetime = (lease.until - dt.datetime.now(dt.UTC)).total_seconds()
        await self._apply(lease.target, control_active=True, deadline=loop.time() + max(0.0, lifetime))

    async def _apply(self, target: dict[str, Any], *, control_active: bool, deadline: float | None) -> None:
        self._lease_deadline = deadline
        self._applied = target
        self._control_active = control_active
        await self._endpoint.publish(
            f"cofy/{self._community}/{self._asset}/state",
            StateMessage(seq=self._seq, applied=target, control_active=control_active).model_dump_json().encode(),
        )
