"""Secrets: credentials an integration holds, as their value or encrypted, and how they are stored."""

import pytest
from pydantic import BaseModel, ValidationError

from cofy.api import CofyAPI, finalize
from cofy.api.cofy_api import CofyAPISettings
from cofy.api.secret import (
    DECRYPTION_KEY,
    Secret,
    decrypt_secret,
    encrypt_secret,
    generate_keypair,
    secret_id,
    storing_secrets,
)
from cofy.modules.discovery import discover_installed_types

discover_installed_types()


class Credentials(BaseModel):
    api_key: Secret


def config(api_key: dict) -> dict:
    return {
        "type": "cofy_api",
        "integrations": [{"type": "entsoe", "api_key": api_key}],
        "modules": [{"type": "tariff", "name": "prices", "source": {"type": "entsoe_day_ahead"}}],
    }


# ── secret fields ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("api_key", [{}, {"value": "real", "encrypted": "abc"}])
def test_a_secret_is_either_its_value_or_encrypted(api_key: dict):
    with pytest.raises(ValidationError, match="either a value or an encrypted value"):
        Credentials.model_validate({"api_key": api_key})


def test_a_secret_field_takes_no_plain_string():
    with pytest.raises(ValidationError):
        Credentials.model_validate({"api_key": "the-actual-key"})


def test_a_secret_field_is_described_as_a_secret():
    schema = Credentials.model_json_schema()
    field = schema["$defs"][schema["properties"]["api_key"]["$ref"].split("/")[-1]]

    assert field["x-secret"] is True


def test_a_secret_value_is_only_revealed_when_written_to_disk():
    credentials = Credentials.model_validate({"api_key": {"value": "real"}})

    assert "real" not in str(credentials.model_dump())
    assert credentials.model_dump(round_trip=True) == {"api_key": {"value": "real", "encrypted": None}}


def test_an_encrypted_secret_reports_only_its_id_except_to_disk():
    credentials = Credentials.model_validate({"api_key": {"encrypted": "ciphertext"}})

    assert credentials.model_dump() == {"api_key": {"stored": secret_id("ciphertext")}}
    assert "ciphertext" not in credentials.model_dump_json()
    assert credentials.model_dump(round_trip=True) == {"api_key": {"value": None, "encrypted": "ciphertext"}}


# ── storing secrets ───────────────────────────────────────────────────────


def test_a_value_is_stored_encrypted():
    private_key, public_key = generate_keypair()
    with storing_secrets(public_key):
        credentials = Credentials.model_validate({"api_key": {"value": "real"}})

    assert credentials.api_key.value is None
    assert decrypt_secret(credentials.api_key.encrypted or "", private_key) == "real"


def test_the_id_of_a_stored_secret_keeps_it_and_a_value_beside_it_replaces_it():
    private_key, public_key = generate_keypair()
    stored = Credentials.model_validate({"api_key": {"encrypted": encrypt_secret("old", public_key)}})
    reported = stored.model_dump()["api_key"]

    with storing_secrets(public_key, [stored.api_key]):
        kept = Credentials.model_validate({"api_key": reported})
        replaced = Credentials.model_validate({"api_key": {**reported, "value": "new"}})

    assert kept.api_key.encrypted == stored.api_key.encrypted
    assert decrypt_secret(replaced.api_key.encrypted or "", private_key) == "new"


def test_an_id_of_no_secret_stored_here_is_refused():
    other = Credentials.model_validate({"api_key": {"encrypted": "elsewhere"}}).model_dump()["api_key"]

    with pytest.raises(ValidationError, match="of no secret stored here"):
        Credentials.model_validate({"api_key": other})
    with storing_secrets(generate_keypair()[1], []), pytest.raises(ValidationError, match="of no secret stored here"):
        Credentials.model_validate({"api_key": other})


# ── encrypted secrets ─────────────────────────────────────────────────────


def test_a_value_encrypted_with_the_public_key_is_decrypted_with_the_private_key():
    private_key, public_key = generate_keypair()

    assert decrypt_secret(encrypt_secret("real", public_key), private_key) == "real"


def test_an_encrypted_secret_is_decrypted_with_the_key_in_the_validation_context():
    private_key, public_key = generate_keypair()
    given = {"api_key": {"encrypted": encrypt_secret("real", public_key)}}

    assert Credentials.model_validate(given, context={DECRYPTION_KEY: private_key}).api_key.reveal() == "real"


def test_an_encrypted_secret_cannot_be_revealed_without_a_key():
    _, public_key = generate_keypair()
    credentials = Credentials.model_validate({"api_key": {"encrypted": encrypt_secret("real", public_key)}})

    with pytest.raises(ValueError, match="no key was given"):
        credentials.api_key.reveal()


def test_an_encrypted_secret_cannot_be_revealed_with_the_wrong_key():
    _, public_key = generate_keypair()
    other, _ = generate_keypair()
    given = {"api_key": {"encrypted": encrypt_secret("real", public_key)}}

    with pytest.raises(ValueError, match="cannot be decrypted"):
        Credentials.model_validate(given, context={DECRYPTION_KEY: other}).api_key.reveal()


# ── in a configuration ────────────────────────────────────────────────────


def test_an_integration_is_built_with_the_value_of_its_secret():
    cofy = CofyAPI.create(config({"value": "real"}))

    assert cofy.modules[0].source.client.api_key == "real"


def test_a_configuration_decrypts_its_encrypted_secrets_with_the_key_it_is_created_with():
    private_key, public_key = generate_keypair()

    cofy = CofyAPI.create(
        config({"encrypted": encrypt_secret("real", public_key)}), context={DECRYPTION_KEY: private_key}
    )

    assert cofy.modules[0].source.client.api_key == "real"


def test_a_configuration_with_a_secret_without_value_is_rejected():
    finalize()
    with pytest.raises(ValidationError, match="either a value or an encrypted value"):
        CofyAPISettings.model_validate(config({}))


def test_a_configuration_with_secrets_round_trips():
    finalize()
    settings = CofyAPISettings.model_validate(config({"value": "real"}))

    dumped = settings.model_dump(exclude_none=True, round_trip=True)

    assert dumped["integrations"][0]["api_key"] == {"value": "real"}
    assert CofyAPISettings.model_validate(dumped) == settings


def test_a_configuration_that_fails_validation_quotes_none_of_its_secrets():
    finalize()
    broken = config({"value": "real-secret"}) | {
        "modules": [{"type": "tariff", "name": "x", "source": {"type": "nope"}}]
    }

    with pytest.raises(ValidationError) as caught:
        CofyAPISettings.model_validate(broken)

    assert "real-secret" not in str(caught.value)
