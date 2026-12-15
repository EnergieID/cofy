"""The contract's topics: one subtree per community and asset, which the broker's ACLs enforce.

Every topic is built from names checked against `NAME_PATTERN`, so a name can never inject a wildcard
or an extra level into a topic.
"""

import re

NAME_PATTERN = r"^[a-z0-9_-]+$"
"""What a community or asset name may hold - the same rule an asset's name follows."""

ROOT = "cofy"
LEASE = "lease"
STATE = "state"
STATUS = "status"
CONTROLLER = "controller"


def check_name(kind: str, value: str) -> str:
    """Validate a name against `NAME_PATTERN`, raising on anything that could inject into a topic."""
    if not re.fullmatch(NAME_PATTERN, value):
        raise ValueError(f"a {kind} name is lowercase letters, digits, - and _ only, got {value!r}")
    return value


def lease_topic(community: str, asset: str) -> str:
    """`cofy/{community}/{asset}/lease` - controller to site, retained, message expiry = the lease's lifetime."""
    return f"{ROOT}/{check_name('community', community)}/{check_name('asset', asset)}/{LEASE}"


def state_topic(community: str, asset: str) -> str:
    """`cofy/{community}/{asset}/state` - site to controller: measurements, applied target, control active."""
    return f"{ROOT}/{check_name('community', community)}/{check_name('asset', asset)}/{STATE}"


def status_topic(community: str, asset: str) -> str:
    """`cofy/{community}/{asset}/status` - site to controller, retained; the last will carries `online: false`."""
    return f"{ROOT}/{check_name('community', community)}/{check_name('asset', asset)}/{STATUS}"


def controller_topic(community: str) -> str:
    """`cofy/{community}/controller` - controller to sites, retained online, last will offline."""
    return f"{ROOT}/{check_name('community', community)}/{CONTROLLER}"


def lease_filter(community: str) -> str:
    """The pattern covering every asset's lease of a community - the controller's publish scope."""
    return f"{ROOT}/{check_name('community', community)}/+/{LEASE}"


def state_filter(community: str) -> str:
    """The subscription that reads every asset's state of a community."""
    return f"{ROOT}/{check_name('community', community)}/+/{STATE}"


def status_filter(community: str) -> str:
    """The subscription that reads every asset's liveness of a community."""
    return f"{ROOT}/{check_name('community', community)}/+/{STATUS}"


def parse(topic: str) -> tuple[str, str, str] | None:
    """A `cofy/{community}/{asset}/{leaf}` topic as its parts, or None when it is not one."""
    parts = topic.split("/")
    if len(parts) == 4 and parts[0] == ROOT and parts[3] in (LEASE, STATE, STATUS):
        return parts[1], parts[2], parts[3]
    return None
