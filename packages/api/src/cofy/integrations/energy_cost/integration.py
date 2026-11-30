from typing import Literal

from cofy.api import Integration, IntegrationSettings


class EnergyCostIntegrationSettings(IntegrationSettings):
    type: Literal["energy_cost"] = "energy_cost"


class EnergyCostIntegration(Integration, settings=EnergyCostIntegrationSettings):
    """Energy costs computed from tariffs, with the energy-cost library. It needs no account."""
