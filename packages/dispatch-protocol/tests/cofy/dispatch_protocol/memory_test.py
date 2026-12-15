"""The memory broker's MQTT semantics, and the simulated relay's device-side rules."""

import datetime as dt

import pytest

from cofy.dispatch_protocol.memory import AuthError, MemoryBroker, NotAuthorizedError, SimulatedRelay, _matches
from cofy.dispatch_protocol.messages import LeaseMessage, StateMessage, StatusMessage
from cofy.dispatch_protocol.topics import lease_topic, status_topic

FALLBACK = {"kind": "power_limit", "percent": 100}
TARGET = {"kind": "power_limit", "percent": 0}


def broker_with_device(community="acme", asset="pv-1"):
    broker = MemoryBroker()
    broker.credentials["controller"] = "pw-c"
    broker.credentials["pv-1"] = "pw-d"
    broker.acls["controller"] = [
        ("cofy/acme/+/#", "read"),
        ("cofy/acme/+/lease", "write"),
        ("cofy/acme/controller", "write"),
    ]
    broker.acls["pv-1"] = [
        (lease_topic(community, asset), "read"),
        (f"cofy/{community}/controller", "read"),
        (f"cofy/{community}/{asset}/state", "write"),
        (status_topic(community, asset), "write"),
    ]
    return broker


def test_matches():
    assert _matches("cofy/acme/+/state", "cofy/acme/pv-1/state")
    assert _matches("cofy/acme/#", "cofy/acme/pv-1/state")
    assert not _matches("cofy/acme/+/state", "cofy/acme/pv-1/lease")
    assert not _matches("cofy/acme/+", "cofy/acme/pv-1/state")


@pytest.mark.asyncio
async def test_wrong_credentials_refused():
    broker = broker_with_device()
    with pytest.raises(AuthError):
        await broker.connect("pv-1", "wrong")


@pytest.mark.asyncio
async def test_acl_denies_publish_into_another_subtree():
    broker = broker_with_device()
    broker.credentials["other"] = "pw-o"
    broker.acls["other"] = [
        (lease_topic("acme", "other"), "read"),
        ("cofy/acme/other/state", "write"),
        (status_topic("acme", "other"), "write"),
    ]
    device = await broker.connect("other", "pw-o")
    with pytest.raises(NotAuthorizedError):
        await device.publish(lease_topic("acme", "pv-1"), b"{}", retained=True)
    with pytest.raises(NotAuthorizedError):
        await device.subscribe(lease_topic("acme", "pv-1"))


@pytest.mark.asyncio
async def test_revocation_cuts_the_device_off():
    broker = broker_with_device()
    device = await broker.connect("pv-1", "pw-d")
    broker.revoke("pv-1")
    with pytest.raises(ConnectionError):
        await device.publish("cofy/acme/pv-1/state", b"{}")
    with pytest.raises(AuthError):
        await broker.connect("pv-1", "pw-d")


@pytest.mark.asyncio
async def test_retained_and_will():
    broker = broker_with_device()
    controller = await broker.connect("controller", "pw-c")
    await controller.subscribe("cofy/acme/+/#")
    await controller.publish(lease_topic("acme", "pv-1"), b'{"v":1}', retained=True, expiry=60)
    # a late subscriber still gets the retained message
    late = await broker.connect("controller", "pw-c")
    await late.subscribe("cofy/acme/+/lease")
    assert (await late.receive())[1] == b'{"v":1}'
    # an abrupt disconnect delivers the will
    device = await broker.connect(
        "pv-1", "pw-d", will=(status_topic("acme", "pv-1"), StatusMessage(online=False).model_dump_json().encode())
    )
    await device.disconnect(abrupt=True)
    while True:
        topic, payload = await controller.receive()
        if topic == status_topic("acme", "pv-1"):
            break
    assert StatusMessage.model_validate_json(payload).online is False
    # a clean disconnect does not
    device2 = await broker.connect(
        "pv-1", "pw-d", will=(status_topic("acme", "pv-1"), StatusMessage(online=False).model_dump_json().encode())
    )
    await device2.disconnect(abrupt=False)
    with pytest.raises(TimeoutError):
        await controller.receive(0.2)


@pytest.mark.asyncio
async def test_relay_applies_expires_and_fences():
    broker = broker_with_device()
    controller = await broker.connect("controller", "pw-c")
    await controller.subscribe("cofy/acme/+/#")
    relay = SimulatedRelay(
        "acme",
        "pv-1",
        FALLBACK,
        connect=lambda: broker.connect(
            "pv-1",
            "pw-d",
            will=(status_topic("acme", "pv-1"), StatusMessage(online=False).model_dump_json().encode()),
        ),
    )
    await relay.start()
    now = dt.datetime.now(dt.UTC)
    lease = LeaseMessage(seq=1, target=TARGET, until=now + dt.timedelta(seconds=30))
    await controller.publish(lease_topic("acme", "pv-1"), lease.model_dump_json().encode(), retained=True, expiry=30)
    topic, payload = await controller.receive()
    # skip the relay's online status, take the state
    while topic != "cofy/acme/pv-1/state":
        topic, payload = await controller.receive()
    state = StateMessage.model_validate_json(payload)
    assert state.applied == TARGET and state.seq == 1 and state.control_active
    # a stale seq is ignored: no state message follows (the controller's own retained publish aside)
    stale = LeaseMessage(seq=1, target=FALLBACK, until=now + dt.timedelta(seconds=30))
    await controller.publish(lease_topic("acme", "pv-1"), stale.model_dump_json().encode(), retained=True, expiry=30)
    while True:
        try:
            topic, payload = await controller.receive(0.2)
        except TimeoutError:
            break
        if topic == "cofy/acme/pv-1/state":
            raise AssertionError(f"the relay applied a stale seq: {payload!r}")
    await relay.stop()


@pytest.mark.asyncio
async def test_a_malformed_lease_does_not_kill_the_relay():
    broker = broker_with_device()
    controller = await broker.connect("controller", "pw-c")
    await controller.subscribe("cofy/acme/+/#")
    relay = SimulatedRelay("acme", "pv-1", FALLBACK, connect=lambda: broker.connect("pv-1", "pw-d"))
    await relay.start()
    await controller.publish(lease_topic("acme", "pv-1"), b"not json at all", retained=True, expiry=30)
    # a valid lease afterwards is still applied: the malformed one was dropped, not fatal
    now = dt.datetime.now(dt.UTC)
    lease = LeaseMessage(seq=1, target=TARGET, until=now + dt.timedelta(seconds=30))
    await controller.publish(lease_topic("acme", "pv-1"), lease.model_dump_json().encode(), retained=True, expiry=30)
    while True:
        topic, payload = await controller.receive(1.0)
        if topic == "cofy/acme/pv-1/state":
            break
    state = StateMessage.model_validate_json(payload)
    assert state.applied == TARGET and state.seq == 1 and state.control_active
    await relay.stop()
