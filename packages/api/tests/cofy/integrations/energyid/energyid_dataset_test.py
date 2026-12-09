import datetime as dt
import json
from importlib import resources
from unittest.mock import MagicMock, patch

import narwhals as nw
import pytest
import requests

from cofy.api import SourceError
from cofy.integrations.energyid import EnergyIDDatasetSource, EnergyIDIntegration
from cofy.modules.timeseries import TimeseriesKind

EXAMPLE_JSON_NAME = "energyid_dataset_example.json"
EXAMPLE_JSON_PATH = resources.files("tests.cofy.integrations.energyid").joinpath(EXAMPLE_JSON_NAME)
# Load the example JSON response
with open(str(EXAMPLE_JSON_PATH)) as f:
    EXAMPLE_JSON = json.load(f)


def test_api_key_is_required():
    with pytest.raises(ValueError):
        EnergyIDIntegration(api_key="")


def test_record_id_is_required():
    with pytest.raises(ValueError):
        EnergyIDDatasetSource(EnergyIDIntegration("dummy_key"), record_id="", dataset="energyProduction")


def test_dataset_must_be_a_known_energyid_dataset():
    from pydantic import TypeAdapter, ValidationError

    from cofy.integrations.energyid import EnergyIDDatasetSettings

    adapter = TypeAdapter(EnergyIDDatasetSettings)
    with pytest.raises(ValidationError):
        adapter.validate_python({"type": "energyid_dataset", "record_id": "r", "dataset": "notARealDataset"})
    with pytest.raises(ValidationError):
        adapter.validate_python({"type": "energyid_dataset", "record_id": "r", "dataset": ""})


def test_supported_resolutions(mock_requests_get):
    source = EnergyIDDatasetSource(EnergyIDIntegration("dummy_key"), "dummy_record", "energyProduction")
    assert source.supported_resolutions == ["PT5M", "PT15M", "PT1H", "P1D", "P7D", "P1M", "P1Y"]


def test_kind_is_mapped_from_dataset():
    source = EnergyIDDatasetSource(EnergyIDIntegration("dummy_key"), "dummy_record", "energyProduction")
    assert source.kind == TimeseriesKind.PRODUCTION

    source = EnergyIDDatasetSource(EnergyIDIntegration("dummy_key"), "dummy_record", "energyUse")
    assert source.kind == TimeseriesKind.CONSUMPTION

    source = EnergyIDDatasetSource(EnergyIDIntegration("dummy_key"), "dummy_record", "selfSufficiency")
    assert source.kind == TimeseriesKind.OTHER


@pytest.fixture
def mock_requests_get():
    """Fixture to mock requests.get for both API key check and data fetch."""

    def _mocked_requests_get(url, headers=None, *args, **kwargs):
        # API key check endpoint
        if url.startswith("https://api.energyid.eu/api/v1/members/me"):
            mock_resp = MagicMock()
            mock_resp.status_code = 200
            return mock_resp
        # Data fetch endpoint
        elif url.startswith("https://api.energyid.eu/api/v1/records/"):
            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_resp.json.return_value = EXAMPLE_JSON
            return mock_resp
        else:
            raise ValueError(f"Unexpected URL: {url}")

    with patch("requests.get", side_effect=_mocked_requests_get):
        yield


@pytest.mark.asyncio
async def test_fetch_timeseries_success(mock_requests_get):
    api_key = "dummy_key"
    record_id = "dummy_record"
    source = EnergyIDDatasetSource(EnergyIDIntegration(api_key), record_id, "energyProduction")
    start = dt.datetime(2026, 2, 9, 0, 0)
    end = dt.datetime(2026, 2, 10, 0, 0)
    resolution = dt.timedelta(hours=1)
    ts = await source.fetch_timeseries(start, end, resolution)

    # Validate the returned Timeseries object
    assert isinstance(ts.frame, nw.DataFrame)
    assert ts.metadata["unit"] == "kWh"
    # Check that the DataFrame has the expected number of rows and columns
    assert ts.frame.shape[0] == 24
    assert set(ts.frame.columns) == {"timestamp", "value"}
    # Check a sample value
    row = ts.frame.row(0)
    assert row[1] == 0.000655
    assert row[0] == dt.datetime.fromisoformat("2026-02-09T00:00:00+01:00")


