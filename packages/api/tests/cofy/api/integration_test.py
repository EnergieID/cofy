import re
from typing import ClassVar, Literal

import pytest
from pydantic import ValidationError

from cofy.api import (
    CofyAPI,
    IntegrationRef,
    IntegrationSettings,
    Requirements,
    ResourceTemplate,
    finalize,
    integration_of,
    materialize_templates,
    templates_of,
)
from cofy.api.cofy_api import CofyAPISettings
from cofy.integrations.demo import DemoIntegration, DemoIntegrationSettings
from cofy.integrations.energy_cost import EnergyCostIntegration, TariffResourceSettings
from cofy.integrations.entsoe import EntsoeDayAheadTariffSourceSettings, EntsoeIntegration, EntsoeIntegrationSettings
from cofy.modules.discovery import discover_installed_types
from cofy.modules.simultaneity import SimultaneitySourceSettings

discover_installed_types()

ENTSOE = {"type": "entsoe", "api_key": {"value": "k"}}


def config(modules: list[dict], integrations: list[dict], resources: list[dict] | None = None) -> dict:
    return {"type": "cofy_api", "modules": modules, "integrations": integrations, "resources": resources or []}


def tariff(name: str, source: dict) -> dict:
    return {"type": "tariff", "name": name, "source": source}


def test_a_source_reads_from_the_integration_named_after_its_type_by_default():
    cofy = CofyAPI.create(config([tariff("be", {"type": "entsoe_day_ahead"})], [ENTSOE]))

    assert cofy.modules[0].source.client.api_key == "k"


def test_every_source_reading_from_an_integration_shares_it():
    cofy = CofyAPI.create(
        config(
            [
                tariff("be", {"type": "entsoe_day_ahead", "country_code": "BE"}),
                tariff("nl", {"type": "entsoe_day_ahead", "country_code": "NL"}),
            ],
            [ENTSOE],
        )
    )

    be, nl = cofy.modules
    assert be.source.client is nl.source.client


def test_a_second_integration_of_a_type_is_referred_to_by_its_name():
    cofy = CofyAPI.create(
        config(
            [tariff("other", {"type": "entsoe_day_ahead", "integration": {"name": "other"}})],
            [ENTSOE, {"type": "entsoe", "name": "other", "api_key": {"value": "other-key"}}],
        )
    )

    assert cofy.modules[0].source.client.api_key == "other-key"


@pytest.mark.parametrize(
    ("integrations", "source", "message"),
    [
        ([], {"type": "entsoe_day_ahead"}, "unknown integration 'entsoe'"),
        (
            [{"type": "ned", "name": "entsoe", "api_key": {"value": "k"}}],
            {"type": "entsoe_day_ahead"},
            "'entsoe' is a ned, where an entsoe is expected",
        ),
        ([ENTSOE, ENTSOE], {"type": "entsoe_day_ahead"}, "'entsoe' is used more than once"),
    ],
    ids=["missing", "other_type", "duplicate_name"],
)
def test_a_reference_to_an_integration_must_fit_one(integrations, source, message):
    finalize()
    with pytest.raises(ValidationError, match=message):
        CofyAPISettings.model_validate(config([tariff("be", source)], integrations))


def test_a_default_reference_is_left_out_when_written():
    finalize()
    settings = CofyAPISettings.model_validate(config([tariff("be", {"type": "entsoe_day_ahead"})], [ENTSOE]))

    assert settings.model_dump(exclude_unset=True)["modules"][0]["source"] == {"type": "entsoe_day_ahead"}


def test_kinds_of_community_data_belong_to_an_integration_too():
    finalize()
    tariff_resource = {
        "type": "tariff",
        "name": "contract",
        "value": [{"start": "2024-01-01T00:00:00+01:00", "consumption": {"constant_cost": 1.0}}],
    }

    with pytest.raises(ValidationError, match="unknown integration 'energy_cost'"):
        CofyAPISettings.model_validate(config([], [], [tariff_resource]))
    CofyAPISettings.model_validate(config([], [{"type": "energy_cost"}], [tariff_resource]))


def test_what_an_integration_offers_follows_from_its_field():
    assert integration_of(EntsoeDayAheadTariffSourceSettings) == "entsoe"
    assert integration_of(TariffResourceSettings) == "energy_cost"
    # Computed from other sources, it reads from no integration itself.
    assert integration_of(SimultaneitySourceSettings) is None


