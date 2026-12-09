import asyncio
import datetime as dt
from typing import Literal

import polars as pl
import requests
from isodate import strftime
from pydantic import BaseModel, Field

from cofy.api import IntegrationRef, ValidationFailedError, integration_field
from cofy.modules.timeseries import (
    Aggregation,
    CacheSettings,
    ISODuration,
    NumericSource,
    NumericSourceSettings,
    Timeseries,
    TimeseriesColumn,
    TimeseriesKind,
    Unit,
)

from .integration import EnergyIDIntegration, EnergyIDIntegrationSettings

SUPPORTED_RESOLUTIONS: list[str] = ["PT5M", "PT15M", "PT1H", "P1D", "P7D", "P1M", "P1Y"]

EnergyIDDataset = Literal[
    "energyBalance",
    "energyEmissions",
    "energyEmissionsBalance",
    "energyGridOfftake",
    "energyGridInjection",
    "energyProduction",
    "energyUse",
    "selfConsumption",
    "selfConsumptionRatio",
    "selfSufficiency",
    "selfSufficiencyRatio",
]
"""The energy datasets EnergyID serves for a record, as named in its API. Water, waste, transport and benchmark
normalizations (PerGsm, PerOccupant, PerPeakPower) are not supported: COFY is an energy platform serving raw energy
time series. Grouped variants (ByCarrier, ByType) are covered by the `grouping` setting instead of separate datasets."""

EnergyIDGrouping = Literal["carrier", "type"]
"""How multi-series datasets group their series, as EnergyID's `grouping` query parameter. `carrier` names series after
the energy carrier (electricity, naturalGas, solarPhotovoltaic, …); `type` after the energy type (electric, nonElectric)."""

# Datasets whose kind COFY knows, so consumers can label the series without guessing.
DATASET_KINDS: dict[str, TimeseriesKind] = {
    "energyProduction": TimeseriesKind.PRODUCTION,
    "energyUse": TimeseriesKind.CONSUMPTION,
    "energyGridInjection": TimeseriesKind.INJECTION,
    "energyGridOfftake": TimeseriesKind.CONSUMPTION,
    "energyBalance": TimeseriesKind.ENERGY_BALANCE,
}

# EnergyID's EnergyCarrier enum, camelCase as the API returns them; the possible series names of carrier grouping.
ENERGY_CARRIERS: list[str] = [
    "biomass",
    "cogenElectricity",
    "districtCooling",
    "districtHeating",
    "electricity",
    "fuelOil",
    "liquidGas",
    "naturalGas",
    "solarPhotovoltaic",
    "solarThermal",
    "wind",
    "evCharging",
]

# EnergyID's EnergyType enum, camelCase; the possible series names of type grouping for energy datasets.
ENERGY_TYPES: list[str] = ["electric", "nonElectric"]

# Balance datasets return two entries, `delivered` and `exported`, each split by the grouping.
BALANCE_SUFFIXES: list[str] = ["delivered", "exported"]
BALANCE_DATASETS: set[str] = {"energyBalance", "energyEmissionsBalance"}

# Datasets that accept a `grouping` and split into one series per grouping value when one is set.
GROUPABLE_DATASETS: set[str] = {"energyEmissions", "energyProduction", "energyUse"}

# Units per dataset, so declared columns carry the right unit without a fetch.
DATASET_UNITS: dict[str, str] = {
    "energyBalance": Unit.KWH,
    "energyEmissions": "kg",
    "energyEmissionsBalance": "kg",
    "energyGridOfftake": Unit.KWH,
    "energyGridInjection": Unit.KWH,
    "energyProduction": Unit.KWH,
    "energyUse": Unit.KWH,
    "selfConsumption": Unit.KWH,
    "selfConsumptionRatio": Unit.PERCENT,
    "selfSufficiency": Unit.KWH,
    "selfSufficiencyRatio": Unit.PERCENT,
}


def _columns_for(dataset: str, grouping: str | None) -> list[TimeseriesColumn]:
    """The columns this (dataset, grouping) combination can produce, from EnergyID's known enums.

    Without a grouping, every dataset gets one `value` column. Balance datasets always split into
    `delivered.<value>` and `exported.<value>` per grouping value. Other groupable datasets split into one
    column per grouping value when a grouping is set.
    """
    unit = DATASET_UNITS.get(dataset)
    agg = Aggregation.SUM if unit in (Unit.KWH, "kg") else Aggregation.MEAN

    def value_column() -> list[TimeseriesColumn]:
        return [
            TimeseriesColumn(
                name="value",
                description=f"The `{dataset}` value at the timestamp.",
                unit=unit,
                aggregation=agg,
            )
        ]

    values = ENERGY_CARRIERS if (grouping or "carrier") == "carrier" else ENERGY_TYPES

    if dataset in BALANCE_DATASETS:
        return [
            TimeseriesColumn(
                name=f"{suffix}.{value}",
                description=f"{suffix.capitalize()} of `{value}`, from `{dataset}`.",
                unit=unit,
                aggregation=agg,
            )
            for suffix in BALANCE_SUFFIXES
            for value in values
        ]

    if grouping is not None and dataset in GROUPABLE_DATASETS:
        return [
            TimeseriesColumn(
                name=value,
                description=f"`{value}` from `{dataset}`.",
                unit=unit,
                aggregation=agg,
            )
            for value in values
        ]

    return value_column()


