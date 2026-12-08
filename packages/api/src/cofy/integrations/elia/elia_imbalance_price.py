"""Elia's imbalance price, the price a deviation from the schedule is settled at.

It is the signal the dispatch strategies read first: Elia publishes it per minute while the market runs, and per
quarter-hour once a quarter closes. Note that Elia's imbalance-price formula changed on 24 November 2026 (pending
CREG confirmation): before relying on these series for control, verify what the current formula does to the price
fields these datasets publish.
"""

import asyncio
import datetime as dt
from typing import ClassVar, Literal

import httpx
import polars as pl
from isodate import strftime

from cofy.api import IntegrationRef, ValidationFailedError, integration_field
from cofy.modules.timeseries import (
    Aggregation,
    CacheSettings,
    ISODuration,
    NumericSource,
    NumericSourceSettings,
    Timeseries,
    TimeseriesKind,
    Unit,
)

from .integration import EliaIntegration, EliaIntegrationSettings

# The near-real-time dataset (a rolling window over the last hours) first, so it wins over the historical one on
# overlap; ods134 is Elia's history, whose recent rows it publishes unvalidated until it validates them
QUARTER_DATASETS = ("ods162", "ods134")
PER_MINUTE_DATASETS = ("ods161",)

SCHEMA = pl.Schema({"timestamp": pl.Datetime(time_zone="UTC"), "value": pl.Float64})


class EliaImbalancePriceSourceSettings(NumericSourceSettings):
    type: Literal["elia_imbalance_price"] = "elia_imbalance_price"
    integration: IntegrationRef[EliaIntegrationSettings] = integration_field(
        "The Elia integration to read the imbalance price from."
    )


class _EliaImbalancePriceSource(NumericSource, settings=EliaImbalancePriceSourceSettings, abstract=True):
    """The imbalance price as Elia publishes it, at one dataset's cadence."""

    kind: TimeseriesKind = TimeseriesKind.OTHER
    unit = Unit.EUR_PER_MWH
    aggregation = Aggregation.MEAN

    # The datasets to read, near-real-time first, the resolution they natively come at, and the resolutions served
    DATASETS: ClassVar[tuple[str, ...]]
    NATIVE_RESOLUTION: ClassVar[dt.timedelta]
    SUPPORTED_RESOLUTIONS: ClassVar[list[str]]

    def __init__(
        self,
        integration: EliaIntegration | None = None,
        cache: CacheSettings | None = None,
    ) -> None:
        """Elia's imbalance price, in EUR/MWh.

        Args:
            cache: Cache what this source fetches, see `TimeseriesSource`.
        """
        super().__init__(cache=cache)
        self.integration = integration or EliaIntegration()

    async def _fetch_timeseries(
        self,
        start: dt.datetime,
        end: dt.datetime,
        resolution: ISODuration,
        **kwargs,
    ) -> Timeseries:
        resolution_iso = strftime(resolution, "P%P")
        if resolution_iso not in self.SUPPORTED_RESOLUTIONS:
            raise ValidationFailedError(
                f"Resolution {resolution_iso} is not supported. "
                f"Supported resolutions are: {', '.join(self.SUPPORTED_RESOLUTIONS)}",
                loc=("query", "resolution"),
            )

        async with self.integration.client() as client:
            responses = await asyncio.gather(
                *(self._fetch_dataset(client, dataset, start, end) for dataset in self.DATASETS)
            )

        return Timeseries(
            frame=self._build_frame([record for response in responses for record in response], resolution),
            metadata={"unit": Unit.EUR_PER_MWH, "source": "Elia Open Data"},
        )

    async def _fetch_dataset(
        self, client: httpx.AsyncClient, dataset: str, start: dt.datetime, end: dt.datetime
    ) -> list[dict]:
        return await self._export(
            client,
            dataset,
            where=f'datetime>="{start.isoformat()}" and datetime<"{end.isoformat()}"',
            select="datetime,imbalanceprice",
            order_by="datetime",
        )

    @staticmethod
    async def _export(client: httpx.AsyncClient, dataset: str, **params) -> list[dict]:
        response = await client.get(f"/{dataset}/exports/json", params=params)
        response.raise_for_status()
        return response.json()

    def _build_frame(self, records: list[dict], resolution: ISODuration) -> pl.DataFrame:
        frame = pl.DataFrame(schema=SCHEMA)
        if records:
            frame = (
                pl.DataFrame(records, schema_overrides={"imbalanceprice": pl.Float64})
                .select(timestamp=pl.col("datetime").str.to_datetime(time_zone="UTC"), value=pl.col("imbalanceprice"))
                # Left out rather than zero, so the other dataset can fill them
                .drop_nulls("value")
                .unique("timestamp", keep="first", maintain_order=True)
                .sort("timestamp")
            )
        if resolution != self.NATIVE_RESOLUTION:
            assert isinstance(resolution, dt.timedelta)
            frame = frame.group_by_dynamic("timestamp", every=resolution).agg(pl.col("value").mean())
        return frame.cast(SCHEMA)

    @property
    def supported_resolutions(self) -> list[str]:
        return self.SUPPORTED_RESOLUTIONS


class EliaImbalancePriceSource(_EliaImbalancePriceSource, settings=EliaImbalancePriceSourceSettings):
    """Elia's imbalance price per quarter-hour, the settlement price for deviating from the schedule."""

    # The first one is a module's default resolution
    SUPPORTED_RESOLUTIONS: list[str] = ["PT15M", "PT1H"]
    DATASETS = QUARTER_DATASETS
    NATIVE_RESOLUTION = dt.timedelta(minutes=15)

    @property
    def max_age(self) -> dt.timedelta:
        # Elia publishes a quarter's imbalance price shortly after it closes
        return dt.timedelta(minutes=15)


class EliaImbalancePricePerMinuteSourceSettings(NumericSourceSettings):
    type: Literal["elia_imbalance_price_per_minute"] = "elia_imbalance_price_per_minute"
    integration: IntegrationRef[EliaIntegrationSettings] = integration_field(
        "The Elia integration to read the imbalance price from."
    )


class EliaImbalancePricePerMinuteSource(_EliaImbalancePriceSource, settings=EliaImbalancePricePerMinuteSourceSettings):
    """Elia's imbalance price per minute while the market runs: the freshest price signal there is."""

    SUPPORTED_RESOLUTIONS: list[str] = ["PT1M"]
    DATASETS = PER_MINUTE_DATASETS
    NATIVE_RESOLUTION = dt.timedelta(minutes=1)

    @property
    def max_age(self) -> dt.timedelta:
        # Elia publishes the imbalance price every minute
        return dt.timedelta(minutes=1)
