"""Fixtures for the management API tests."""

import pytest
from cofy.api import ResourceTemplate
from cofy.integrations.demo import DemoIntegration


@pytest.fixture()
def demo_templates():
    """The demo integration of the fixture community provides one source as a template."""
    original = DemoIntegration.resource_templates
    DemoIntegration.add_resource_templates(
        ResourceTemplate(type="source", name="demo-balance", value={"type": "demo_energy_balance"})
    )
    yield
    DemoIntegration.resource_templates = original
