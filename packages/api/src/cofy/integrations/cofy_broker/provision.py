"""Broker provisioning as code: the fleet settings are the source of truth, the broker is brought to match.

For Mosquitto that is the dynamic-security plugin, managed over its control topic
(`$CONTROL/dynamic-security/v1`, mosquitto 2.1). Every account gets its own role with exactly its ACLs -
no superuser service account bypasses them. `provisioning_commands` is pure: it turns the fleet into
control-topic commands; `control.py`'s counterpart in `mqtt.py` sends them and the probes verify the result.
"""

from dataclasses import dataclass

from cofy.dispatch_protocol.topics import (
    check_name,
    controller_topic,
    lease_filter,
    lease_topic,
    state_filter,
    state_topic,
    status_filter,
    status_topic,
)

CONTROL_TOPIC = "$CONTROL/dynamic-security/v1"
"""Mosquitto's dynamic-security control topic; responses arrive on `<CONTROL_TOPIC>/response`."""

RESPONSE_TOPIC = f"{CONTROL_TOPIC}/response"

PUBLISH = "publishClientSend"
"""The ACL type allowing a client to publish to the topic."""

RECEIVE = "publishClientReceive"
"""The ACL type allowing a client to receive messages on the topic."""

SUBSCRIBE_LITERAL = "subscribeLiteral"
SUBSCRIBE_PATTERN = "subscribePattern"


def _wildcard(topic: str) -> bool:
    return "+" in topic or "#" in topic


def _acl(topic: str, access: str) -> list[dict]:
    """One access rule as the plugin's ACL entries: write publishes, read subscribes and receives.

    A read of a wildcard filter is a `subscribePattern` (a literal topic would be `subscribeLiteral`), and
    receiving what was published needs `publishClientReceive` on the topic as well.
    """
    entries = []
    if access in ("write", "readwrite"):
        entries.append({"acltype": PUBLISH, "topic": topic, "allow": True})
    if access in ("read", "readwrite"):
        entries.append(
            {"acltype": SUBSCRIBE_PATTERN if _wildcard(topic) else SUBSCRIBE_LITERAL, "topic": topic, "allow": True}
        )
        entries.append({"acltype": RECEIVE, "topic": topic, "allow": True})
    return entries


def asset_acls(community: str, asset: str) -> list[dict]:
    """A device may read its own lease and the controller's status, and publish its own state and status."""
    return [
        *_acl(lease_topic(community, asset), "read"),
        *_acl(controller_topic(community), "read"),
        *_acl(state_topic(community, asset), "write"),
        *_acl(status_topic(community, asset), "write"),
    ]


def controller_acls(community: str) -> list[dict]:
    """The controller publishes every lease and its own status, and reads every state and status."""
    return [
        *_acl(lease_filter(community), "write"),
        *_acl(controller_topic(community), "readwrite"),
        *_acl(state_filter(community), "read"),
        *_acl(status_filter(community), "read"),
    ]


def provisioner_acls() -> list[dict]:
    """The provisioner may only drive the dynamic-security control topic - no device topics at all."""
    return [*_acl(CONTROL_TOPIC, "readwrite"), *_acl(RESPONSE_TOPIC, "read")]


def client_commands(username: str, password: str, acls: list[dict]) -> list[dict]:
    """Recreate one client with its own role and exactly these ACLs: delete first, so the result never
    depends on what the broker persisted before (a hand-edit included). Deletes of absent entries are
    tolerated by the caller - 'not found' is the goal."""
    return [
        {"command": "deleteClient", "username": username},
        {"command": "deleteRole", "rolename": username},
        {"command": "createClient", "username": username, "password": password},
        {"command": "createRole", "rolename": username},
        {"command": "addClientRole", "username": username, "rolename": username, "priority": 0},
        *[{"command": "addRoleACL", "rolename": username, **acl} for acl in acls],
    ]


def drop_commands(username: str) -> list[dict]:
    """Remove a client and its role entirely - the credential revocation's broker-side half."""
    return [
        {"command": "deleteClient", "username": username},
        {"command": "deleteRole", "rolename": username},
    ]


TOLERATED_COMMANDS = frozenset({"deleteClient", "deleteRole"})
"""Commands whose 'not found' errors are the goal, not a failure."""


@dataclass(frozen=True)
class AssetSpec:
    """One asset's broker credential, as the fleet settings hold it."""

    name: str
    username: str
    password: str
    revoked: bool = False


def device_username(community: str, asset: str) -> str:
    """A device client's username: `{community}.{asset}` - checked, so it can never collide across communities."""
    return f"{check_name('community', community)}.{check_name('asset', asset)}"


def stale_client_commands(community: str, keep: set[str], live_clients: list[str]) -> list[dict]:
    """Drop every device client of the community the fleet no longer holds: a deleted asset's credential
    must not outlive the asset. *keep* is the usernames that stay (devices plus the COFY accounts)."""
    prefix = f"{check_name('community', community)}."
    commands: list[dict] = []
    for username in live_clients:
        if username.startswith(prefix) and username not in keep:
            commands += drop_commands(username)
    return commands


def provisioning_commands(
    community: str,
    assets: list[AssetSpec],
    controller: tuple[str, str],
    provisioner: tuple[str, str],
    bootstrap_client: str | None = "bootstrap",
) -> list[dict]:
    """The commands that bring the broker to match the fleet: the two COFY accounts, one client per asset
    (dropped when revoked), and the bootstrap client of the shipped config removed once the provisioner is in."""
    commands = client_commands(controller[0], controller[1], controller_acls(community))
    commands += client_commands(provisioner[0], provisioner[1], provisioner_acls())
    for asset in assets:
        if asset.revoked:
            commands += drop_commands(asset.username)
        else:
            commands += client_commands(asset.username, asset.password, asset_acls(community, asset.name))
    if bootstrap_client:
        commands += drop_commands(bootstrap_client)
    return commands
