"""The legacy topic shapes: injection-safe builders, and the state/signal payload parsers."""

import pytest

from cofy.integrations.powermine.topics import (
    check_name,
    command_topic,
    device_filter,
    liveness_topic,
    parse_state,
    relay_topic,
    signal_value,
    state_topic,
)


def test_topic_builders():
    assert device_filter("aabbccddeeff") == "aabbccddeeff/#"
    assert state_topic("aabbccddeeff") == "aabbccddeeff/status"
    assert relay_topic("aabbccddeeff") == "aabbccddeeff/GET/REL/CH1"
    assert liveness_topic("aabbccddeeff") == "aabbccddeeff/PUB/CH1"
    assert command_topic("some-uuid") == "some-uuid/PUB/CH1"


@pytest.mark.parametrize("name", ["", "a/b", "a+b", "a#b", "a b", "a'b"])
def test_names_cannot_inject_into_topics(name):
    with pytest.raises(ValueError):
        check_name(name)
    with pytest.raises(ValueError):
        device_filter(name)
    with pytest.raises(ValueError):
        state_topic(name)


def test_signal_value():
    assert signal_value(b"0") == 0.0
    assert signal_value(b"1") == 1.0
    assert signal_value(b'{"value": 1}') == 1.0
    assert signal_value(b"garbage") is None
    assert signal_value(b'{"other": 1}') is None
    assert signal_value(b"true") is None


def test_parse_state_relay_and_status_shapes():
    # an ELAN relay contact topic
    assert parse_state("aabbccddeeff/GET/REL/CH1", b"1") == {"kind": "power_limit", "percent": 0.0}
    assert parse_state("aabbccddeeff/GET/REL/CH1", b"0") == {"kind": "power_limit", "percent": 100.0}
    # a status payload carrying the curtail intent, as ELANs report it
    assert parse_state("aabbccddeeff/status", b'{"curtailsignal": 1}') == {"kind": "power_limit", "percent": 0.0}
    assert parse_state("shellypro1-abc/status", b'{"relay": 0}') == {"kind": "power_limit", "percent": 100.0}
    # liveness and unrelated traffic are not state
    assert parse_state("aabbccddeeff/PUB/CH1", b"1") is None
    assert parse_state("controller/status", b"{}") is None
    assert parse_state("aabbccddeeff/status", b"not json") is None
