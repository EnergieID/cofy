"""The conformance suite: what a device driver must do to speak the contract.

Every check drives a real site - built by a factory running the device's contract logic - through an
`Endpoint` (the memory broker for the simulated relay, MQTT for a real one) and publishes leases from a
controller endpoint. A failure raises `ConformanceFailure` naming the check. Device integrations run
this suite against their drivers; `CHECKS` is the whole suite, or pass a subset.

Each check gets a fresh pair of factories, so checks cannot leak retained messages into each other.
"""

import asyncio
import datetime as dt
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

from .messages import ControllerStatus, LeaseMessage, StateMessage, StatusMessage
from .topics import controller_topic, lease_topic, state_filter, state_topic, status_filter, status_topic

RECEIVE_TIMEOUT = 5.0
"""How long a check waits for a message that should come."""


class Endpoint(Protocol):
    """One connection to the bus, as the contract needs it."""

    async def publish(
        self, topic: str, payload: bytes, *, qos: int = 1, retained: bool = False, expiry: int | None = None
    ) -> None:
        """Publish; with `expiry`, the broker drops a retained copy after that many seconds (MQTT 5 message expiry)."""
        ...

    async def subscribe(self, topic_filter: str) -> None: ...

    async def receive(self, timeout: float | None = RECEIVE_TIMEOUT) -> tuple[str, bytes]:
        """The next message; raises `TimeoutError` when none arrives within *timeout*."""
        ...

    async def disconnect(self, *, abrupt: bool = True) -> None:
        """Leave: abruptly (the last will is delivered) or cleanly (it is not)."""
        ...


@runtime_checkable
class Site(Protocol):
    """The device side of the contract: connected with a last will set, running its own logic."""

    async def stop(self, *, abrupt: bool = True) -> None: ...

    @property
    def controller_status(self) -> ControllerStatus | None:
        """The last controller status the site received, or None."""
        ...


EndpointFactory = Callable[[], Awaitable[Endpoint]]
SiteFactory = Callable[[], Awaitable[Site]]
PairFactory = Callable[[], Awaitable[tuple[EndpointFactory, SiteFactory]]]
"""A fresh (controller, site) pair of factories per check: `controller()` and `site()` share one bus."""


@dataclass(frozen=True)
class Contract:
    """What one run of the suite speaks about: one community, one asset."""

    community: str
    asset: str
    fallback: dict[str, Any]
    """The state the site falls back to when no lease is alive."""

    lease_ttl: float = 1.0
    """The lease lifetime in seconds, for the expiry check; keep it small, the checks wait it out."""


class ConformanceFailure(AssertionError):
    """A conformance check failed; `check` names it."""

    def __init__(self, check: str, detail: str):
        super().__init__(f"{check}: {detail}")
        self.check = check


def _expect(check: str, condition: bool, detail: str) -> None:
    if not condition:
        raise ConformanceFailure(check, detail)


async def _receive_on(endpoint: Endpoint, topic: str, check: str, timeout: float = RECEIVE_TIMEOUT) -> bytes:
    """The next payload published on *topic*, draining anything else."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while True:
        remaining = deadline - loop.time()
        if remaining <= 0:
            raise ConformanceFailure(check, f"nothing arrived on {topic!r} within {timeout:g} s")
        try:
            received_topic, payload = await endpoint.receive(remaining)
        except TimeoutError:
            raise ConformanceFailure(check, f"nothing arrived on {topic!r} within {timeout:g} s") from None
        if received_topic == topic:
            return payload


async def _next_state(
    endpoint: Endpoint, topic: str, check: str, predicate, timeout: float = RECEIVE_TIMEOUT
) -> StateMessage:
    """The next state message on *topic* for which *predicate* holds, draining the rest."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while True:
        remaining = deadline - loop.time()
        if remaining <= 0:
            raise ConformanceFailure(check, f"no matching state arrived on {topic!r} within {timeout:g} s")
        try:
            received_topic, payload = await endpoint.receive(remaining)
        except TimeoutError:
            raise ConformanceFailure(check, f"no matching state arrived on {topic!r} within {timeout:g} s") from None
        if received_topic == topic:
            try:
                state = StateMessage.model_validate_json(payload)
            except Exception:
                continue
            if predicate(state):
                return state