@pytest.mark.asyncio
async def test_fetch_timeseries_uses_dataset_in_url(mock_requests_get):
    """The dataset name appears in the EnergyID API URL."""
    api_key = "dummy_key"
    record_id = "dummy_record"
    source = EnergyIDDatasetSource(EnergyIDIntegration(api_key), record_id, "energyUse")
    start = dt.datetime(2026, 2, 9, 0, 0)
    end = dt.datetime(2026, 2, 10, 0, 0)
    resolution = dt.timedelta(hours=1)

    captured_urls = []

    def _capture_url(url, headers=None, *args, **kwargs):
        captured_urls.append(url)
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = EXAMPLE_JSON
        return mock_resp

    with patch("requests.get", side_effect=_capture_url):
        await source.fetch_timeseries(start, end, resolution)

    assert any("/data/energyUse?" in url for url in captured_urls)


@pytest.mark.asyncio
async def test_fetch_timeseries_api_error(mock_requests_get):
    api_key = "dummy_key"
    record_id = "dummy_record"
    source = EnergyIDDatasetSource(EnergyIDIntegration(api_key), record_id, "energyProduction")
    start = dt.datetime(2026, 2, 9, 0, 0)
    end = dt.datetime(2026, 2, 10, 0, 0)
    resolution = dt.timedelta(hours=1)

    # Mock the data fetch to return an error
    def _mocked_requests_get(url, headers=None, *args, **kwargs):
        if url.startswith("https://api.energyid.eu/api/v1/records/"):
            mock_resp = MagicMock()
            mock_resp.status_code = 500
            mock_resp.text = "Internal Server Error"
            mock_resp.raise_for_status.side_effect = requests.HTTPError(response=mock_resp)
            return mock_resp

    with (
        patch("requests.get", side_effect=_mocked_requests_get),
        pytest.raises(SourceError, match="failed to deliver"),
    ):
        await source.fetch_timeseries(start, end, resolution)


@pytest.mark.asyncio
async def test_fetch_timeseries_invalid_resolution(mock_requests_get):
    api_key = "dummy_key"
    record_id = "dummy_record"
    source = EnergyIDDatasetSource(EnergyIDIntegration(api_key), record_id, "energyProduction")
    start = dt.datetime(2026, 2, 9, 0, 0)
    end = dt.datetime(2026, 2, 10, 0, 0)
    bad_resolution = dt.timedelta(hours=2)
    with pytest.raises(ValueError, match="Resolution PT2H is not supported"):
        await source.fetch_timeseries(start, end, bad_resolution)


@pytest.mark.asyncio
async def test_fetch_timeseries_reads_series_into_declared_columns():
    """Multi-series datasets put points in `series`; they land in the declared `delivered.<carrier>` columns."""
    source = EnergyIDDatasetSource(EnergyIDIntegration("dummy_key"), "dummy_record", "energyBalance")
    start = dt.datetime(2026, 2, 9, 0, 0)
    end = dt.datetime(2026, 2, 10, 0, 0)
    resolution = dt.timedelta(hours=1)

    # columns are predictable at init: delivered/exported × all carriers
    assert "delivered.electricity" in {c.name for c in source.columns}
    assert "exported.solarPhotovoltaic" in {c.name for c in source.columns}

    response_json = {
        "value": [
            {
                "name": "energyBalance/delivered",
                "unit": "kWh",
                "data": [],
                "series": [
                    {
                        "name": "electricity",
                        "data": [
                            {"timestamp": "2026-02-09T00:00:00+01:00", "total": 1.0},
                            {"timestamp": "2026-02-09T01:00:00+01:00", "total": 2.0},
                        ],
                    },
                ],
            },
            {
                "name": "energyBalance/exported",
                "unit": "kWh",
                "data": [],
                "series": [
                    {
                        "name": "electricity",
                        "data": [{"timestamp": "2026-02-09T00:00:00+01:00", "total": 0.5}],
                    },
                ],
            },
        ]
    }

    def _mocked_get(url, headers=None, *args, **kwargs):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = response_json
        return mock_resp

    with patch("requests.get", side_effect=_mocked_get):
        ts = await source.fetch_timeseries(start, end, resolution)

    assert "delivered.electricity" in ts.frame.columns
    assert "exported.electricity" in ts.frame.columns
    assert ts.frame.shape[0] == 2
    assert ts.metadata["unit"] == "kWh"
    # exported.electricity lacks the 01:00 timestamp: null, not zero
    rows = {row["timestamp"]: row for row in ts.to_arr()}
    assert rows[dt.datetime.fromisoformat("2026-02-09T01:00:00+01:00")]["exported.electricity"] is None


