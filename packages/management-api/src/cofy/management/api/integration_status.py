"""Whether a community's integration works with its settings, by trying it as its sources would."""

from __future__ import annotations

import logging
from enum import StrEnum
from typing import Annotated

from cofy.api import DECRYPTION_KEY, SourceError
from fastapi import Path
from pydantic import BaseModel, Field

from ..auth.access import Subject
from ..persitance.integrations import IntegrationsPersistence
from ..policies.policy import Policy, PolicyRouter

logger = logging.getLogger(__name__)


class IntegrationState(StrEnum):
    connected = "connected"
    unchecked = "unchecked"
    failing = "failing"


class IntegrationStatus(BaseModel):
    state: IntegrationState = Field(
        description="`connected` when the outside system accepted the settings, `unchecked` when the integration has "
        "nothing to check, and `failing` when it can't be used."
    )
    detail: str | None = Field(None, description="What went wrong, when it is failing.")


class IntegrationStatusRouter:
    """The status of each integration, checked with the key its secrets decrypt with, if there is one."""

    def __init__(self, integrations: IntegrationsPersistence, decryption_key: str | None):
        self.integrations = integrations
        self.decryption_key = decryption_key
        self.router = PolicyRouter(
            subject=Subject.integrations,
            prefix="/management/communities/{slug}/integrations/{name}/status",
            tags=["Integrations"],
        )
        self.router.add_api_route("", self.get, methods=["GET"], rule=Policy.get, response_model_exclude_none=True)

    async def get(
        self,
        slug: Annotated[str, Path(description="Community slug")],
        name: Annotated[str, Path(description="Integration name")],
    ) -> IntegrationStatus:
        stored = self.integrations.get(slug, name)
        try:
            # Stored without the key; given it again to reveal what its secrets hold.
            settings = type(stored).model_validate(
                stored.model_dump(round_trip=True), context={DECRYPTION_KEY: self.decryption_key}
            )
            checked = await settings.convert().check()
        # Both say what is wrong with the settings themselves, never what a secret holds.
        except (SourceError, ValueError) as exc:
            return IntegrationStatus(state=IntegrationState.failing, detail=str(exc))
        except Exception:
            logger.exception("Integration %r of community %r couldn't be checked", name, slug)
            return IntegrationStatus(state=IntegrationState.failing, detail="The integration couldn't be checked.")
        return IntegrationStatus(state=IntegrationState.connected if checked else IntegrationState.unchecked)