class EnergyIDDatasetSettings(NumericSourceSettings):
    type: Literal["energyid_dataset"] = "energyid_dataset"
    integration: IntegrationRef[EnergyIDIntegrationSettings] = integration_field(
        "The EnergyID integration to read the record with."
    )
    record_id: str = Field(description="The ID of the EnergyID record whose data to serve.")
    dataset: EnergyIDDataset = Field(
        description="The EnergyID dataset to fetch. See EnergyID's API documentation for what each holds."
    )
    grouping: EnergyIDGrouping | None = Field(
        None,
        description="How to split the dataset into one series per value: by `carrier` (electricity, naturalGas, "
        "solarPhotovoltaic, …) or by `type` (electric, nonElectric). Applies to `energyBalance`, "
        "`energyEmissionsBalance`, `energyEmissions`, `energyProduction` and `energyUse`; left out for the rest. "
        "Balance datasets default to `carrier`.",
    )


class EnergyIDDataPoint(BaseModel):
    timestamp: str
    total: float


class EnergyIDSeries(BaseModel):
    """A named sub-series within a value entry, as multi-series datasets return them."""

    name: str
    data: list[EnergyIDDataPoint] = []


class EnergyIDValueEntry(BaseModel):
    name: str
    unit: str = "unknown"
    data: list[EnergyIDDataPoint] = []
    series: list[EnergyIDSeries] = []


class EnergyIDResponse(BaseModel):
    value: list[EnergyIDValueEntry]


class EnergyIDDatasetSource(NumericSource, settings=EnergyIDDatasetSettings):
    """Any dataset of an EnergyID record, as a time series.

    The columns are known upfront from the dataset and grouping, so the OpenAPI document describes them correctly:
    single-series datasets get one `value` column; multi-series datasets get one column per possible series name,
    as EnergyID's own enums define them.
    """

    def __init__(
        self,
        integration: EnergyIDIntegration,
        record_id: str,
        dataset: EnergyIDDataset,
        grouping: EnergyIDGrouping | None = None,
        cache: CacheSettings | None = None,
    ) -> None:
        super().__init__(cache=cache)
        if not record_id:
            raise ValueError("Record ID must be provided")

        self.headers = integration.headers
        self.record_id = record_id
        self.dataset = dataset
        # balance datasets default to carrier grouping; other groupable datasets stay single-series unless asked
        self.grouping = grouping or ("carrier" if dataset in BALANCE_DATASETS else None)
        self.kind = DATASET_KINDS.get(dataset, TimeseriesKind.OTHER)
        self._columns = _columns_for(dataset, self.grouping)

    async def _fetch_timeseries(
        self,
        start: dt.datetime,
        end: dt.datetime,
        resolution: ISODuration,
        **kwargs,
    ) -> Timeseries:
        start_date = start.date().isoformat()
        end_date = end.date().isoformat()
        resolution_iso = strftime(resolution, format="P%P")

        if resolution_iso not in SUPPORTED_RESOLUTIONS:
            raise ValidationFailedError(
                f"Resolution {resolution_iso} is not supported. "
                f"Supported resolutions are: {', '.join(SUPPORTED_RESOLUTIONS)}",
                loc=("query", "resolution"),
            )

        url = (
            f"https://api.energyid.eu/api/v1/records/{self.record_id}/data/{self.dataset}"
            f"?start={start_date}&end={end_date}&interval={resolution_iso}"
        )
        if self.grouping is not None:
            url += f"&grouping={self.grouping}"

        response = await asyncio.to_thread(requests.get, url, headers=self.headers)
        response.raise_for_status()

        parsed = EnergyIDResponse.model_validate(response.json())
        # flatten the response into {column_name: {timestamp: total}}; entry names carry the suffix for balance
        # datasets (e.g. "energyBalance/delivered"), so the column is "<suffix>.<series_name>"
        series_data: dict[str, dict[dt.datetime, float]] = {}
        unit = "unknown"
        for entry in parsed.value:
            unit = entry.unit
            suffix = entry.name.split("/")[-1] if "/" in entry.name else None
            if entry.data:
                col = "value" if suffix is None else f"{suffix}.total"
                series_data[col] = {dt.datetime.fromisoformat(p.timestamp): p.total for p in entry.data}
            for sub in entry.series:
                col = sub.name if suffix is None else f"{suffix}.{sub.name}"
                series_data[col] = {dt.datetime.fromisoformat(p.timestamp): p.total for p in sub.data}

        if not series_data:
            return Timeseries(
                frame=pl.DataFrame({"timestamp": []}),
                metadata={},
            )

        # align all series on the shared timestamp index, into the declared columns; missing values stay null
        all_timestamps = sorted({ts for data in series_data.values() for ts in data})
        frame = pl.DataFrame({"timestamp": all_timestamps})
        declared_names = {c.name for c in self._columns}
        for col in self._columns:
            if col.name in series_data:
                by_ts = series_data[col.name]
                frame = frame.with_columns(
                    pl.Series(col.name, [by_ts.get(ts) for ts in all_timestamps], dtype=pl.Float64)
                )
            elif len(self._columns) == 1 and col.name == "value" and series_data:
                # single-series response came back under a different name; map it to `value`
                only = next(iter(series_data.values()))
                frame = frame.with_columns(
                    pl.Series("value", [only.get(ts) for ts in all_timestamps], dtype=pl.Float64)
                )
            else:
                frame = frame.with_columns(pl.Series(col.name, [None] * len(all_timestamps), dtype=pl.Float64))

        # keep only columns the response actually has data for, plus always `value` for single-series
        if len(self._columns) == 1:
            frame = frame.select("timestamp", "value")
        else:
            active = ["timestamp"] + [name for name in series_data if name in declared_names]
            # ensure all declared columns are present even if empty
            for col in self._columns:
                if col.name not in active:
                    active.append(col.name)
            frame = frame.select(active)

        return Timeseries(frame=frame, metadata={"unit": unit})

    @property
    def supported_resolutions(self) -> list[str]:
        return SUPPORTED_RESOLUTIONS

    @property
    def columns(self) -> list[TimeseriesColumn]:
        return self._columns
