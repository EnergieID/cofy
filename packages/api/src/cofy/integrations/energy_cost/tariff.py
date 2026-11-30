from typing import ClassVar, Literal

from pydantic import Field

from cofy.api import IntegrationRef, Resource, ResourceSettings, integration_field
from energy_cost import Tariff

from .integration import EnergyCostIntegrationSettings


class TariffResourceSettings(ResourceSettings):
    type: Literal["tariff"] = "tariff"
    integration: IntegrationRef[EnergyCostIntegrationSettings] = integration_field(
        "The energy-cost integration the tariff belongs to."
    )
    # It only places the tariff with its integration, which the tariff itself doesn't need.
    _not_converted: ClassVar[frozenset[str]] = frozenset({"type", "integration"})
    value: Tariff = Field(description="The tariff's versions over time, each with the formulas for its costs.")


class TariffResource(Resource, settings=TariffResourceSettings):
    """An energy cost tariff."""
