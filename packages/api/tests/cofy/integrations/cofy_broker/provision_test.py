"""Provisioning as code: the fleet becomes control-topic commands, purely (mosquitto 2.1's vocabulary)."""

import pytest
from cofy.dispatch_protocol.topics import controller_topic, lease_topic, state_topic, status_topic

from cofy.integrations.cofy_broker.provision import (
    AssetSpec,
    asset_acls,
    controller_acls,
    provisioner_acls,
    provisioning_commands,
)


def test_asset_acls_are_its_own_subtree_only():
    acls = asset_acls("acme", "pv-1")
    topics = {(a["acltype"], a["topic"]) for a in acls}
    # reads its own lease and the controller's status; writes its own state and status; nothing else
    assert ("subscribeLiteral", lease_topic("acme", "pv-1")) in topics
    assert ("publishClientReceive", lease_topic("acme", "pv-1")) in topics
    assert ("subscribeLiteral", controller_topic("acme")) in topics
    assert ("publishClientSend", state_topic("acme", "pv-1")) in topics
    assert ("publishClientSend", status_topic("acme", "pv-1")) in topics
    assert all(a["allow"] for a in acls)
    assert not any("pv-2" in a["topic"] for a in acls)


def test_wildcard_reads_are_subscribe_pattern():
    controller = controller_acls("acme")
    sub = [a for a in controller if a["acltype"] == "subscribePattern"]
    assert {a["topic"] for a in sub} == {"cofy/acme/+/state", "cofy/acme/+/status"}
    assert {"acltype": "publishClientSend", "topic": "cofy/acme/+/lease", "allow": True} in controller
    # the provisioner touches no device topic, only the control topic
    assert all(a["topic"].startswith("$CONTROL") for a in provisioner_acls())


def test_provisioning_commands_recreate_each_client_and_drop_revoked_and_bootstrap():
    commands = provisioning_commands(
        "acme",
        [
            AssetSpec(name="pv-1", username="acme.pv-1", password="pw-1"),
            AssetSpec(name="pv-2", username="acme.pv-2", password="pw-2", revoked=True),
        ],
        ("controller", "pw-c"),
        ("provisioner", "pw-p"),
        "bootstrap",
    )
    by_command: dict[str, list[dict]] = {}
    for command in commands:
        by_command.setdefault(command["command"], []).append(command)

    # every live client is deleted first, so the result never depends on what the broker persisted
    created = {c["username"]: c for c in by_command["createClient"]}
    assert set(created) == {"controller", "provisioner", "acme.pv-1"}
    assert created["acme.pv-1"]["password"] == "pw-1"
    # the revoked asset and the bootstrap client are dropped, not created
    deleted = {c["username"] for c in by_command["deleteClient"]}
    assert deleted == {"controller", "provisioner", "acme.pv-1", "acme.pv-2", "bootstrap"}
    assert not any(c["username"] == "acme.pv-2" for c in by_command.get("createClient", []))
    # ACLs land on the client's own role
    asset_acl_cmds = [c for c in by_command["addRoleACL"] if c["rolename"] == "acme.pv-1"]
    assert len(asset_acl_cmds) == len(asset_acls("acme", "pv-1"))
    assert all(c["command"] == "addRoleACL" and c.get("allow") is True for c in asset_acl_cmds)


def test_no_bootstrap_client_means_no_drop_of_it():
    commands = provisioning_commands("acme", [], ("c", "p"), ("p", "q"), None)
    assert not any(c.get("username") == "bootstrap" for c in commands)


def test_device_username_is_checked_and_scoped_per_community():
    from cofy.integrations.cofy_broker.provision import device_username

    assert device_username("acme", "pv-1") == "acme.pv-1"
    with pytest.raises(ValueError):
        device_username("acme", "pv/1")
    with pytest.raises(ValueError):
        device_username("other.", "pv-1")


def test_stale_client_commands_drop_only_unknown_device_clients():
    from cofy.integrations.cofy_broker.provision import stale_client_commands

    commands = stale_client_commands(
        "acme",
        {"acme.pv-1", "controller", "provisioner"},
        ["acme.pv-1", "acme.ghost", "controller", "provisioner", "other.pv-9"],
    )
    assert commands == [
        {"command": "deleteClient", "username": "acme.ghost"},
        {"command": "deleteRole", "rolename": "acme.ghost"},
    ]
