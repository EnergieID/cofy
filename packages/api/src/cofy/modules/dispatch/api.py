"""The dispatch module's wire models and its one permission rule.

The store's records are JSON-shaped at the persistence layer; here they get their typed API
representation. One rule gates the writes: an override is requested by an operator or above - a
community token's role must be one of `OVERRIDE_WRITE_ROLES`, while an API key holds full power.
"""

import datetime as dt
from dataclasses import asdict
from typing import Any

from cofy.store import Decision, Override, OverrideState, Twin
from fastapi import Request
from pydantic import BaseModel, Field, field_validator

from cofy.api import ForbiddenError, NotAuthenticatedError

from .model import MAX_OVERRIDE_HORIZON, SCOPE_LAYER, Layer, OverrideScopeKind

OVERRIDE_WRITE_ROLES = frozenset({"community_admin", "community_editor", "operator"})
"""The community-token roles that may request or cancel an override; an API key is not role-bound."""


def require_override_write(request: Request) -> None:
    """The dependency on the override writes: a community token must carry a role that may operate the fleet.

    Fails closed: without auth info there is no authenticated caller at all; only an API key
    (header or query scheme) holds the community's full power; any other scheme is refused.
    """
    info = getattr(request.state, "auth_info", None)
    if not isinstance(info, dict):
        raise NotAuthenticatedError("No authenticated caller")
    scheme = info.get("scheme")
    if scheme in ("header", "query"):
        return  # an API key holds the community's full power
    if scheme == "community-token":
        role = info.get("role")
        if role not in OVERRIDE_WRITE_ROLES:
            raise ForbiddenError(f"A {role!r} token may watch the fleet but not change it; an operator's token may.")
        return
    raise ForbiddenError(f"Auth scheme {scheme!r} may not change overrides")


class OverrideScope(BaseModel):
    """What an override applies to."""

    kind: OverrideScopeKind
    name: str = Field(
        min_length=1, description="The asset, group or signal name; a community override names the community."
    )


class OverrideRequest(BaseModel):
    """An override as requested through the API: time-bounded by construction, decided by the dispatcher."""

    scope: OverrideScope
    layer: Layer | None = Field(None, description="The layer this override sits on; defaults to the scope's layer.")
    target: dict[str, Any] | None = Field(
        None,
        description='The state to hold, as the asset family\'s desired state; a signal override carries {"value": ...}.',
    )
    reason: str = Field(min_length=1, description="Why this override is asked for; recorded with it.")
    end_at: dt.datetime = Field(description="When the override ends; required, and at most a week out.")

    @field_validator("end_at")
    @classmethod
    def _bounded(cls, value: dt.datetime) -> dt.datetime:
        if value.tzinfo is None:
            raise ValueError("end_at must carry a timezone")
        now = dt.datetime.now(dt.UTC)
        if value <= now:
            raise ValueError("end_at must be in the future")
        if value > now + MAX_OVERRIDE_HORIZON:
            raise ValueError(f"end_at must be at most {MAX_OVERRIDE_HORIZON} out")
        return value

    def resolved_layer(self) -> str:
        """The layer this request lands on: the one given, or the scope's."""
        return self.layer if self.layer is not None else SCOPE_LAYER.get(self.scope.kind, "signal_override")


class TwinOut(BaseModel):
    """One asset's twin as the API reports it: desired, reported, lease and verdict."""

    asset_id: str
    desired: dict[str, Any] | None
    desired_layer: str | None
    desired_reason: str | None
    desired_at: dt.datetime | None
    reported: dict[str, Any] | None
    reported_at: dt.datetime | None
    online: bool
    verdict: str | None
    lease_seq: int | None
    lease_until: dt.datetime | None

    @classmethod
    def from_record(cls, twin: Twin) -> "TwinOut":
        return cls.model_validate(asdict(twin))


class OverrideOut(BaseModel):
    """An override as the API reports it, including the dispatcher's decision and its reason."""

    id: str
    scope: dict[str, Any]
    layer: str
    target: dict[str, Any] | None
    reason: str
    state: OverrideState
    requested_by: str | None
    requested_at: dt.datetime
    end_at: dt.datetime
    decided_at: dt.datetime | None
    decided_reason: str | None

    @classmethod
    def from_record(cls, override: Override) -> "OverrideOut":
        return cls.model_validate(asdict(override))


class DecisionOut(BaseModel):
    """One tick's decision for one group: the inputs it saw and the outputs it gave, with the planner's version."""

    id: int | None
    at: dt.datetime
    group: str
    inputs: dict[str, Any]
    outputs: dict[str, Any]
    version: str

    @classmethod
    def from_record(cls, decision: Decision) -> "DecisionOut":
        return cls.model_validate(asdict(decision))
