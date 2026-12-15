import pytest

from cofy.dispatch_protocol.topics import (
    controller_topic,
    lease_filter,
    lease_topic,
    parse,
    state_filter,
    state_topic,
    status_filter,
    status_topic,
)


def test_topics():
    assert lease_topic("acme", "pv-1") == "cofy/acme/pv-1/lease"
    assert state_topic("acme", "pv-1") == "cofy/acme/pv-1/state"
    assert status_topic("acme", "pv-1") == "cofy/acme/pv-1/status"
    assert controller_topic("acme") == "cofy/acme/controller"
    assert lease_filter("acme") == "cofy/acme/+/lease"
    assert state_filter("acme") == "cofy/acme/+/state"
    assert status_filter("acme") == "cofy/acme/+/status"


@pytest.mark.parametrize("name", ["", "a/b", "a#b", "a+b", "A", "a b", "a.b"])
def test_names_cannot_inject_into_topics(name):
    with pytest.raises(ValueError):
        lease_topic("acme", name)
    with pytest.raises(ValueError):
        controller_topic(name)
    with pytest.raises(ValueError):
        lease_filter(name)


def test_parse():
    assert parse("cofy/acme/pv-1/lease") == ("acme", "pv-1", "lease")
    assert parse("cofy/acme/pv-1/state") == ("acme", "pv-1", "state")
    assert parse("cofy/acme/controller") is None
    assert parse("cofy/acme/pv-1/lease/extra") is None
    assert parse("other/acme/pv-1/lease") is None
