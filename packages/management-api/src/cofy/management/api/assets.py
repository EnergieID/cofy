"""CRUD over a community's assets, whose credentials are written encrypted and only ever reported by their id."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from typing import TYPE_CHECKING, Annotated, Any

from cofy.api import AssetSettings, Secret, decrypt_secret, storing_secrets
from cofy.api.references import iter_models
from cofy.modules.discovery import discover_all_types
from fastapi import Depends, Path
from pydantic import BaseModel

from ..auth.access import Subject
from ..domain.allowed import AllowedTypes
from ..errors import DecryptionKeyNotConfiguredError, ResourceNotFoundError
from ..persitance.assets import AssetsPersistence
from ..persitance.integrations import IntegrationsPersistence
from ..persitance.modules import ModulesPersistence
from ..persitance.resources import ResourcesPersistence
from ..policies.policy import Policy, PolicyRouter

logger = logging.getLogger(__name__)

# Import every installed type, so the union below is complete.
discover_all_types()
if TYPE_CHECKING:
    # The runtime union below isn't a static type; the base class is the stand-in.
    AnyAssetSettings = AssetSettings
else:
    # Replaced when a router is built: asset types register wherever a device integration is
    # imported, which may be after this module - in a test, say.
    AnyAssetSettings: Any = AssetSettings


class AssetsRouter:
    """A community's assets, each on the device integration that reaches it.

    A credential on an asset is reported by its id, which keeps it in a write; a value replaces it.
    """

    def __init__(
        self,
        persistence: AssetsPersistence,
        integrations: IntegrationsPersistence,
        modules: ModulesPersistence,
        resources: ResourcesPersistence,
        allowed: AllowedTypes,
        encryption_key: str,
        decryption_key: str | None = None,
    ):
        globals()["AnyAssetSettings"] = AssetSettings.union_type()
        self.persistence = persistence
        self.integrations = integrations
        self.modules = modules
        self.resources = resources
        self.allowed = allowed
        self.encryption_key = encryption_key
        self.decryption_key = decryption_key
        self.router = PolicyRouter(
            subject=Subject.assets, prefix="/management/communities/{slug}/assets", tags=["Assets"]
        )
        self.router.add_api_route("", self.all, methods=["GET"], rule=Policy.all, response_model_exclude_unset=True)
        self.router.add_api_route(
            "/{name}", self.get, methods=["GET"], rule=Policy.get, response_model_exclude_unset=True
        )
        storing = [Depends(self.storing)]
        self.router.add_api_route(
            "",
            self.create,
            methods=["POST"],
            rule=Policy.create,
            status_code=201,
            response_model_exclude_unset=True,
            dependencies=storing,
        )
        self.router.add_api_route(
            "/{name}",
            self.put,
            methods=["PUT"],
            rule=Policy.put,
            response_model_exclude_unset=True,
            dependencies=storing,
        )
        self.router.add_api_route("/{name}", self.delete, methods=["DELETE"], rule=Policy.delete, status_code=204)
        self.router.add_api_route(
            "/{name}/reveal-credentials",
            self.reveal_credentials,
            methods=["POST"],
            rule=Policy.put,
            response_model=RevealedCredentials,
        )

    def all(self, slug: Annotated[str, Path(description="Community slug")]) -> list[AnyAssetSettings]:
        return self.persistence.all(slug)

    def get(self, slug: str, name: str) -> AnyAssetSettings:
        return self.persistence.get(slug, name)

    def create(self, slug: str, payload: AnyAssetSettings) -> AnyAssetSettings:
        self.allowed.restrictions(slug).check(payload)
        # inside the storing context (a dependency of this route): a generated credential is stored encrypted
        payload = payload.prepared_for_create(slug)
        return self.persistence.create(slug, payload)

    def put(self, slug: str, name: str, payload: AnyAssetSettings) -> AnyAssetSettings:
        if payload.name != name:
            raise ValueError(f"Asset name in body ({payload.name!r}) must match the URL path ({name!r})")
        self.allowed.restrictions(slug).check(payload)
        stored = self.persistence.get(slug, name)
        if stored.type != payload.type:
            raise ValueError(f"Asset {name!r} is {stored.type!r}; its type can't change")
        return self.persistence.replace(slug, name, payload)

    async def storing(self, slug: str, name: str | None = None) -> AsyncIterator[None]:
        """While the body is validated, store its secrets: values encrypted, and ids taken for the asset's own."""
        try:
            stored = self.persistence.get(slug, name) if name is not None else None
        except ResourceNotFoundError:
            stored = None
        with storing_secrets(self.encryption_key, [m for m in iter_models(stored) if isinstance(m, Secret)]):
            yield

    def delete(self, slug: str, name: str) -> None:
        self.persistence.get(slug, name)
        self.persistence.delete(slug, name)

    def reveal_credentials(self, slug: str, name: str) -> RevealedCredentials:
        """The asset's broker credential in plain text, for the installer to hand to the device.

        Requires update on assets (the installer role): revealing a device credential is a privileged
        act, so it is logged with who asked.
        """
        asset = self.persistence.get(slug, name)
        credentials = getattr(asset, "credentials", None)
        password = getattr(credentials, "password", None)
        if credentials is None or password is None or password.encrypted is None:
            raise ResourceNotFoundError(f"Asset {name!r} has no stored credential to reveal")
        if self.decryption_key is None:
            raise DecryptionKeyNotConfiguredError("no decryption key is configured, so no credential can be revealed")
        logger.warning("Revealed the broker credential of asset %r in community %r", name, slug)
        return RevealedCredentials(
            username=credentials.username, password=decrypt_secret(password.encrypted, self.decryption_key)
        )


class RevealedCredentials(BaseModel):
    """A device credential in plain text - the installer handover; never stored or logged by the API."""

    username: str
    password: str
