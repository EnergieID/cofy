"""A community's assets: CRUD, their credentials written encrypted and reported by their id, and what holds them."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from cofy.api import decrypt_secret, generate_keypair, secret_id
from fastapi import FastAPI
from fastapi.testclient import TestClient

from cofy.management.api.assets import AssetsRouter
from cofy.management.api.integrations import IntegrationsRouter
from cofy.management.errors import EXCEPTION_HANDLERS
from cofy.management.persitance.file.assets import FileAssetsPersistence
from cofy.management.persitance.file.integrations import FileIntegrationsPersistence
from cofy.management.persitance.file.modules import FileModulesPersistence
from cofy.management.persitance.file.resources import FileResourcesPersistence

from ..access_fixture import log_in_as_system_admin
from ..allowed_fixture import allowed_in, include_catalogs
from ..assets_fixture import StubRelaySettings  # registers the test asset types this file configures

COMMUNITY = "/management/communities/test"
ASSETS = f"{COMMUNITY}/assets"
INTEGRATIONS = f"{COMMUNITY}/integrations"
DECRYPTION_KEY, ENCRYPTION_KEY = generate_keypair()

RELAY = {"type": "test_relay", "name": "pv-depot", "rated_kw": 250}


def community_yaml(assets: list[dict] | None = None) -> dict:
    return {
        "type": "cofy_api",
        "integrations": [{"type": "test_device"}],
        "assets": assets or [RELAY],
        "resources": [],
        "modules": [],
    }


@pytest.fixture()
def data(tmp_path: Path) -> Path:
    (tmp_path / "test.yaml").write_text(yaml.safe_dump(community_yaml()))
    return tmp_path


def client_for(data: Path) -> TestClient:
    app = FastAPI(exception_handlers=EXCEPTION_HANDLERS)
    log_in_as_system_admin(app)
    allowed = allowed_in(data)
    app.include_router(
        AssetsRouter(
            FileAssetsPersistence(data),
            FileIntegrationsPersistence(data),
            FileModulesPersistence(data),
            FileResourcesPersistence(data),
            allowed,
            ENCRYPTION_KEY,
            DECRYPTION_KEY,
        ).router
    )
    app.include_router(
        IntegrationsRouter(
            FileIntegrationsPersistence(data),
            FileModulesPersistence(data),
            FileResourcesPersistence(data),
            allowed,
            ENCRYPTION_KEY,
            FileAssetsPersistence(data),
        ).router
    )
    include_catalogs(app, allowed, data)
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture()
def client(data: Path) -> TestClient:
    return client_for(data)


def test_assets_are_listed_and_readable(client: TestClient):
    # `fallback` sits at its default, so `exclude_unset` leaves it out, as everywhere in the API.
    assert client.get(ASSETS).json() == [{**RELAY, "rated_kw": 250.0}]
    assert client.get(f"{ASSETS}/pv-depot").json() == {**RELAY, "rated_kw": 250.0}


def test_an_asset_is_created_updated_and_deleted(client: TestClient, data: Path):
    created = client.post(ASSETS, json={"type": "test_cloud", "name": "turbine", "fallback_waiver": "for now"})
    assert created.status_code == 201
    # `fallback` sits at its default, so `exclude_unset` leaves it out, as everywhere in the API.
    assert created.json() == {"type": "test_cloud", "name": "turbine", "fallback_waiver": "for now"}

    changed = client.put(f"{ASSETS}/turbine", json={"type": "test_cloud", "name": "turbine", "fallback": "site"})
    assert changed.status_code == 200
    assert changed.json()["fallback"] == "site"

    assert client.delete(f"{ASSETS}/turbine").status_code == 204
    assert client.get(f"{ASSETS}/turbine").status_code == 404


def test_an_assets_type_cannot_change_and_its_name_must_match_the_path(client: TestClient):
    assert client.put(f"{ASSETS}/pv-depot", json={**RELAY, "type": "test_cloud"}).status_code == 422
    assert client.put(f"{ASSETS}/pv-depot", json={**RELAY, "name": "other"}).status_code == 422


def test_an_asset_of_a_type_whose_integration_is_missing_is_refused(client: TestClient, data: Path):
    (data / "other.yaml").write_text(yaml.safe_dump({"type": "cofy_api", "integrations": [], "assets": []}))

    response = client.post("/management/communities/other/assets", json=RELAY)

    assert response.status_code == 422
    assert "unknown integration 'test_device'" in response.text


def test_a_disallowed_asset_type_is_refused(client: TestClient, data: Path):
    allowed = allowed_in(data)
    allowed.set_allowed("test", "asset", "test_relay", False)

    response = client.post(ASSETS, json={"type": "test_relay", "name": "second"})

    assert response.status_code == 422
    assert "not allowed" in response.text


def test_a_credential_is_stored_encrypted_and_reported_by_its_id(client: TestClient, data: Path):
    created = client.post(ASSETS, json={**RELAY, "name": "with-cred", "credential": {"value": "the-credential"}})
    assert created.status_code == 201
    reported = created.json()["credential"]

    # The stored value comes back decrypted only to the code holding the private key.
    stored = yaml.safe_load((data / "test.yaml").read_text())
    encrypted = next(a for a in stored["assets"] if a["name"] == "with-cred")["credential"]["encrypted"]
    assert reported == {"stored": secret_id(encrypted)}
    assert decrypt_secret(encrypted, DECRYPTION_KEY) == "the-credential"

    # Reported by its stored id again, and only replaced by giving a value.
    changed = client.put(
        f"{ASSETS}/with-cred", json={**RELAY, "name": "with-cred", "credential": {"stored": reported["stored"]}}
    )
    assert changed.json()["credential"] == reported


def test_credentials_can_be_revealed_once_stored_but_never_read_back_in_a_listing(client: TestClient, data: Path):
    created = client.post(
        ASSETS,
        json={**RELAY, "name": "device", "credentials": {"username": "test.device", "password": {"value": "s3cret"}}},
    )
    assert created.status_code == 201
    # stored encrypted, reported by id only - the listing and the get agree
    assert created.json()["credentials"]["password"] == {"stored": created.json()["credentials"]["password"]["stored"]}
    assert "s3cret" not in client.get(ASSETS).text and "s3cret" not in client.get(f"{ASSETS}/device").text

    # the installer handover: POST reveal-credentials returns the plain text, and only that route does
    revealed = client.post(f"{ASSETS}/device/reveal-credentials")
    assert revealed.status_code == 200
    assert revealed.json() == {"username": "test.device", "password": "s3cret"}

    # an asset without stored credentials has nothing to reveal
    assert client.post(f"{ASSETS}/pv-depot/reveal-credentials").status_code == 404


def test_create_runs_the_assets_prepared_for_create_hook(client: TestClient, data: Path):
    created = client.post(ASSETS, json={"type": "test_generated", "name": "gen-1"})
    assert created.status_code == 201
    assert created.json()["generated"] == "gen-test-gen-1"

    given = client.post(ASSETS, json={"type": "test_generated", "name": "gen-2", "generated": "given"})
    assert given.json()["generated"] == "given"


def test_deleting_an_integration_an_asset_is_on_is_refused(client: TestClient):
    response = client.delete(f"{INTEGRATIONS}/test_device")

    assert response.status_code == 409
    assert "asset pv-depot" in response.text


def test_the_catalog_leaves_out_what_the_integration_does_not_offer(client: TestClient, data: Path):
    (data / "empty.yaml").write_text(yaml.safe_dump({"type": "cofy_api", "integrations": [], "assets": []}))
    empty = client_for(data)

    here = client.get(f"{COMMUNITY}/catalog/assets").json()
    there = empty.get("/management/communities/empty/catalog/assets").json()

    assert [entry["type"] for entry in here] == ["test_cloud", "test_generated", "test_relay"]
    relay = next(entry for entry in here if entry["type"] == "test_relay")
    assert relay["description"] == StubRelaySettings.describe()
    assert there == []
