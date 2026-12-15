"""Against a real Mosquitto with the dynamic-security plugin, from `services/mosquitto/test`:
provisioning over the control topic, ACL probes, revocation, drift detection, and the conformance
suite over MQTT. Skipped without COFY_BROKER_TEST_URL (CI's broker-tests job sets it)."""

import asyncio
import os
from collections.abc import Awaitable, Callable

import pytest
import pytest_asyncio
from cofy.dispatch_protocol import CHECKS, Contract, SimulatedRelay, run_conformance
from cofy.dispatch_protocol.messages import ControllerStatus, StatusMessage
from cofy.dispatch_protocol.topics import controller_topic, lease_topic, status_topic

from cofy.integrations.cofy_broker import CofyBrokerSettings
from cofy.integrations.cofy_broker.mqtt import MqttEndpoint, apply_commands, client, control_request, probe
from cofy.integrations.cofy_broker.provision import AssetSpec, provisioning_commands

URL = os.environ.get("COFY_BROKER_TEST_URL", "")  # e.g. mqtt://localhost:1884
BOOTSTRAP_PASSWORD = os.environ.get("COFY_BROKER_TEST_BOOTSTRAP_PASSWORD", "")
pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(not URL or not BOOTSTRAP_PASSWORD, reason="no test broker (COFY_BROKER_TEST_URL)"),
]

HOST, _, PORT = URL.removeprefix("mqtt://").partition(":")
COMMUNITY = "acme"
FALLBACK = {"kind": "power_limit", "percent": 100}


def settings() -> CofyBrokerSettings:
    return CofyBrokerSettings.model_validate(
        {
            "type": "cofy_broker",
            "community": COMMUNITY,
            "host": HOST,
            "port": int(PORT),
            "tls": False,
            "controller_username": "controller",
            "controller_password": {"value": "pw-c"},
            "provisioning_username": "provisioner",
            "provisioning_password": {"value": "pw-p"},
            "bootstrap_client": "bootstrap",
        }
    )


def connect(
    username: str, password: str, will: tuple[str, bytes, bool] | None = None
) -> Callable[[], Awaitable[MqttEndpoint]]:
    async def _connect() -> MqttEndpoint:
        return await MqttEndpoint.connect(
            client(HOST, int(PORT), username, password, tls=False, ca_cert=None, will=will)
        )

    return _connect


ASSETS = [
    AssetSpec(name="pv-1", username="acme.pv-1", password="pw-1"),
    AssetSpec(name="pv-2", username="acme.pv-2", password="pw-2"),
]


async def provision():
    # the first provision goes in as the bootstrap client of the shipped config; after that the
    # provisioner account is the way in. The bootstrap drop is split off: deleting ourselves can
    # cut the connection before the response arrives.
    commands = provisioning_commands(COMMUNITY, ASSETS, ("controller", "pw-c"), ("provisioner", "pw-p"), None)
    try:
        await apply_commands(connect("provisioner", "pw-p"), commands)
    except Exception:
        await apply_commands(connect("bootstrap", BOOTSTRAP_PASSWORD), commands)
        from cofy.integrations.cofy_broker.mqtt import drop_client

        await drop_client(connect("bootstrap", BOOTSTRAP_PASSWORD), "bootstrap")


@pytest_asyncio.fixture(autouse=True)
async def fleet():
    await provision()
    yield


async def test_provision_then_probe_finds_no_drift():
    assert await probe(settings(), COMMUNITY, ASSETS) == []


async def test_a_device_cannot_publish_into_another_assets_subtree():
    from cofy.integrations.cofy_broker.mqtt import _probe_asset
    from cofy.integrations.cofy_broker.provision import CONTROL_TOPIC

    s = settings()
    drift = await asyncio.to_thread(
        _probe_asset,
        s.host,
        s.port,
        COMMUNITY,
        ASSETS[0],
        [lease_topic(COMMUNITY, "pv-2"), CONTROL_TOPIC],
        tls=False,
        ca_cert=None,
    )
    assert drift == [], drift  # subscribing and publishing outside its own subtree is denied


async def test_revoking_a_credential_cuts_the_device_off():
    revoked = [ASSETS[0], AssetSpec(name="pv-2", username="acme.pv-2", password="pw-2", revoked=True)]
    commands = provisioning_commands(COMMUNITY, revoked, ("controller", "pw-c"), ("provisioner", "pw-p"), None)
    await apply_commands(connect("provisioner", "pw-p"), commands)
    drift = await probe(settings(), COMMUNITY, revoked)
    assert drift == [], drift  # the revoked credential is refused, everything else matches
    from aiomqtt.exceptions import MqttConnectError

    with pytest.raises(MqttConnectError):
        await connect("acme.pv-2", "pw-2")()
    await provision()  # restore for the other tests


async def test_drift_is_detected():
    # a hand-edit, as the POC lost a safety rule to: remove pv-1's read of its own lease
    await apply_commands(
        connect("provisioner", "pw-p"),
        [
            {
                "command": "removeRoleACL",
                "rolename": "acme.pv-1",
                "topic": lease_topic(COMMUNITY, "pv-1"),
                "acltype": "subscribeLiteral",
            }
        ],
    )
    drift = await probe(settings(), COMMUNITY, ASSETS)
    assert any("pv-1" in entry for entry in drift), drift
    await provision()  # restore


async def test_control_request_refuses_a_bad_command():
    endpoint = await connect("provisioner", "pw-p")()
    from cofy.integrations.cofy_broker.mqtt import ProvisionError

    with pytest.raises(ProvisionError):
        await control_request(endpoint, [{"command": "noSuchCommand"}])
    await endpoint.disconnect(abrupt=False)


async def test_conformance_suite_over_mqtt():
    controller = connect(
        "controller",
        "pw-c",
        will=(controller_topic(COMMUNITY), ControllerStatus(online=False).model_dump_json().encode(), True),
    )

    def site_pair():
        async def make_site():
            relay = SimulatedRelay(
                COMMUNITY,
                "pv-1",
                FALLBACK,
                connect=connect(
                    "acme.pv-1",
                    "pw-1",
                    will=(
                        status_topic(COMMUNITY, "pv-1"),
                        StatusMessage(online=False).model_dump_json().encode(),
                        True,
                    ),
                ),
            )
            await relay.start()
            return relay

        async def pair():
            # a fresh pair per check, on the one broker: clear the retained messages earlier checks left
            clearer = await controller()
            await clearer.publish(lease_topic(COMMUNITY, "pv-1"), b"", retained=True)
            await clearer.publish(status_topic(COMMUNITY, "pv-1"), b"", retained=True)
            await clearer.disconnect(abrupt=False)
            return controller, make_site

        return pair()

    contract = Contract(community=COMMUNITY, asset="pv-1", fallback=FALLBACK, lease_ttl=1.0)
    passed = await run_conformance(contract, pair=site_pair)
    assert passed == [check.__name__ for check in CHECKS]
