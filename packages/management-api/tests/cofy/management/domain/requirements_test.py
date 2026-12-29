"""The integrations an integration type declares it requires, and which provide themselves."""

from cofy.api import IntegrationSettings
from cofy.integrations.demo import DemoIntegration, DemoIntegrationSettings

from cofy.management.domain.requirements import provided_by_default, required_integrations


def test_an_integration_declares_what_it_requires_on_its_class():
    assert required_integrations(DemoIntegrationSettings) == set()
    original = DemoIntegration.requires
    try:
        DemoIntegration.requires = frozenset({"energy_cost"})
        assert required_integrations(DemoIntegrationSettings) == {"energy_cost"}
    finally:
        DemoIntegration.requires = original


def test_a_settings_class_without_a_model_requires_nothing():
    assert required_integrations(IntegrationSettings) == set()


def test_an_integration_without_configuration_provides_itself():
    assert provided_by_default("energy_cost")


def test_an_integration_with_required_configuration_does_not():
    assert not provided_by_default("entsoe")


def test_an_unknown_type_does_not():
    assert not provided_by_default("no-such-type")
