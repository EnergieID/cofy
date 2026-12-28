"""The integrations a settings graph references through its referable fields, and which provide themselves."""

from __future__ import annotations

from typing import Annotated

import cofy.integrations.energy_cost  # noqa: F401 - importing registers the tariff kind and the integration
from cofy.api import BaseSettingsModel, Referable
from energy_cost import Tariff

from cofy.management.domain.requirements import provided_by_default, required_integrations


class HoldsTariff(BaseSettingsModel):
    tariff: Annotated[Tariff, Referable("tariff")]


class HoldsNothing(BaseSettingsModel):
    name: str = ""


class Outer(BaseSettingsModel):
    inner: HoldsTariff
    maybe: HoldsTariff | None = None
    items: list[HoldsTariff] = []


class Recursive(BaseSettingsModel):
    tariff: Annotated[Tariff, Referable("tariff")]
    child: Recursive | None = None


def test_a_referable_field_requires_the_integration_its_kind_belongs_to():
    assert required_integrations(HoldsTariff) == {"energy_cost"}


def test_nested_and_wrapped_fields_are_walked():
    assert required_integrations(Outer) == {"energy_cost"}


def test_a_settings_without_referable_fields_requires_nothing():
    assert required_integrations(HoldsNothing) == set()


def test_a_recursive_settings_terminates():
    assert required_integrations(Recursive) == {"energy_cost"}


def test_an_integration_without_configuration_provides_itself():
    assert provided_by_default("energy_cost")


def test_an_integration_with_required_configuration_does_not():
    assert not provided_by_default("entsoe")


def test_an_unknown_type_does_not():
    assert not provided_by_default("no-such-type")