@pytest.mark.asyncio
async def test_grouping_is_passed_to_the_api():
    """The grouping setting appears as a query parameter on the EnergyID request."""
    source = EnergyIDDatasetSource(EnergyIDIntegration("dummy_key"), "dummy_record", "energyBalance", grouping="type")
    start = dt.datetime(2026, 2, 9, 0, 0)
    end = dt.datetime(2026, 2, 10, 0, 0)
    resolution = dt.timedelta(hours=1)

    captured_urls = []

    def _mocked_get(url, headers=None, *args, **kwargs):
        captured_urls.append(url)
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"value": []}
        return mock_resp

    with patch("requests.get", side_effect=_mocked_get):
        await source.fetch_timeseries(start, end, resolution)

    assert any("grouping=type" in url for url in captured_urls)


def test_balance_columns_default_to_carrier_grouping():
    source = EnergyIDDatasetSource(EnergyIDIntegration("dummy_key"), "dummy_record", "energyBalance")
    names = {c.name for c in source.columns}
    assert "delivered.electricity" in names
    assert "exported.naturalGas" in names
    assert "delivered.electric" not in names  # type grouping not used by default


def test_balance_columns_with_type_grouping():
    source = EnergyIDDatasetSource(EnergyIDIntegration("dummy_key"), "dummy_record", "energyBalance", grouping="type")
    names = {c.name for c in source.columns}
    assert names == {"delivered.electric", "delivered.nonElectric", "exported.electric", "exported.nonElectric"}


def test_groupable_dataset_with_carrier_grouping():
    source = EnergyIDDatasetSource(EnergyIDIntegration("dummy_key"), "dummy_record", "energyUse", grouping="carrier")
    names = {c.name for c in source.columns}
    assert "electricity" in names
    assert "solarPhotovoltaic" in names
    assert len(names) == 12  # all EnergyCarrier values


def test_groupable_dataset_without_grouping_is_single_series():
    source = EnergyIDDatasetSource(EnergyIDIntegration("dummy_key"), "dummy_record", "energyUse")
    assert [c.name for c in source.columns] == ["value"]


def test_single_series_columns():
    source = EnergyIDDatasetSource(EnergyIDIntegration("dummy_key"), "dummy_record", "energyProduction")
    assert [c.name for c in source.columns] == ["value"]


@pytest.mark.asyncio
async def test_fetch_timeseries_empty_response():
    """An empty `value` array yields an empty timeseries, not an error."""
    source = EnergyIDDatasetSource(EnergyIDIntegration("dummy_key"), "dummy_record", "energyProduction")
    start = dt.datetime(2026, 2, 9, 0, 0)
    end = dt.datetime(2026, 2, 10, 0, 0)
    resolution = dt.timedelta(hours=1)

    def _mocked_get(url, headers=None, *args, **kwargs):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"value": []}
        return mock_resp

    with patch("requests.get", side_effect=_mocked_get):
        ts = await source.fetch_timeseries(start, end, resolution)

    assert ts.frame.shape[0] == 0


@pytest.mark.asyncio
async def test_multi_series_missing_timestamps_stay_null():
    """A timestamp one series lacks is left null in its column, never zero."""
    source = EnergyIDDatasetSource(EnergyIDIntegration("dummy_key"), "dummy_record", "energyUse", grouping="carrier")
    start = dt.datetime(2026, 2, 9, 0, 0)
    end = dt.datetime(2026, 2, 10, 0, 0)
    resolution = dt.timedelta(hours=1)

    response_json = {
        "value": [
            {
                "name": "energyUse",
                "unit": "kWh",
                "data": [],
                "series": [
                    {
                        "name": "electricity",
                        "data": [{"timestamp": "2026-02-09T00:00:00+01:00", "total": 1.0}],
                    },
                    {
                        "name": "naturalGas",
                        "data": [
                            {"timestamp": "2026-02-09T00:00:00+01:00", "total": 0.5},
                            {"timestamp": "2026-02-09T01:00:00+01:00", "total": 0.7},
                        ],
                    },
                ],
            },
        ]
    }

    def _mocked_get(url, headers=None, *args, **kwargs):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = response_json
        return mock_resp

    with patch("requests.get", side_effect=_mocked_get):
        ts = await source.fetch_timeseries(start, end, resolution)

    rows = {row["timestamp"]: row for row in ts.to_arr()}
    assert rows[dt.datetime.fromisoformat("2026-02-09T01:00:00+01:00")]["electricity"] is None
    assert rows[dt.datetime.fromisoformat("2026-02-09T01:00:00+01:00")]["naturalGas"] == 0.7
