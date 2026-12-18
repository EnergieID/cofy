import re

import pytest
from pydantic import ValidationError

from cofy.api import (
    CofyAPI,
    IntegrationRef,
    OfferedResource,
    Output,
    finalize,
    integration_of,
    offered_resources,
    outputs_of,
    register_outputs,
    register_resources,
)
from cofy.api.cofy_api import CofyAPISettings
from cofy.integrations.demo import DemoIntegration, DemoMembersSource
from cofy.integrations.energy_cost import TariffResourceSettings
from cofy.integrations.entsoe import EntsoeDayAheadTariffSourceSettings, EntsoeIntegrationSettings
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


def test_ready_made_outputs_are_registered_per_integration_type():
    register_outputs("demo", [Output(name="members", module="members", source={"type": "demo_members"})])
    try:
        assert [output.name for output in outputs_of("demo")] == ["members"]
        assert outputs_of("entsoe") == ()
    finally:
        register_outputs("demo", [])
    assert outputs_of("demo") == ()


def test_an_integration_offers_its_outputs_as_ready_made_resources():
    finalize()
    register_outputs("demo", [Output(name="members", module="members", source={"type": "demo_members"})])
    try:
        settings = CofyAPISettings.model_validate(config([], [{"type": "demo"}]))
        (offered,) = offered_resources(settings.integrations)

        assert offered.type == "member_source"
        assert offered.name == "members"
        assert offered.value.type == "demo_members"
        assert offered.value.integration.name == "demo"
    finally:
        register_outputs("demo", [])


def test_a_module_can_serve_an_offered_resource_instead_of_a_configured_one():
    finalize()
    register_outputs("demo", [Output(name="members", module="members", source={"type": "demo_members"})])
    try:
        cofy = CofyAPI.create(
            config(
                [{"type": "members", "name": "members", "source": {"type": "resource", "name": "members"}}],
                [{"type": "demo"}],
            )
        )

        assert isinstance(cofy.modules[0].source, DemoMembersSource)
        assert len(cofy.modules[0].source.list()) == 2  # the offered source's default members
    finally:
        register_outputs("demo", [])


def test_a_stored_resource_wins_over_an_offered_one_of_the_same_name():
    finalize()
    register_outputs("demo", [Output(name="members", module="members", source={"type": "demo_members"})])
    try:
        cofy = CofyAPI.create(
            config(
                [{"type": "members", "name": "members", "source": {"type": "resource", "name": "members"}}],
                [{"type": "demo"}],
                [{"type": "member_source", "name": "members", "value": {"type": "demo_members", "members": []}}],
            )
        )

        assert cofy.modules[0].source.list() == []
    finally:
        register_outputs("demo", [])


def test_offered_resource_names_are_scoped_to_each_integration_instance():
    """A second integration of a type with outputs offers its resources under its own name, and references to
    them inside the others' values are scoped the same way, so the two don't collide."""
    finalize()
    register_outputs("demo", [Output(name="members", module="members", source={"type": "demo_members"})])
    register_resources(
        "demo",
        [
            OfferedResource(
                name="prices",
                value={"type": "simultaneity", "sources": [{"type": "resource", "name": "raw"}]},
            ),
            OfferedResource(name="raw", value={"type": "demo_energy_balance"}),
        ],
    )
    try:
        settings = CofyAPISettings.model_validate(config([], [{"type": "demo"}, {"type": "demo", "name": "second"}]))
        offered = {resource.name: resource for resource in offered_resources(settings.integrations)}

        assert sorted(offered) == ["members", "prices", "raw", "second-members", "second-prices", "second-raw"]
        assert offered["members"].value.integration.name == "demo"
        assert offered["second-members"].value.integration.name == "second"
        assert offered["prices"].value.sources[0].name == "raw"
        assert offered["second-prices"].value.sources[0].name == "second-raw"
    finally:
        register_outputs("demo", [])
        register_resources("demo", [])


def test_two_integrations_of_a_type_with_outputs_can_both_be_served():
    """Modules referencing each instance's offered resources don't trip the unique-name check - the original
    'used more than once' failure when a second integration was created."""
    finalize()
    register_outputs("demo", [Output(name="members", module="members", source={"type": "demo_members"})])
    try:
        cofy = CofyAPI.create(
            config(
                [
                    {"type": "members", "name": "a", "source": {"type": "resource", "name": "members"}},
                    {"type": "members", "name": "b", "source": {"type": "resource", "name": "second-members"}},
                ],
                [{"type": "demo"}, {"type": "demo", "name": "second"}],
            )
        )

        first, second = cofy.modules
        assert isinstance(first.source, DemoMembersSource) and isinstance(second.source, DemoMembersSource)
        assert first.source is not second.source
    finally:
        register_outputs("demo", [])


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
