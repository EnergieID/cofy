"""The contract's messages, versioned: every message carries `v: 1`, and unknown fields are refused.

The JSON Schemas of these models (see `schemas.py`) are the wire format; timestamps are UTC. A device
never trusts its own clock for a lease's expiry - see `conformance.py` and the README.
"""

import datetime as dt
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class _Message(BaseModel):
    model_config = ConfigDict(extra="forbid")

    v: Literal[1] = 1
    """The contract version; a device that speaks another version is not this contract."""


class LeaseMessage(_Message):
    """`cofy/{community}/{asset}/lease`: what the controller asks of a site, until when.

    Published retained with a message expiry of the lease's lifetime, so a broker restart or a site's
    reconnect never leaves a stale command behind. `target: null` is a release: the site falls back now.
    """

    seq: int = Field(
        ge=1, description="Strictly increasing per asset, allocated by the store; a site applies only a higher one."
    )
    target: dict[str, Any] | None = Field(
        description="The desired state, as its family names it (e.g. a power limit), or null to release."
    )
    until: dt.datetime = Field(
        description="When the lease expires, UTC - for people; a device measures expiry from the moment it received the lease."
    )
    reason: str = Field("", description="Why this target, e.g. the strategy that decided it.")

    @field_validator("until")
    @classmethod
    def _assume_utc(cls, value: dt.datetime) -> dt.datetime:
        return value.replace(tzinfo=dt.UTC) if value.tzinfo is None else value

    @classmethod
    def release(cls, seq: int, until: dt.datetime) -> "LeaseMessage":
        """The release of the lease with *seq*: fall back to the default state now."""
        return cls(seq=seq, target=None, until=until, reason="released")


class StateMessage(_Message):
    """`cofy/{community}/{asset}/state`: what the site is doing, published on every change.

    The site carries no timestamp of its own - its clock is not trusted; the controller records when it
    observed the message.
    """

    seq: int = Field(ge=0, description="The lease this state answers: 0 when no lease is applied.")
    applied: dict[str, Any] = Field(
        description="The state the device is applying now: the lease's target, or its fallback."
    )
    control_active: bool = Field(description="Whether the device is following external control right now.")


class StatusMessage(_Message):
    """`cofy/{community}/{asset}/status`: liveness, retained; the connection's last will carries `online: false`."""

    online: bool
    versions: dict[str, str] = Field(default_factory=dict, description="What the device runs, e.g. its script version.")


class ControllerStatus(_Message):
    """`cofy/{community}/controller`: the controller's own liveness, retained online, last will offline."""

    online: bool
    version: str = Field("", description="The controller's version, so sites can tell a handover from a stranger.")
