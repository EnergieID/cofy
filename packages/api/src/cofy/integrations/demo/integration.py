from typing import Literal

from cofy.api import Integration, IntegrationRef, IntegrationSettings, integration_field


class DemoIntegrationSettings(IntegrationSettings):
    type: Literal["demo"] = "demo"


class DemoIntegration(Integration, settings=DemoIntegrationSettings):
    """Made-up data, to try COFY out without an account anywhere."""


def demo_integration_field():
    return integration_field("The demo integration this source belongs to.")


DemoIntegrationReference = IntegrationRef[DemoIntegrationSettings]
"""A demo source's integration."""
