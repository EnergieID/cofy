"""The source and format families decide which combinations can be configured."""

import pytest
from pydantic import TypeAdapter, ValidationError

from cofy.api import finalize
from cofy.api.module import ModuleSettings
from cofy.modules.directive import BoundarySourceSettings, DirectiveSource
from cofy.modules.discovery import discover_installed_types
from cofy.modules.tariff import TariffSource
from cofy.modules.timeseries import NumericSource, TimeseriesSourceSettings
from tests.cofy.integrations_context import with_integrations

discover_installed_types()

ENTSOE = {"type": "entsoe_day_ahead"}
ENERGYID = {"type": "energyid_production", "record_id": "record"}
EVO = {"type": "evo_forecast", "ean": "541234567890123456"}
ENTSOE_INTEGRATION = {"type": "entsoe", "api_key": {"value": "real"}}


def cached(source: dict) -> dict:
    return source | {"cache": {"max_age": "PT1H"}}


def directive(source: dict) -> dict:
    return {"type": "directive", "boundaries": [0, 1, 2, 3], "source": source}


def module(module_type: str, source: dict, formats: list[dict] | None = None) -> dict:
    return {"type": module_type, "source": source} | ({"formats": formats} if formats is not None else {})


def validate(data: dict):
    finalize()
    return TypeAdapter(ModuleSettings.union_type()).validate_python(data)


def source_branches(module_type: str) -> set[str]:
    finalize()
    schema = ModuleSettings.registry()[module_type].model_json_schema()
    value, _ref = schema["properties"]["source"]["oneOf"]
    return set(value["discriminator"]["mapping"])


@pytest.mark.parametrize(
    "data",
    [
        module("tariff", ENTSOE),
        module("tariff", cached(ENTSOE), formats=[{"type": "kiwatt"}, {"type": "json"}]),
        module("timeseries", ENTSOE),
        module("timeseries", cached(ENTSOE), formats=[{"type": "kiwatt"}, {"type": "csv"}]),
        module("production", cached(ENERGYID)),
        module("production", ENERGYID, formats=[{"type": "kiwatt"}]),
        module("directive", directive(cached(ENTSOE)), formats=[{"type": "directive"}, {"type": "csv"}]),
        module("directive", directive(cached({"type": "simultaneity", "sources": [EVO]}))),
        module("simultaneity", {"type": "simultaneity", "sources": [cached(EVO)]}),
    ],
    ids=[
        "tariff_entsoe",
        "tariff_cached_with_kiwatt_format",
        "timeseries_entsoe",
        "timeseries_cached_with_kiwatt_format",
        "production_energyid",
        "production_with_kiwatt_format",
        "directive_of_price",
        "directive_of_simultaneity",
        "simultaneity_of_energy_balances",
    ],
)
def test_valid_combinations_are_accepted(data):
    validate(data)


@pytest.mark.parametrize(
    "data",
    [
        module("tariff", ENERGYID),
        module("tariff", cached(ENERGYID)),
        module("production", directive(ENERGYID)),
        module("directive", directive(directive(ENTSOE))),
        module("directive", directive(cached(directive(ENTSOE)))),
        module("simultaneity", {"type": "simultaneity", "sources": [ENTSOE]}),
        module("simultaneity", {"type": "simultaneity", "sources": [ENERGYID]}),
        module("tariff", ENTSOE, formats=[{"type": "directive"}]),
    ],
    ids=[
        "production_as_price",
        "cached_production_as_price",
        "directive_as_production",
        "directive_of_directive",
        "directive_of_cached_directive",
        "price_as_energy_balance",
        "production_as_energy_balance",
        "directive_format_for_prices",
    ],
)
def test_invalid_combinations_are_rejected(data):
    with pytest.raises(ValidationError):
        validate(data)


def test_a_module_only_offers_the_sources_of_its_family():
    assert source_branches("tariff") == {"entsoe_day_ahead", "energy_cost", "demo_tariff"}
    assert source_branches("production") == {"energyid_production", "demo_production"}
    assert source_branches("simultaneity") == {"simultaneity", "demo_ratio"}
    assert source_branches("directive") == {"directive", "dynamic_boundary_directive"}


def test_a_cached_source_is_still_a_member_of_its_family():
    with with_integrations(ENTSOE_INTEGRATION):
        source = NumericSource.create(cached(ENTSOE))

    assert isinstance(source, TariffSource)
    assert source.cache is not None


def test_the_boundary_family_only_offers_generated_boundaries():
    assert set(BoundarySourceSettings.registry()) == {"demo_boundary"}


def test_the_root_family_holds_every_source():
    assert {"entsoe_day_ahead", "energyid_production", "evo_forecast", "directive"} <= set(
        TimeseriesSourceSettings.registry()
    )


def test_a_directive_source_is_built_from_a_numeric_source():
    with with_integrations(ENTSOE_INTEGRATION):
        source = DirectiveSource.create(directive(cached(ENTSOE)))

    assert isinstance(source.source, NumericSource)
