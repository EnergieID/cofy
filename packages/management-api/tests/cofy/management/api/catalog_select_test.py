"""The catalog carries the select options a community's own stored configuration offers.

A schema node marked with `x-select` gets its provider's options injected when the catalog is served for a
community, so the provider sees that community's resources and integrations.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from cofy.api import ModuleSettings, Option, SelectContext, option_provider
from fastapi import FastAPI
from fastapi.testclient import TestClient

from cofy.management.errors import EXCEPTION_HANDLERS

from ..access_fixture import log_in_as_system_admin
from ..allowed_fixture import allowed_in, include_catalogs

PROVIDER_KEY = "catalog-test-options"
seen: list[SelectContext] = []


@option_provider(PROVIDER_KEY)
def _options(context: SelectContext) -> list[Option]:
    """One option per resource the community has, so the test can see the context the provider got."""
    seen.append(context)
    return [
        Option(value=resource.name, label=resource.name.replace("-", " ").title()) for resource in context.resources
    ]


class _OneMarkedEntry:
    """Stands in for the community's restrictions: one catalog entry whose schema has a marked node."""

    def catalog(self, family) -> dict:
        return {"timeseries": ModuleSettings.registry()["timeseries"]}

    def schema(self, settings) -> dict:
        return {
            "type": "object",
            "properties": {"pick": {"type": "string", "format": "select", "x-select": PROVIDER_KEY}},
        }


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    seen.clear()
    app = FastAPI(exception_handlers=EXCEPTION_HANDLERS)
    log_in_as_system_admin(app)
    community = {
        "type": "cofy_api",
        "integrations": [{"type": "energy_cost"}],
        "resources": [
            {
                "type": "tariff",
                "name": "shared-energy",
                "value": [{"start": "2025-01-01T00:00:00Z", "consumption": {"constant_cost": 20}}],
            }
        ],
    }
    (tmp_path / "test.yaml").write_text(yaml.safe_dump(community))
    allowed = allowed_in(tmp_path)
    monkeypatch.setattr(allowed, "restrictions", lambda slug, integrations=None: _OneMarkedEntry())
    include_catalogs(app, allowed, tmp_path)
    return TestClient(app, raise_server_exceptions=False)


def test_the_catalog_entry_carries_the_options_of_the_community_it_is_served_for(client: TestClient):
    r = client.get("/management/communities/test/catalog/modules")
    assert r.status_code == 200

    (entry,) = r.json()
    pick = entry["schema"]["properties"]["pick"]
    assert pick["x-options"] == [{"value": "shared-energy", "label": "Shared Energy"}]
    assert pick["enum"] == ["shared-energy"]


def test_the_provider_saw_the_community_and_its_resources(client: TestClient):
    client.get("/management/communities/test/catalog/modules")

    (context,) = seen
    assert context.slug == "test"
    assert [resource.name for resource in context.resources] == ["shared-energy"]
    assert [integration.type for integration in context.integrations] == ["energy_cost"]
