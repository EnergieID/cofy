"""The integrations an integration type declares it requires, and which provide themselves."""

from cofy.api import IntegrationSettings
from cofy.integrations.demo import DemoIntegrationSettings

from cofy.management.domain.requirements import provided_by_default


def test_an_integration_declares_what_it_requires_on_its_settings_class():
    original = DemoIntegrationSettings.requires
    try:
        DemoIntegrationSettings.requires = frozenset({"energy_cost"})
        assert DemoIntegrationSettings.requires == {"energy_cost"}
    finally:
        DemoIntegrationSettings.requires = original


def test_no_requirements_are_declared_by_default():
    assert IntegrationSettings.requires == set()
    assert DemoIntegrationSettings.requires == set()


def test_an_integration_without_configuration_provides_itself():
    assert provided_by_default("energy_cost")


def test_an_integration_with_required_configuration_does_not():
    assert not provided_by_default("entsoe")


def test_an_unknown_type_does_not():
    assert not provided_by_default("no-such-type")