async def _drain(endpoint: Endpoint, seconds: float) -> list[tuple[str, bytes]]:
    """Everything that arrives within *seconds*, for 'nothing else happened' assertions."""
    received: list[tuple[str, bytes]] = []
    loop = asyncio.get_running_loop()
    deadline = loop.time() + seconds
    while True:
        remaining = deadline - loop.time()
        if remaining <= 0:
            return received
        try:
            received.append(await endpoint.receive(remaining))
        except TimeoutError:
            return received


async def _subscribe_reports(endpoint: Endpoint, community: str) -> None:
    """Subscribe to every asset's state and status of a community - the two filters the controller reads."""
    await endpoint.subscribe(state_filter(community))
    await endpoint.subscribe(status_filter(community))


def _target(percent: float) -> dict[str, Any]:
    return {"kind": "power_limit", "percent": percent}


async def _lease(contract: Contract, seq: int, percent: float | None, ttl: float, now: dt.datetime) -> bytes:
    message = (
        LeaseMessage(seq=seq, target=_target(percent), until=now + dt.timedelta(seconds=ttl), reason="conformance")
        if percent is not None
        else LeaseMessage.release(seq, now)
    )
    return message.model_dump_json().encode()


async def lease_is_applied(contract: Contract, controller: EndpointFactory, site: SiteFactory, now) -> str:
    check = "lease_is_applied"
    c = await controller()
    s = await site()
    try:
        await _subscribe_reports(c, contract.community)
        await c.publish(
            lease_topic(contract.community, contract.asset),
            await _lease(contract, 1, 0, 30, now()),
            retained=True,
            expiry=30,
        )
        state = await _next_state(c, state_topic(contract.community, contract.asset), check, lambda m: m.seq == 1)
        _expect(
            check,
            state.applied == _target(0) and state.control_active,
            f"the site applied {state.model_dump(mode='json')}, not the lease's target",
        )
    finally:
        await s.stop()
        await c.disconnect()
    return check


async def seq_is_a_fence(contract: Contract, controller: EndpointFactory, site: SiteFactory, now) -> str:
    check = "seq_is_a_fence"
    c = await controller()
    s = await site()
    lease = lease_topic(contract.community, contract.asset)
    state = state_topic(contract.community, contract.asset)
    try:
        await _subscribe_reports(c, contract.community)
        await c.publish(lease, await _lease(contract, 2, 0, 30, now()), retained=True, expiry=30)
        first = await _next_state(c, state, check, lambda m: m.seq == 2)
        _expect(
            check, first.applied == _target(0), f"the site applied {first.model_dump(mode='json')}, not seq 2's target"
        )
        # a lower and an equal seq are a replayed or stale command: ignored
        await c.publish(lease, await _lease(contract, 1, 50, 30, now()), retained=True, expiry=30)
        await c.publish(lease, await _lease(contract, 2, 50, 30, now()), retained=True, expiry=30)
        quiet = await _drain(c, 0.3)
        stale = [
            StateMessage.model_validate_json(payload) for topic, payload in quiet if topic == state and _parses(payload)
        ]
        _expect(
            check, all(message.applied != _target(50) for message in stale), "the site applied a lower or equal seq"
        )
        await c.publish(lease, await _lease(contract, 3, 25, 30, now()), retained=True, expiry=30)
        last = await _next_state(c, state, check, lambda m: m.seq == 3)
        _expect(
            check, last.applied == _target(25), f"the site applied {last.model_dump(mode='json')}, not seq 3's target"
        )
    finally:
        await s.stop()
        await c.disconnect()
    return check


def _parses(payload: bytes) -> bool:
    try:
        StateMessage.model_validate_json(payload)
    except Exception:
        return False
    return True


async def expired_lease_falls_back(contract: Contract, controller: EndpointFactory, site: SiteFactory, now) -> str:
    check = "expired_lease_falls_back"
    c = await controller()
    s = await site()
    state = state_topic(contract.community, contract.asset)
    try:
        await _subscribe_reports(c, contract.community)
        await c.publish(
            lease_topic(contract.community, contract.asset),
            await _lease(contract, 1, 0, contract.lease_ttl, now()),
            retained=True,
            expiry=int(contract.lease_ttl),
        )
        applied = await _next_state(c, state, check, lambda m: m.applied == _target(0))
        _expect(check, applied.control_active, "the lease was not active when applied")
        # the site's own monotonic timer - not the wall clock, not the broker's retained copy - ends the lease
        fallen = await _next_state(
            c, state, check, lambda m: m.applied == contract.fallback, timeout=contract.lease_ttl + RECEIVE_TIMEOUT
        )
        _expect(
            check,
            not fallen.control_active,
            f"after expiry the site reports {fallen.model_dump(mode='json')}, not its fallback",
        )
    finally:
        await s.stop()
        await c.disconnect()
    return check