def test_an_integration_declares_what_it_requires_on_its_settings_class():
    assert DemoIntegrationSettings.requires == ()
    original = DemoIntegrationSettings.requires
    try:
        DemoIntegrationSettings.requires = (EnergyCostIntegration,)
        assert DemoIntegrationSettings.requires == (EnergyCostIntegration,)
    finally:
        DemoIntegrationSettings.requires = original


def test_a_settings_class_declares_requires_annotated_with_the_alias():
    # The alias, not the inline tuple[type[Integration], ...]: the class's own `type` field shadows the builtin
    # where pydantic evaluates the annotation, which breaks the inline form.
    class CustomIntegrationSettings(IntegrationSettings):
        type: Literal["custom"] = "custom"
        requires: ClassVar[Requirements] = (EnergyCostIntegration,)

    assert CustomIntegrationSettings.requires == (EnergyCostIntegration,)


def test_an_integration_types_name_and_when_it_provides_itself():
    assert DemoIntegration.type_name() == "demo"
    assert EnergyCostIntegration.type_name() == "energy_cost"
    # No configuration of its own beyond its type: created automatically while it is referenced.
    assert EnergyCostIntegration.default_settings() is not None
    # Credentials are required: left to the person configuring the community.
    assert EntsoeIntegration.default_settings() is None


def test_templates_are_declared_on_the_integration_class_and_found_by_type():
    original = DemoIntegration.resource_templates
    try:
        assert templates_of("demo") == ()
        DemoIntegration.add_resource_templates(
            ResourceTemplate(type="member_source", name="members", value={"type": "demo_members"})
        )
        assert [template.name for template in templates_of("demo")] == ["members"]
        assert templates_of("entsoe") == ()
    finally:
        DemoIntegration.resource_templates = original
    assert templates_of("demo") == ()


def test_materializing_a_template_gives_a_resource_scoped_to_the_instance():
    finalize()
    original = DemoIntegration.resource_templates
    try:
        DemoIntegration.add_resource_templates(
            ResourceTemplate(type="member_source", name="members", value={"type": "demo_members"})
        )
        integration = DemoIntegrationSettings.model_validate({"type": "demo"})
        (resource,) = materialize_templates(integration, ["members"], [])

        assert resource.type == "member_source"
        assert resource.name == "demo-members"
        assert resource.value.type == "demo_members"
        # The value's type reads from the demo integration, so the ref to it is filled in.
        assert resource.value.integration.name == "demo"
    finally:
        DemoIntegration.resource_templates = original


def test_materializing_a_template_materializes_the_sibling_templates_it_declares_first():
    finalize()
    original = DemoIntegration.resource_templates
    try:
        DemoIntegration.add_resource_templates(
            ResourceTemplate(
                type="source",
                name="prices",
                value={"type": "simultaneity", "sources": [{"type": "resource", "name": "raw"}]},
                reads=("raw",),
            ),
            ResourceTemplate(type="source", name="raw", value={"type": "demo_energy_balance"}),
        )
        integration = DemoIntegrationSettings.model_validate({"type": "demo"})
        created = materialize_templates(integration, ["prices"], [])

        assert [resource.name for resource in created] == ["demo-raw", "demo-prices"]
        assert created[1].value.sources[0].name == "demo-raw"
    finally:
        DemoIntegration.resource_templates = original


def test_materializing_references_a_sibling_template_that_already_exists_instead_of_duplicating_it():
    finalize()
    original = DemoIntegration.resource_templates
    try:
        DemoIntegration.add_resource_templates(
            ResourceTemplate(
                type="source",
                name="prices",
                value={"type": "simultaneity", "sources": [{"type": "resource", "name": "raw"}]},
                reads=("raw",),
            ),
            ResourceTemplate(type="source", name="raw", value={"type": "demo_energy_balance"}),
        )
        integration = DemoIntegrationSettings.model_validate({"type": "demo"})
        existing = materialize_templates(integration, ["raw"], [])
        (created,) = materialize_templates(integration, ["prices"], existing)

        assert created.name == "demo-prices"
        assert created.value.sources[0].name == "demo-raw"
    finally:
        DemoIntegration.resource_templates = original


def test_materializing_a_template_whose_name_is_taken_is_refused():
    finalize()
    original = DemoIntegration.resource_templates
    try:
        DemoIntegration.add_resource_templates(
            ResourceTemplate(type="member_source", name="members", value={"type": "demo_members"})
        )
        integration = DemoIntegrationSettings.model_validate({"type": "demo"})
        (first,) = materialize_templates(integration, ["members"], [])
        with pytest.raises(ValueError, match="already exists"):
            materialize_templates(integration, ["members"], [first])
    finally:
        DemoIntegration.resource_templates = original


