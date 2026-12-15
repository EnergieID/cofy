"""Persistence for COFY: series with issue time, stored per community schema.

The store is the contract between the runner's API and the dispatcher: the API writes
override requests and reads twins, the dispatcher does the reverse. Neither imports the
other; both import this.
"""

from .engine import create_engine
from .recording import SeriesRecorder
from .repository import JsonValue, PostgresSeriesRepository, SeriesRepository, SeriesRow
from .settings import StoreSettings
from .state import (
    LEASE_CHANNEL,
    Decision,
    DecisionRepository,
    DispatchStateLike,
    Lease,
    LeaseRepository,
    Override,
    OverrideRepository,
    OverrideScope,
    OverrideState,
    Twin,
    TwinRepository,
    channel_for,
)
from .state_postgres import (
    DispatchState,
    PostgresDecisions,
    PostgresLeases,
    PostgresOverrides,
    PostgresTwins,
    dispatch_state,
)

__all__ = [
    "JsonValue",
    "PostgresSeriesRepository",
    "SeriesRecorder",
    "SeriesRepository",
    "SeriesRow",
    "StoreSettings",
    "create_engine",
    "LEASE_CHANNEL",
    "channel_for",
    "Decision",
    "DecisionRepository",
    "DispatchState",
    "DispatchStateLike",
    "Lease",
    "LeaseRepository",
    "Override",
    "OverrideRepository",
    "OverrideState",
    "OverrideScope",
    "PostgresDecisions",
    "PostgresLeases",
    "PostgresOverrides",
    "PostgresTwins",
    "Twin",
    "TwinRepository",
    "dispatch_state",
]
