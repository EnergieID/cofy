"""The relay asset: credentials validation, generation on create, adoption by its integration."""

import pytest
from pydantic import ValidationError

from cofy.api import CofyAPI, decrypt_secret, generate_keypair, secret_id, storing_secrets
from cofy.integrations.cofy_broker import BrokerRelaySettings, CofyBrokerIntegration
from cofy.modules.discovery import discover_all_types

discover_all_types()

DECRYPTION_KEY, ENCRYPTION_KEY = generate_keypair()

BROKER = {
    "type": "cofy_broker",
    "community": "acme",
    "host": "broker.local",
    "controller_username": "controller",
    "controller_password": {"value": "pw-c"},
    "provisioning_username": "provisioner",
    "provisioning_password": {"value": "pw-p"},
}


def test_credentials_are_a_username_and_a_password_both_or_neither():
    with pytest.raises(ValidationError, match="both or neither"):
        BrokerRelaySettings.model_validate({"type": "relay", "name": "a", "credentials": {"username": "acme.a"}})
    with pytest.raises(ValidationError, match="both or neither"):
        BrokerRelaySettings.model_validate({"type": "relay", "name": "a", "credentials": {"password": {"value": "x"}}})
    ok = BrokerRelaySettings.model_validate({"type": "relay", "name": "a"})
    assert ok.credentials is None


def test_prepared_for_create_generates_credentials_and_stores_them_encrypted():
    settings = BrokerRelaySettings.model_validate({"type": "relay", "name": "pv-2"})
    with storing_secrets(ENCRYPTION_KEY):
        prepared = settings.prepared_for_create("acme")
    assert prepared.credentials is not None
    assert prepared.credentials.username == "acme.pv-2"
    # the value was encrypted inside the storing context; only its id is reported
    password = prepared.credentials.password
    assert password is not None
    assert password.value is None and password.encrypted is not None
    dumped = prepared.model_dump(mode="json")
    assert dumped["credentials"]["password"] == {"stored": secret_id(password.encrypted)}
    assert decrypt_secret(password.encrypted, DECRYPTION_KEY)


def test_prepared_for_create_keeps_given_credentials():
    settings = BrokerRelaySettings.model_validate(
        {"type": "relay", "name": "pv-1", "credentials": {"username": "given", "password": {"value": "pw"}}}
    )
    assert settings.prepared_for_create("acme") is settings


def test_a_relay_resolves_onto_its_integration():
    app = CofyAPI.create(
        {
            "type": "cofy_api",
            "integrations": [BROKER],
            "assets": [
                {
                    "type": "relay",
                    "name": "pv-1",
                    "credentials": {"username": "acme.pv-1", "password": {"value": "pw-d"}},
                }
            ],
            "modules": [
                {
                    "type": "dispatch",
                    "groups": [
                        {
                            "name": "g",
                            "assets": [{"type": "asset", "name": "pv-1"}],
                            "strategy": {
                                "type": "threshold",
                                "signal": "p50",
                                "below": -50,
                                "active": {"kind": "power_limit", "percent": 0},
                                "inactive": {"kind": "power_limit", "percent": 100},
                            },
                        }
                    ],
                }
            ],
        }
    )
    broker = next(i for i in app.integrations if isinstance(i, CofyBrokerIntegration))
    relay = broker.assets[0]
    assert relay.name == "pv-1" and relay.integration is broker
    assert relay.capability().kind == "power_limit"
    assert relay.may_leave_default
    spec = relay.broker_spec()
    assert spec.username == "acme.pv-1" and spec.password == "pw-d" and not spec.revoked


def test_a_relay_on_another_integration_is_refused():
    from typing import Literal

    from cofy.api import Integration, IntegrationSettings

    class OtherSettings(IntegrationSettings):
        type: Literal["other"] = "other"

    class Other(Integration, settings=OtherSettings):
        pass

    with pytest.raises(ValidationError, match="cofy_broker"):
        CofyAPI.create(
            {
                "type": "cofy_api",
                "integrations": [{"type": "other"}],
                "assets": [{"type": "relay", "name": "pv-1"}],
                "modules": [],
            }
        )
