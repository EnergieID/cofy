import datetime as dt
import json

import polars as pl
import pytest
from fastapi.testclient import TestClient

from cofy.api import CofyAPI
from cofy.modules.tariff import TariffModule, TariffSource
from cofy.modules.timeseries import (
    Aggregation,
    ISODuration,
    Timeseries,
    TimeseriesColumn,
    TimeseriesModule,
    TimeseriesSource,
    Unit,
)
from tests.cofy.modules.timeseries.dummy_source import DummyTimeseriesSource

START = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)


class BalanceSource(TimeseriesSource):
    """Takes 3 and feeds 1 at each hour; the second hour's feed is unknown."""

    async def _fetch_timeseries(self, start: dt.datetime, end: dt.datetime, resolution: ISODuration, **kwargs):
        frame = pl.DataFrame(
            {
                "timestamp": [start, start + dt.timedelta(hours=1)],
                "take.total": [3.0, 3.0],
                "feed.total": [1.0, None],
            }
        )
        return Timeseries(frame=frame)

    @property
    def columns(self) -> list[TimeseriesColumn]:
        return [
            TimeseriesColumn(name="take.total", description="All taken.", unit="kWh", aggregation=Aggregation.SUM),
            TimeseriesColumn(name="feed.total", description="All fed in.", unit="kWh", aggregation=Aggregation.SUM),
        ]


class PriceSource(TariffSource):
    """A tariff of 80 EUR/MWh at each hour, reported in the unit the family declares."""

    async def _fetch_timeseries(self, start: dt.datetime, end: dt.datetime, resolution: ISODuration, **kwargs):
        return Timeseries(frame=pl.DataFrame({"timestamp": [start], "value": [80.0]}))


class CentsSource(PriceSource):
    """The tariff, reported at runtime in another unit than the one the family declares."""

    async def _fetch_timeseries(self, start: dt.datetime, end: dt.datetime, resolution: ISODuration, **kwargs):
        timeseries = await super()._fetch_timeseries(start, end, resolution, **kwargs)
        timeseries.metadata["unit"] = "c€/kWh"
        return timeseries


def client(*modules: TimeseriesModule) -> TestClient:
    app = CofyAPI()
    for module in modules:
        app.include_router(module)
    return TestClient(app)


PARAMS = {"start": START.isoformat(), "end": (START + dt.timedelta(hours=2)).isoformat(), "resolution": "PT1H"}

BALANCE_COLUMNS = [
    {"name": "take.total", "description": "All taken.", "unit": "kWh", "aggregation": "sum"},
    {"name": "feed.total", "description": "All fed in.", "unit": "kWh", "aggregation": "sum"},
]


def test_json_keeps_dotted_columns_flat_and_unknown_values_null():
    module = TimeseriesModule(source=BalanceSource())

    response = client(module).get(module.prefix, params=PARAMS)

    assert response.status_code == 200
    assert response.json()["data"] == [
        {"timestamp": "2026-01-01T00:00:00Z", "take.total": 3.0, "feed.total": 1.0},
        {"timestamp": "2026-01-01T01:00:00Z", "take.total": 3.0, "feed.total": None},
    ]


def test_csv_has_a_column_per_column_named_as_in_json():
    module = TimeseriesModule(source=BalanceSource())

    response = client(module).get(f"{module.prefix}.csv", params=PARAMS)

    assert response.text.splitlines()[0] == "timestamp,take.total,feed.total"


def test_the_metadata_describes_every_column_in_json_and_csv():
    module = TimeseriesModule(source=BalanceSource())
    test_client = client(module)

    json_metadata = test_client.get(module.prefix, params=PARAMS).json()["metadata"]
    csv_metadata = json.loads(test_client.get(f"{module.prefix}.csv", params=PARAMS).headers["x-metadata"])

    assert json_metadata["columns"] == BALANCE_COLUMNS
    assert csv_metadata["columns"] == BALANCE_COLUMNS
    assert "units" not in json_metadata


def test_the_tag_declares_the_columns_before_any_data_is_fetched():
    module = TimeseriesModule(source=BalanceSource())
    app = CofyAPI()
    app.register_module(module)

    tag = next(tag for tag in app.openapi()["tags"] if tag["name"] == module.id)

    assert tag["x-columns"] == BALANCE_COLUMNS


def test_the_schema_has_a_flat_field_per_column():
    module = TimeseriesModule(source=BalanceSource(), name="balance")
    schema = client(module).app.openapi()

    record = schema["components"]["schemas"]["TakeTotalFeedTotalRecord"]
    assert list(record["properties"]) == ["timestamp", "take.total", "feed.total"]
    assert record["properties"]["take.total"]["description"] == "All taken."
    csv = schema["paths"][f"{module.prefix}.csv"]["get"]["responses"]["200"]["content"]["text/csv"]
    assert csv["example"].startswith("timestamp,take.total,feed.total\n")


