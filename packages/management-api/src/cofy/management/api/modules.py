from __future__ import annotations

import re
from typing import TYPE_CHECKING, Annotated

from cofy.api.module import ModuleSettings
from cofy.modules.discovery import discover_all_types
from fastapi import Path

from ..auth.access import Subject
from ..domain.allowed import AllowedTypes
from ..persitance.modules import ModulesPersistence
from ..policies.policy import Policy, PolicyRouter

# Import every installed module/source/format type,
discover_all_types()
if TYPE_CHECKING:
    # The runtime union below isn't a static type; the base class is the stand-in.
    AnyModuleSettings = ModuleSettings
else:
    AnyModuleSettings = ModuleSettings.union_type()


class ModulesRouter:
    def __init__(self, persitance: ModulesPersistence, allowed: AllowedTypes):
        self.persistence = persitance
        self.allowed = allowed
        self.router = PolicyRouter(
            subject=Subject.modules, prefix="/management/communities/{slug}/modules", tags=["Modules"]
        )
        self._register_routes()

    def _register_routes(self) -> None:
        self.router.add_api_route("", self.all, methods=["GET"], rule=Policy.all, response_model_exclude_unset=True)
        self.router.add_api_route(
            "/{module_type}/{name}", self.get, methods=["GET"], rule=Policy.get, response_model_exclude_unset=True
        )
        self.router.add_api_route(
            "", self.create, methods=["POST"], rule=Policy.create, status_code=201, response_model_exclude_unset=True
        )
        self.router.add_api_route(
            "/{module_type}/{name}", self.put, methods=["PUT"], rule=Policy.put, response_model_exclude_unset=True
        )
        self.router.add_api_route(
            "/{module_type}/{name}", self.delete, methods=["DELETE"], rule=Policy.delete, status_code=204
        )

    def all(
        self,
        slug: Annotated[str, Path(description="Community slug")],
    ) -> list[AnyModuleSettings]:
        return self.persistence.all(slug)

    def get(
        self,
        slug: str,
        module_type: str,
        name: str,
    ) -> AnyModuleSettings:
        return self.persistence.get(slug, module_type, name)

    def create(
        self,
        slug: str,
        payload: AnyModuleSettings,
    ) -> AnyModuleSettings:
        self.allowed.restrictions(slug).check(payload)
        return self.persistence.create(slug, self._named(slug, payload))

    def _named(self, slug: str, module: AnyModuleSettings) -> AnyModuleSettings:
        """Fill an empty name, generated from the module's source or its type, until it differs from the type's other modules."""
        if module.name:
            return module
        source = getattr(module, "source", None)
        source_type = getattr(source, "type", None)
        source_name = getattr(source, "name", "") if source_type == "resource" else ""
        if source_type and source_type != "resource":
            base = source_type
        elif source_name:
            base = source_name
        else:
            base = module.type
        base = re.sub(r"[^a-z0-9_-]", "-", base)
        taken = {existing.name for existing in self.persistence.all(slug) if existing.type == module.type}
        name, suffix = base, 2
        while name in taken:
            name = f"{base}-{suffix}"
            suffix += 1
        return module.model_copy(update={"name": name})

    def put(
        self,
        slug: str,
        module_type: str,
        name: str,
        payload: AnyModuleSettings,
    ) -> AnyModuleSettings:
        self._check_identity_matches_path(payload, module_type, name)
        self.allowed.restrictions(slug).check(payload)
        return self.persistence.replace(slug, module_type, name, payload)

    @staticmethod
    def _check_identity_matches_path(module: AnyModuleSettings, module_type: str, name: str) -> None:
        """Reject a PUT body whose (type, name) differs from the URL it was sent to."""
        if (module.type, module.name) != (module_type, name):
            raise ValueError(
                f"Module identity in body (type={module.type!r}, name={module.name!r}) must match "
                f"the URL path (type={module_type!r}, name={name!r})"
            )

    def delete(
        self,
        slug: str,
        module_type: str,
        name: str,
    ) -> None:
        self.persistence.delete(slug, module_type, name)
        return None
