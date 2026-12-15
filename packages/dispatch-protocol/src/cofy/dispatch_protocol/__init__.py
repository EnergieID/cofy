"""COFY's device contract over MQTT: topics, versioned messages, JSON Schemas, and the conformance suite."""

from .conformance import (
    CHECKS,
    ConformanceFailure,
    Contract,
    Endpoint,
    Site,
    run_conformance,
)
from .memory import AuthError, MemoryBroker, MemoryEndpoint, NotAuthorizedError, SimulatedRelay
from .messages import ControllerStatus, LeaseMessage, StateMessage, StatusMessage
from .report import Report
from .schemas import SCHEMAS
from .topics import (
    controller_topic,
    lease_topic,
    parse,
    state_filter,
    state_topic,
    status_filter,
    status_topic,
)

__all__ = [
    "CHECKS",
    "AuthError",
    "Contract",
    "ConformanceFailure",
    "ControllerStatus",
    "Endpoint",
    "LeaseMessage",
    "MemoryBroker",
    "MemoryEndpoint",
    "NotAuthorizedError",
    "Report",
    "SCHEMAS",
    "SimulatedRelay",
    "Site",
    "StateMessage",
    "StatusMessage",
    "controller_topic",
    "lease_topic",
    "parse",
    "run_conformance",
    "state_filter",
    "state_topic",
    "status_filter",
    "status_topic",
]
