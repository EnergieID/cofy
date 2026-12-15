"""The whole conformance suite against the simulated relay over the memory broker - the suite device
integrations run against their own drivers."""

import pytest

from cofy.dispatch_protocol import CHECKS, ConformanceFailure, Contract, MemoryBroker, SimulatedRelay, run_conformance
from cofy.dispatch_protocol.messages import StatusMessage
from cofy.dispatch_protocol.topics import status_topic

FALLBACK = {"kind": "power_limit", "percent": 100}


def pair(contract: Contract):
    """A fresh controller/site pair on a fresh broker, as run_conformance takes per check."""
    broker = MemoryBroker()
    broker.credentials["controller"] = "pw-c"
    broker.acls["controller"] = [
        ("cofy/acme/+/#", "read"),
        ("cofy/acme/+/lease", "write"),
        ("cofy/acme/controller", "write"),
    ]

    async def controller():
        from cofy.dispatch_protocol import ControllerStatus
        from cofy.dispatch_protocol.topics import controller_topic

        return await broker.connect(
            "controller",
            "pw-c",
            will=(controller_topic(contract.community), ControllerStatus(online=False).model_dump_json().encode()),
        )

    async def site():
        username = f"device-{contract.asset}"
        broker.credentials[username] = "pw-d"
        broker.acls[username] = [
            (f"cofy/{contract.community}/{contract.asset}/lease", "read"),
            (f"cofy/{contract.community}/controller", "read"),
            (f"cofy/{contract.community}/{contract.asset}/state", "write"),
            (status_topic(contract.community, contract.asset), "write"),
        ]
        relay = SimulatedRelay(
            contract.community,
            contract.asset,
            contract.fallback,
            connect=lambda: broker.connect(
                username,
                "pw-d",
                will=(
                    status_topic(contract.community, contract.asset),
                    StatusMessage(online=False).model_dump_json().encode(),
                ),
            ),
        )
        await relay.start()
        return relay

    async def make_pair():
        return controller, site

    return make_pair


@pytest.mark.asyncio
async def test_simulated_relay_passes_the_whole_suite():
    contract = Contract(community="acme", asset="pv-1", fallback=FALLBACK, lease_ttl=0.5)
    passed = await run_conformance(contract, pair=lambda: pair(contract)())
    assert passed == [check.__name__ for check in CHECKS]


@pytest.mark.asyncio
async def test_a_failing_site_fails_the_named_check():
    contract = Contract(community="acme", asset="pv-1", fallback=FALLBACK, lease_ttl=0.5)

    async def broken_pair():
        controller, _ = await pair(contract)()

        class Silent:
            controller_status = None

            async def stop(self, *, abrupt=True):
                pass

        async def silent_site():
            return Silent()

        return controller, silent_site

    with pytest.raises(ConformanceFailure) as info:
        await run_conformance(contract, pair=broken_pair, checks=CHECKS[:1])
    assert info.value.check == "lease_is_applied"