def test_materializing_all_templates_skips_the_ones_already_there():
    finalize()
    original = DemoIntegration.resource_templates
    try:
        DemoIntegration.add_resource_templates(
            ResourceTemplate(type="member_source", name="members", value={"type": "demo_members"}),
            ResourceTemplate(type="source", name="raw", value={"type": "demo_energy_balance"}),
        )
        integration = DemoIntegrationSettings.model_validate({"type": "demo"})
        (existing,) = materialize_templates(integration, ["members"], [])
        created = materialize_templates(integration, None, [existing])

        assert [resource.name for resource in created] == ["demo-raw"]
    finally:
        DemoIntegration.resource_templates = original


def test_materializing_scopes_names_and_references_to_each_integration_instance():
    finalize()
    original = DemoIntegration.resource_templates
    try:
        DemoIntegration.add_resource_templates(
            ResourceTemplate(
                type="source",
                name="prices",
                value={"type": "simultaneity", "sources": [{"type": "resource", "name": "raw"}]},
                reads=("raw",),
            ),
            ResourceTemplate(type="source", name="raw", value={"type": "demo_energy_balance"}),
        )
        second = DemoIntegrationSettings.model_validate({"type": "demo", "name": "second"})
        created = materialize_templates(second, None, [])

        assert [resource.name for resource in created] == ["second-raw", "second-prices"]
        assert created[0].value.integration.name == "second"
        assert created[1].value.sources[0].name == "second-raw"
    finally:
        DemoIntegration.resource_templates = original


def test_materializing_refuses_an_unknown_template_or_a_reference_to_nothing():
    finalize()
    original = DemoIntegration.resource_templates
    try:
        DemoIntegration.add_resource_templates(
            ResourceTemplate(type="member_source", name="members", value={"type": "demo_members"}),
            ResourceTemplate(
                type="source",
                name="prices",
                value={"type": "simultaneity", "sources": [{"type": "resource", "name": "missing"}]},
            ),
            ResourceTemplate(
                type="source",
                name="undeclared",
                value={"type": "simultaneity", "sources": [{"type": "resource", "name": "members"}]},
            ),
        )
        integration = DemoIntegrationSettings.model_validate({"type": "demo"})
        with pytest.raises(ValueError, match="provides no template"):
            materialize_templates(integration, ["nope"], [])
        with pytest.raises(ValueError, match="doesn't exist"):
            materialize_templates(integration, ["prices"], [])
        # A ref to a sibling template must be declared in `reads`, not inferred from the value.
        with pytest.raises(ValueError, match="without declaring it in `reads`"):
            materialize_templates(integration, ["undeclared"], [])
    finally:
        DemoIntegration.resource_templates = original


def test_materializing_refuses_a_template_that_declares_its_own_integration_reference():
    """The integration ref is injected where the value's type reads from the integration, never declared."""
    finalize()
    original = DemoIntegration.resource_templates
    try:
        DemoIntegration.add_resource_templates(
            ResourceTemplate(
                type="member_source",
                name="members",
                value={"type": "demo_members", "integration": {"type": "integration", "name": "other"}},
            )
        )
        integration = DemoIntegrationSettings.model_validate({"type": "demo"})
        with pytest.raises(ValueError, match="injected, not declared"):
            materialize_templates(integration, ["members"], [])
    finally:
        DemoIntegration.resource_templates = original


def test_what_is_left_unnamed_is_named_after_its_type():
    settings = CofyAPISettings.model_validate(config([tariff("be", {"type": "entsoe_day_ahead"})], [ENTSOE]))

    assert settings.integrations[0].name == "entsoe"
    assert settings.modules[0].source.integration.name == "entsoe"  # ty: ignore[missing-attribute]
    assert (
        EntsoeDayAheadTariffSourceSettings(integration=IntegrationRef[EntsoeIntegrationSettings]()).integration.name
        == "entsoe"
    )


def test_what_the_published_schema_holds_a_name_to_accepts_one_left_empty():
    """An empty name is named after its type before the pattern is checked, so what the console
    validates against has to accept it too."""
    schema = EntsoeIntegrationSettings.model_json_schema()["properties"]["name"]

    assert re.search(schema["pattern"], "") is not None
    assert re.search(schema["pattern"], "other") is not None
    assert re.search(schema["pattern"], "has space") is None


@pytest.mark.asyncio
async def test_an_integration_without_anything_to_check_says_so():
    assert await DemoIntegration().check() is False