def test_a_single_value_keeps_its_response_and_gains_its_column():
    module = TariffModule(source=PriceSource(), name="price")

    body = client(module).get(module.prefix, params=PARAMS).json()

    # the shape single-value consumers rely on is unchanged
    assert body["data"] == [{"timestamp": "2026-01-01T00:00:00Z", "value": 80.0}]
    assert body["metadata"]["unit"] == "EUR/MWh"
    assert body["metadata"]["columns"] == [
        {"name": "value", "description": "The value at the timestamp.", "unit": "EUR/MWh", "aggregation": "mean"}
    ]


def test_a_single_value_keeps_the_default_record_schema():
    module = TariffModule(source=PriceSource(), name="price")

    schemas = client(module).app.openapi()["components"]["schemas"]

    assert list(schemas["DefaultDataType"]["properties"]) == ["timestamp", "value"]


def test_the_unit_a_source_reports_overrides_the_one_its_family_declares():
    module = TariffModule(source=CentsSource(), name="cents")

    metadata = client(module).get(module.prefix, params=PARAMS).json()["metadata"]

    assert metadata["unit"] == "c€/kWh"
    assert metadata["columns"][0]["unit"] == "c€/kWh"


def test_a_source_without_declarations_leaves_unit_and_aggregation_out():
    module = TimeseriesModule(source=DummyTimeseriesSource(), name="values")

    tag = module.tag

    assert tag["x-kind"] == "other"
    assert tag["x-columns"] == [
        {"name": "value", "description": "The value at the timestamp.", "unit": None, "aggregation": None}
    ]


class OneResolutionSource(DummyTimeseriesSource):
    @property
    def supported_resolutions(self) -> list[str]:
        return ["PT15M"]


class TwoResolutionSource(DummyTimeseriesSource):
    @property
    def supported_resolutions(self) -> list[str]:
        return ["PT15M", "PT1H"]


def _resolution(source: TimeseriesSource) -> dict:
    module = TimeseriesModule(source=source, name="resolutions")
    operation = client(module).app.openapi()["paths"][module.prefix]["get"]
    return next(parameter for parameter in operation["parameters"] if parameter["name"] == "resolution")


@pytest.mark.parametrize(
    ("source", "enum"),
    [
        (OneResolutionSource(), ["PT15M"]),
        (TwoResolutionSource(), ["PT15M", "PT1H"]),
    ],
)
def test_the_resolution_is_documented_with_the_resolutions_a_source_supports(source, enum):
    schema = _resolution(source)["schema"]

    assert schema["enum"] == enum
    assert schema["default"] == enum[0]


def test_a_source_supporting_every_resolution_documents_a_duration_without_an_enum():
    schema = _resolution(DummyTimeseriesSource())["schema"]

    assert "enum" not in schema
    assert schema["format"] == "duration"


class HeatSource(BalanceSource):
    """The balance source, in a unit COFY doesn't know."""

    @property
    def columns(self) -> list[TimeseriesColumn]:
        return [
            TimeseriesColumn(name="take.total", unit="GJ", aggregation=Aggregation.SUM),
            TimeseriesColumn(name="feed.total", unit=Unit.KWH, aggregation=Aggregation.SUM),
        ]


def test_a_unit_outside_the_known_ones_is_passed_on_as_is():
    module = TimeseriesModule(source=HeatSource())

    columns = client(module).get(module.prefix, params=PARAMS).json()["metadata"]["columns"]

    assert [column["unit"] for column in columns] == ["GJ", "kWh"]


def test_the_schema_offers_the_known_units_and_accepts_any_other():
    module = TimeseriesModule(source=BalanceSource())
    schemas = client(module).app.openapi()["components"]["schemas"]

    unit = schemas["TimeseriesColumn"]["properties"]["unit"]

    assert {"$ref": "#/components/schemas/Unit"} in unit["anyOf"]
    assert {"type": "string"} in unit["anyOf"]
    assert "kWh" in schemas["Unit"]["enum"]
    assert "EUR/MWh" in schemas["Unit"]["enum"]


def test_known_units_serialize_as_the_plain_strings_released_before():
    assert TimeseriesColumn(name="value", unit=Unit.EUR_PER_MWH).model_dump(mode="json")["unit"] == "EUR/MWh"
    assert json.dumps({"unit": Unit.PERCENT}) == '{"unit": "%"}'
