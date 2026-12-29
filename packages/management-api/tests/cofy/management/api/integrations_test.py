"""A community's integrations: secrets written encrypted and reported by their id, statuses, and what they offer."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from cofy.api import (
    ResourceTemplate,
    SourceUnauthorizedError,
    decrypt_secret,
    encrypt_secret,
    generate_keypair,
    secret_id,
)
from cofy.integrations.demo import DemoIntegration
from cofy.integrations.entsoe import EntsoeIntegration
from fastapi import FastAPI
from fastapi.testclient import TestClient

from cofy.management.api.integration_status import IntegrationStatusRouter
from cofy.management.api.integrations import IntegrationsRouter
from cofy.management.errors import EXCEPTION_HANDLERS
from cofy.management.persitance.file.integrations import FileIntegrationsPersistence
from cofy.management.persitance.file.modules import FileModulesPersistence
from cofy.management.persitance.file.resources import FileResourcesPersistence

from ..access_fixture import log_in_as_system_admin
from ..allowed_fixture import allowed_in, include_catalogs

COMMUNITY = "/management/communities/test"
INTEGRATIONS = f"{COMMUNITY}/integrations"
DECRYPTION_KEY, ENCRYPTION_KEY = generate_keypair()


@pytest.fixture()
def data(tmp_path: Path) -> Path:
    community = {
        "type": "cofy_api",
        "integrations": [
            {"type": "entsoe", "api_key": {"encrypted": encrypt_secret("the-key", ENCRYPTION_KEY)}},
            {"type": "demo"},
        ],
        "resources": [{"type": "source", "name": "day_ahead", "value": {"type": "entsoe_day_ahead"}}],
        "modules": [{"type": "tariff", "name": "spot", "source": {"type": "resource", "name": "day_ahead"}}],
    }
    (tmp_path / "test.yaml").write_text(yaml.safe_dump(community))
    return tmp_path


def client_for(data: Path, decryption_key: str | None = DECRYPTION_KEY) -> TestClient:
    app = FastAPI(exception_handlers=EXCEPTION_HANDLERS)
    log_in_as_system_admin(app)
    integrations = FileIntegrationsPersistence(data)
    modules, resources = FileModulesPersistence(data), FileResourcesPersistence(data)
    allowed = allowed_in(data)
    app.include_router(IntegrationsRouter(integrations, modules, resources, allowed, ENCRYPTION_KEY).router)
    app.include_router(IntegrationStatusRouter(integrations, decryption_key).router)
    include_catalogs(app, allowed, data)
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture()
def client(data: Path) -> TestClient:
    return client_for(data)


def stored(data: Path) -> list[dict]:
    return yaml.safe_load((data / "test.yaml").read_text())["integrations"]


# ── reads ─────────────────────────────────────────────────────────────────


def test_integrations_are_listed_with_only_the_ids_of_their_secrets(client: TestClient, data: Path):
    r = client.get(INTEGRATIONS)

    assert r.status_code == 200
    api_key = {"stored": secret_id(stored(data)[0]["api_key"]["encrypted"])}
    assert r.json() == [{"type": "entsoe", "name": "entsoe", "api_key": api_key}, {"type": "demo", "name": "demo"}]


def test_an_integration_is_found_by_the_name_it_is_referred_to_by(client: TestClient):
    assert client.get(f"{INTEGRATIONS}/entsoe").json()["name"] == "entsoe"
    assert client.get(f"{INTEGRATIONS}/missing").status_code == 404


# ── writes ────────────────────────────────────────────────────────────────


def test_a_secret_given_is_stored_encrypted(client: TestClient, data: Path):
    r = client.post(INTEGRATIONS, json={"type": "ned", "api_key": {"value": "ned-key"}})

    assert r.status_code == 201
    ned = next(integration for integration in stored(data) if integration["type"] == "ned")
    assert r.json() == {"type": "ned", "name": "ned", "api_key": {"stored": secret_id(ned["api_key"]["encrypted"])}}
    assert "value" not in ned["api_key"]
    assert decrypt_secret(ned["api_key"]["encrypted"], DECRYPTION_KEY) == "ned-key"


def test_the_id_of_a_secret_keeps_the_one_stored(client: TestClient, data: Path):
    before = stored(data)[0]["api_key"]
    reported = client.get(f"{INTEGRATIONS}/entsoe").json()["api_key"]

    r = client.put(f"{INTEGRATIONS}/entsoe", json={"type": "entsoe", "description": "Prices", "api_key": reported})

    assert r.status_code == 200
    assert stored(data)[0] == {"type": "entsoe", "name": "entsoe", "description": "Prices", "api_key": before}


def test_a_secret_given_again_replaces_the_one_stored(client: TestClient, data: Path):
    client.put(f"{INTEGRATIONS}/entsoe", json={"type": "entsoe", "api_key": {"value": "new-key"}})

    assert decrypt_secret(stored(data)[0]["api_key"]["encrypted"], DECRYPTION_KEY) == "new-key"


def test_a_new_integration_without_its_secret_is_refused(client: TestClient):
    r = client.post(INTEGRATIONS, json={"type": "ned", "api_key": {}})

    assert r.status_code == 422
    assert "either a value or an encrypted value" in r.text


def test_the_id_of_another_integrations_secret_keeps_nothing(client: TestClient):
    reported = client.get(f"{INTEGRATIONS}/entsoe").json()["api_key"]

    assert client.post(INTEGRATIONS, json={"type": "ned", "api_key": reported}).status_code == 422
    r = client.put(f"{INTEGRATIONS}/demo", json={"type": "entsoe", "name": "demo", "api_key": reported})
    assert r.status_code == 422
    assert "of no secret stored here" in r.text


def test_a_second_integration_of_a_type_needs_a_name_of_its_own(client: TestClient):
    assert client.post(INTEGRATIONS, json={"type": "demo"}).status_code == 409
    assert client.post(INTEGRATIONS, json={"type": "demo", "name": "other"}).status_code == 201


def test_an_integration_doesnt_change_type(client: TestClient):
    r = client.put(f"{INTEGRATIONS}/demo", json={"type": "elia", "name": "demo"})

    assert r.status_code == 422
    assert "its type can't change" in r.json()["detail"]


def test_an_integration_read_from_cant_be_deleted(client: TestClient):
    r = client.delete(f"{INTEGRATIONS}/entsoe")

    assert r.status_code == 409
    assert "resource day_ahead" in r.json()["detail"]
    assert client.delete(f"{INTEGRATIONS}/demo").status_code == 204


def test_an_integration_whose_resource_a_module_serves_cant_be_deleted(
    client: TestClient, data: Path, demo_templates: None
):
    client.post(f"{INTEGRATIONS}/demo/resources", json={"templates": ["demo-balance"]})
    config = yaml.safe_load((data / "test.yaml").read_text())
    config["modules"].append(
        {"type": "timeseries", "name": "balance", "source": {"type": "resource", "name": "demo-balance"}}
    )
    (data / "test.yaml").write_text(yaml.safe_dump(config))

    r = client.delete(f"{INTEGRATIONS}/demo")

    assert r.status_code == 409
    assert "resource demo-balance" in r.json()["detail"]
    assert "module timeseries:balance" in r.json()["detail"]


def test_deleting_an_integration_with_cascade_removes_what_would_be_left_dangling(
    client: TestClient, data: Path, demo_templates: None
):
    client.post(f"{INTEGRATIONS}/demo/resources", json={"templates": ["demo-balance"]})
    config = yaml.safe_load((data / "test.yaml").read_text())
    config["modules"].append(
        {"type": "timeseries", "name": "balance", "source": {"type": "resource", "name": "demo-balance"}}
    )
    (data / "test.yaml").write_text(yaml.safe_dump(config))

    r = client.delete(f"{INTEGRATIONS}/demo?cascade=true")

    assert r.status_code == 204
    stored_config = yaml.safe_load((data / "test.yaml").read_text())
    assert [i["type"] for i in stored_config["integrations"]] == ["entsoe"]
    assert "demo-balance" not in [resource["name"] for resource in stored_config["resources"]]
    assert "balance" not in [module["name"] for module in stored_config["modules"]]


# ── integrations a saved settings graph references ─────────────────────────


@pytest.fixture()
def evo() -> None:
    """The EvO integration, whose setup references tariffs - only installed with the private integrations."""
    pytest.importorskip("cofy.cloud.integrations.evo")


def test_an_integration_provides_the_ones_it_references_that_need_no_setup(client: TestClient, evo: None):
    r = client.post(INTEGRATIONS, json={"type": "evo", "credentials": {"value": "{}"}})

    assert r.status_code == 201
    assert {integration["type"] for integration in client.get(INTEGRATIONS).json()} >= {"evo", "energy_cost"}


def test_providing_an_integration_twice_gives_one(client: TestClient, evo: None):
    client.post(INTEGRATIONS, json={"type": "evo", "credentials": {"value": "{}"}})
    client.put(f"{INTEGRATIONS}/evo", json={"type": "evo", "name": "evo", "credentials": {"value": "{}"}})

    assert [i["type"] for i in client.get(INTEGRATIONS).json()].count("energy_cost") == 1


def test_a_provided_integration_whose_name_is_taken_by_another_type_is_explained(client: TestClient, evo: None):
    """The provided integration is created under its type's name; another type holding that name is
    reported clearly, not as a bare duplicate-name conflict."""
    client.post(INTEGRATIONS, json={"type": "demo", "name": "energy_cost"})

    r = client.post(INTEGRATIONS, json={"type": "evo", "credentials": {"value": "{}"}})

    assert r.status_code == 422
    assert "'energy_cost'" in r.json()["detail"]
    assert "rename that one first" in r.json()["detail"]


def test_a_provided_integration_cant_be_deleted_while_it_is_referenced(client: TestClient, evo: None):
    client.post(INTEGRATIONS, json={"type": "evo", "credentials": {"value": "{}"}})

    r = client.delete(f"{INTEGRATIONS}/energy_cost")

    assert r.status_code == 422
    assert "evo" in r.json()["detail"]
    assert client.delete(f"{INTEGRATIONS}/evo").status_code == 204
    assert client.delete(f"{INTEGRATIONS}/energy_cost").status_code == 204


# ── what the community can configure ──────────────────────────────────────


def test_each_type_of_integration_says_what_it_offers(client: TestClient):
    catalog = {entry["type"]: entry for entry in client.get(f"{COMMUNITY}/catalog/integrations").json()}

    assert {"kind": "source", "type": "entsoe_day_ahead"} in catalog["entsoe"]["offers"]
    assert {"kind": "tariff"} in catalog["energy_cost"]["offers"]
    assert {"kind": "member_source", "type": "demo_members"} in catalog["demo"]["offers"]


def test_an_integration_type_lists_the_resource_templates_it_provides(client: TestClient, demo_templates: None):
    catalog = {entry["type"]: entry for entry in client.get(f"{COMMUNITY}/catalog/integrations").json()}

    templates = catalog["demo"]["templates"]
    assert len(templates) == 1
    assert templates[0]["name"] == "demo-balance"
    assert templates[0]["type"] == "source"
    assert templates[0]["value"] == {"type": "demo_energy_balance"}
    # an integration type without templates says so with an empty list, not a missing one
    assert catalog["entsoe"]["templates"] == []


def test_adding_a_template_stores_its_resource(client: TestClient, data: Path, demo_templates: None):
    r = client.post(f"{INTEGRATIONS}/demo/resources", json={"templates": ["demo-balance"]})

    assert r.status_code == 201
    (created,) = r.json()
    assert created["name"] == "demo-balance"
    assert created["value"]["integration"] == {"type": "integration", "name": "demo"}
    stored_resources = yaml.safe_load((data / "test.yaml").read_text())["resources"]
    assert "demo-balance" in [resource["name"] for resource in stored_resources]


def test_adding_all_templates_skips_those_already_there(client: TestClient, demo_templates: None):
    client.post(f"{INTEGRATIONS}/demo/resources", json={"templates": ["demo-balance"]})

    r = client.post(f"{INTEGRATIONS}/demo/resources", json={})

    assert r.status_code == 201
    assert r.json() == []


def test_adding_a_template_whose_name_is_taken_suffixes_it(client: TestClient, demo_templates: None):
    client.post(f"{INTEGRATIONS}/demo/resources", json={"templates": ["demo-balance"]})

    r = client.post(f"{INTEGRATIONS}/demo/resources", json={"templates": ["demo-balance"]})

    assert r.status_code == 201
    assert [resource["name"] for resource in r.json()] == ["demo-balance-2"]


def test_adding_an_unknown_template_is_refused(client: TestClient, demo_templates: None):
    r = client.post(f"{INTEGRATIONS}/demo/resources", json={"templates": ["nope"]})

    assert r.status_code == 422
    assert "provides no template" in r.json()["detail"]


def test_a_template_holding_a_source_of_another_integration_is_refused(client: TestClient):
    original = DemoIntegration.resource_templates
    DemoIntegration.add_resource_templates(
        ResourceTemplate(type="source", name="wrong", value={"type": "entsoe_day_ahead"})
    )
    try:
        r = client.post(f"{INTEGRATIONS}/demo/resources", json={"templates": ["wrong"]})

        assert r.status_code == 422
        assert "reads from integration 'entsoe'" in r.json()["detail"]
    finally:
        DemoIntegration.resource_templates = original


def test_only_what_the_communitys_integrations_offer_can_be_configured(client: TestClient):
    resources = {entry["type"]: entry for entry in client.get(f"{COMMUNITY}/catalog/resources").json()}
    sources = resources["source"]["schema"]["$defs"]

    assert sources["EntsoeDayAheadTariffSourceSettings"] != {"not": {}}
    assert sources["DemoTariffSourceSettings"] != {"not": {}}
    assert sources["NedProductionForecastSourceSettings"] == {"not": {}}
    # Tariffs belong to the energy-cost integration, which the community doesn't have.
    assert "tariff" not in resources


# ── status ────────────────────────────────────────────────────────────────


def test_an_integration_with_nothing_to_check_says_so(client: TestClient):
    assert client.get(f"{INTEGRATIONS}/demo/status").json() == {"state": "unchecked"}


def test_an_integration_is_checked_with_its_decrypted_secrets(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    keys = []

    async def check(integration: EntsoeIntegration) -> bool:
        keys.append(integration.client.api_key)
        return True

    monkeypatch.setattr(EntsoeIntegration, "check", check)

    assert client.get(f"{INTEGRATIONS}/entsoe/status").json() == {"state": "connected"}
    assert keys == ["the-key"]


def test_an_integration_refused_by_its_system_is_failing(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    async def check(integration: EntsoeIntegration) -> bool:
        raise SourceUnauthorizedError("ENTSO-E refused the API key.")

    monkeypatch.setattr(EntsoeIntegration, "check", check)

    assert client.get(f"{INTEGRATIONS}/entsoe/status").json() == {
        "state": "failing",
        "detail": "ENTSO-E refused the API key.",
    }


def test_without_the_key_an_integration_with_an_encrypted_secret_cant_be_checked(data: Path):
    r = client_for(data, decryption_key=None).get(f"{INTEGRATIONS}/entsoe/status")

    assert r.json()["state"] == "failing"
    assert "is encrypted, but no key was given" in r.json()["detail"]
    assert "the-key" not in r.text
