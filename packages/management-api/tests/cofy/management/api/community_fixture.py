"""A community using every kind of reference, for the resource, integration and usage tests."""

from __future__ import annotations

from pathlib import Path

import yaml
from cofy.api import generate_keypair
from fastapi import FastAPI
from fastapi.testclient import TestClient

from cofy.management.api.integrations import IntegrationsRouter
from cofy.management.api.modules import ModulesRouter
from cofy.management.api.resources import ResourcesRouter
from cofy.management.errors import EXCEPTION_HANDLERS
from cofy.management.persitance.file.assets import FileAssetsPersistence
from cofy.management.persitance.file.integrations import FileIntegrationsPersistence
from cofy.management.persitance.file.modules import FileModulesPersistence
from cofy.management.persitance.file.resources import FileResourcesPersistence

from ..access_fixture import log_in_as_system_admin
from ..allowed_fixture import allowed_in, include_catalogs

COMMUNITY = "/management/communities/test"
DECRYPTION_KEY, ENCRYPTION_KEY = generate_keypair()


def ref(name: str) -> dict:
    return {"type": "resource", "name": name}


def write_community(path: Path) -> None:
    """Two integrations - one sources read from, one nothing does - two sources, and a module using one."""
    community = {
        "type": "cofy_api",
        "integrations": [
            {"type": "entsoe", "description": "ENTSO-E", "api_key": {"value": "secret-key"}},
            {"type": "energyid", "api_key": {"value": "spare-secret"}},
            {"type": "energy_cost"},
            {"type": "demo"},
        ],
        "resources": [
            {
                "type": "source",
                "name": "day_ahead",
                "value": {
                    "type": "entsoe_day_ahead",
                    "country_code": "BE",
                },
            },
            {
                "type": "source",
                "name": "unused",
                "value": {
                    "type": "entsoe_day_ahead",
                },
            },
        ],
        "modules": [{"type": "tariff", "name": "spot", "source": ref("day_ahead")}],
    }
    (path / "test.yaml").write_text(yaml.safe_dump(community))


def client_for(path: Path) -> TestClient:
    app = FastAPI(exception_handlers=EXCEPTION_HANDLERS)
    log_in_as_system_admin(app)
    modules, resources, integrations = (
        FileModulesPersistence(path),
        FileResourcesPersistence(path),
        FileIntegrationsPersistence(path),
    )
    allowed = allowed_in(path)
    app.include_router(ModulesRouter(modules, allowed).router)
    app.include_router(ResourcesRouter(resources, modules, allowed).router)
    app.include_router(
        IntegrationsRouter(
            integrations, modules, resources, allowed, ENCRYPTION_KEY, FileAssetsPersistence(path)
        ).router
    )
    include_catalogs(app, allowed, path)
    return TestClient(app, raise_server_exceptions=False)


def stored(path: Path) -> dict:
    return yaml.safe_load((path / "test.yaml").read_text())
