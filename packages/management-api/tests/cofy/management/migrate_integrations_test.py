from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from cofy.management.migrate_integrations import migrate, migrate_file

TARIFF = [{"start": "2024-01-01T00:00:00+01:00", "consumption": {"constant_cost": 1.0}}]


def secret(name: str) -> dict:
    return {"type": "secret", "name": name}


def test_credentials_move_with_their_secret_into_one_integration_every_source_with_them_shares():
    config = {
        "secrets": [{"name": "key", "encrypted": "abc"}],
        "modules": [
            {"type": "tariff", "name": "be", "source": {"type": "entsoe_day_ahead", "api_key": secret("key")}},
            {"type": "tariff", "name": "nl", "source": {"type": "entsoe_day_ahead", "api_key": secret("key")}},
        ],
    }

    assert migrate(config) == []

    assert config["integrations"] == [{"type": "entsoe", "api_key": {"encrypted": "abc"}}]
    assert "secrets" not in config
    assert [module["source"] for module in config["modules"]] == [{"type": "entsoe_day_ahead"}] * 2


def test_other_credentials_get_an_integration_of_their_own_which_sources_name():
    config = {
        "secrets": [{"name": "a", "value": "x"}, {"name": "b", "value": "y"}],
        "modules": [
            {"type": "tariff", "name": "a", "source": {"type": "entsoe_day_ahead", "api_key": secret("a")}},
            {"type": "tariff", "name": "b", "source": {"type": "entsoe_day_ahead", "api_key": secret("b")}},
        ],
    }

    migrate(config)

    assert [integration.get("name") for integration in config["integrations"]] == [None, "entsoe-2"]
    assert config["modules"][1]["source"] == {"type": "entsoe_day_ahead", "integration": {"name": "entsoe-2"}}


def test_sources_nested_anywhere_move_every_field_of_their_integration():
    evo = {"type": "evo_allocation", "credentials": secret("evo"), "base_url": "https://evo.example", "cache": {}}
    config = {
        "secrets": [{"name": "evo", "value": "{}"}],
        "modules": [],
        "resources": [{"type": "source", "name": "measured", "value": {"type": "evo_volumes", "volumes": evo}}],
    }

    migrate(config)

    assert evo == {"type": "evo_allocation", "cache": {}}
    assert config["integrations"] == [
        {"type": "evo", "credentials": {"value": "{}"}, "base_url": "https://evo.example"}
    ]


def test_sources_and_data_of_integrations_without_settings_get_one_too():
    config = {
        "modules": [{"type": "tariff", "name": "demo", "source": {"type": "demo_price"}}],
        "resources": [{"type": "tariff", "name": "contract", "value": TARIFF}],
    }

    migrate(config)

    assert config["integrations"] == [{"type": "demo"}, {"type": "energy_cost"}]


def test_secrets_nothing_used_are_reported():
    config = {"secrets": [{"name": "spare", "value": "x"}], "modules": []}

    assert migrate(config) == ["spare"]
    assert "secrets" not in config


def test_a_config_with_integrations_is_not_migrated_again():
    with pytest.raises(ValueError, match="already has integrations"):
        migrate({"integrations": [], "modules": []})


def test_a_file_is_written_with_a_raised_revision(tmp_path: Path):
    path = tmp_path / "community.yaml"
    path.write_text(
        yaml.safe_dump({"revision": 3, "modules": [{"type": "tariff", "name": "d", "source": {"type": "demo_price"}}]})
    )

    migrate_file(path)

    written = yaml.safe_load(path.read_text())
    assert written["revision"] == 4
    assert written["integrations"] == [{"type": "demo"}]


def test_a_file_with_nothing_to_migrate_is_left_as_it_was(tmp_path: Path):
    path = tmp_path / "community.yaml"
    path.write_text(yaml.safe_dump({"modules": [{"type": "billing", "name": "default"}]}))
    original = path.read_text()

    assert migrate_file(path) is None
    assert path.read_text() == original


def test_a_file_that_isnt_valid_afterwards_is_left_as_it_was(tmp_path: Path):
    path = tmp_path / "community.yaml"
    original = yaml.safe_dump(
        {"modules": [{"type": "tariff", "name": "d", "source": {"type": "demo_price"}}], "auth": {"type": "nope"}}
    )
    path.write_text(original)

    with pytest.raises(ValidationError):
        migrate_file(path)

    assert path.read_text() == original