async def release_falls_back_immediately(
    contract: Contract, controller: EndpointFactory, site: SiteFactory, now
) -> str:
    check = "release_falls_back_immediately"
    c = await controller()
    s = await site()
    lease = lease_topic(contract.community, contract.asset)
    state = state_topic(contract.community, contract.asset)
    try:
        await _subscribe_reports(c, contract.community)
        await c.publish(lease, await _lease(contract, 1, 0, 30, now()), retained=True, expiry=30)
        await _next_state(c, state, check, lambda m: m.applied == _target(0))
        await c.publish(lease, await _lease(contract, 2, None, 30, now()), retained=True, expiry=30)
        released = await _next_state(c, state, check, lambda m: m.seq == 2 and m.applied == contract.fallback)
        _expect(
            check, not released.control_active, f"after a release the site reports {released.model_dump(mode='json')}"
        )
    finally:
        await s.stop()
        await c.disconnect()
    return check


async def retained_lease_survives_reconnect(
    contract: Contract, controller: EndpointFactory, site: SiteFactory, now
) -> str:
    check = "retained_lease_survives_reconnect"
    c = await controller()
    lease = lease_topic(contract.community, contract.asset)
    state = state_topic(contract.community, contract.asset)
    status = status_topic(contract.community, contract.asset)
    try:
        await _subscribe_reports(c, contract.community)
        await c.publish(lease, await _lease(contract, 1, 0, 30, now()), retained=True, expiry=30)
        s1 = await site()
        applied = await _next_state(c, state, check, lambda m: m.applied == _target(0))
        _expect(check, applied.control_active, "the lease was not applied before the disconnect")
        # an abrupt disconnect delivers the site's last will: the controller sees it offline
        await s1.stop(abrupt=True)
        offline = StatusMessage.model_validate_json(await _receive_on(c, status, check))
        _expect(check, not offline.online, "the site's last will did not mark it offline")
        # a reconnecting site gets the retained lease again and keeps following it
        s2 = await site()
        try:
            reapplied = await _next_state(c, state, check, lambda m: m.seq == 1 and m.applied == _target(0))
            _expect(
                check, reapplied.control_active, f"after reconnect the site reports {reapplied.model_dump(mode='json')}"
            )
        finally:
            await s2.stop()
    finally:
        await c.disconnect()
    return check


async def controller_will_tells_sites(contract: Contract, controller: EndpointFactory, site: SiteFactory, now) -> str:
    check = "controller_will_tells_sites"
    s = await site()
    c = await controller()
    topic = controller_topic(contract.community)
    try:
        await c.publish(
            topic, ControllerStatus(online=True, version="conformance").model_dump_json().encode(), retained=True
        )
        for _ in range(50):
            if s.controller_status is not None and s.controller_status.online:
                break
            await asyncio.sleep(0.05)
        _expect(
            check,
            s.controller_status is not None and s.controller_status.online,
            "the site never saw the controller online",
        )
        await c.disconnect(abrupt=True)
        for _ in range(50):
            if s.controller_status is not None and not s.controller_status.online:
                break
            await asyncio.sleep(0.05)
        _expect(
            check,
            s.controller_status is not None and not s.controller_status.online,
            "the controller's last will did not tell the site it is offline",
        )
    finally:
        await s.stop()
    return check


CHECKS: tuple = (
    lease_is_applied,
    seq_is_a_fence,
    expired_lease_falls_back,
    release_falls_back_immediately,
    retained_lease_survives_reconnect,
    controller_will_tells_sites,
)
"""The whole suite, in the order it runs."""


async def run_conformance(
    contract: Contract,
    *,
    pair: PairFactory,
    checks: Sequence = CHECKS,
    now: Callable[[], dt.datetime] | None = None,
) -> list[str]:
    """Run *checks*, each against a fresh pair from *pair*, and return the checks that passed, in order.

    The first failure raises `ConformanceFailure`.
    """
    now = now or (lambda: dt.datetime.now(dt.UTC))
    passed = []
    for check in checks:
        controller, site = await pair()
        await check(contract, controller, site, now)
        passed.append(check.__name__)
    return passed
