import datetime as dt

import pytest
from pydantic import ValidationError

from cofy.dispatch_protocol import SCHEMAS, LeaseMessage, StateMessage, StatusMessage


def test_lease_round_trip_and_utc():
    lease = LeaseMessage(
        seq=4187, target={"kind": "power_limit", "percent": 0}, until="2026-11-05T14:17:00", reason="r"
    )
    assert lease.until.tzinfo is dt.UTC
    again = LeaseMessage.model_validate_json(lease.model_dump_json().encode())
    assert again == lease


def test_release():
    until = dt.datetime(2026, 12, 15, tzinfo=dt.UTC)
    release = LeaseMessage.release(7, until)
    assert release.target is None and release.seq == 7 and release.until == until


def test_unknown_fields_and_versions_refused():
    with pytest.raises(ValidationError):
        LeaseMessage.model_validate({"v": 1, "seq": 1, "target": None, "until": "2026-12-15T00:00:00Z", "extra": 1})
    with pytest.raises(ValidationError):
        LeaseMessage.model_validate({"v": 2, "seq": 1, "target": None, "until": "2026-12-15T00:00:00Z"})
    with pytest.raises(ValidationError):
        LeaseMessage.model_validate({"v": 1, "seq": 0, "target": None, "until": "2026-12-15T00:00:00Z"})


def test_state_and_status():
    state = StateMessage(seq=3, applied={"kind": "power_limit", "percent": 25}, control_active=True)
    assert StateMessage.model_validate_json(state.model_dump_json().encode()) == state
    status = StatusMessage(online=False, versions={"relay": "sim-1"})
    assert status.online is False and status.versions == {"relay": "sim-1"}


def test_schemas_cover_every_leaf():
    assert set(SCHEMAS) == {"lease", "state", "status", "controller"}
    for schema in SCHEMAS.values():
        assert schema["type"] == "object" and "v" in schema["properties"]
