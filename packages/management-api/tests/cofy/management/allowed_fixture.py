"""Which types communities may configure, for tests, kept beside the data they use."""

from __future__ import annotations

from pathlib import Path

from cofy.api import IntegrationSettings, ModuleSettings, ResourceSettings
from fastapi import FastAPI

from cofy.management.api.catalog import CatalogRouter
from cofy.management.auth.access import Subject
from cofy.management.domain.allowed import AllowedTypes
from cofy.management.persitance.file.allowed import FileAllowedPersistence
from cofy.management.persitance.file.integrations import FileIntegrationsPersistence
from cofy.management.persitance.file.resources import FileResourcesPersistence


def allowed_types_in(data: Path) -> FileAllowedPersistence:
    return FileAllowedPersistence(data / "access" / "allowed.yaml")


def allowed_in(data: Path) -> AllowedTypes:
    return AllowedTypes(allowed_types_in(data))


def include_catalogs(app: FastAPI, allowed: AllowedTypes, data: Path) -> None:
    """Have *app* serve the module, resource and integration catalogs of the communities in *data*, as the management
    API does."""
    for family, subject, path in (
        (ModuleSettings, Subject.modules, "modules"),
        (ResourceSettings, Subject.resources, "resources"),
        (IntegrationSettings, Subject.integrations, "integrations"),
    ):
        catalog = CatalogRouter(
            allowed,
            FileIntegrationsPersistence(data),
            FileResourcesPersistence(data),
            family,
            subject=subject,
            path=path,
            tag=f"{path} catalog",
        )
        app.include_router(catalog.router)
