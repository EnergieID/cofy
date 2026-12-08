"""Elia's system imbalance forecast: what the Belgian system's imbalance is expected to be, per quarter-hour.

Elia predicts every minute, for the quarter running (ods136) and the one after it (ods147), a point forecast in MW
and the probability of the imbalance landing in each of six bands. This source serves, per forecasted quarter-hour,
the newest prediction known for it: the strategy reads the freshest view Elia published, and the `issued_at` in the
metadata says when that view was formed.
"""

import asyncio
import datetime as dt
from typing import Literal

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
    TimeseriesColumn,
    TimeseriesKind,
    Unit,
)

from .integration import EliaIntegration, EliaIntegrationSettings

# The quarter running first, then the one after it; a sort on the prediction time decides the winner anyway
CURRENT_QUARTER_DATASET = "ods136"
NEXT_QUARTER_DATASET = "ods147"

# The six MW bands the probability of the system imbalance landing in, as the datasets name them, with what each
# band's column says
BANDS = {
    "p_below_-400": (
        "predictions_categoricalsiprediction_from_minus_inf_to_minus_400",
        "below -400",
    ),
    "p_-400_-200": (
        "predictions_categoricalsiprediction_from_minus_400_to_minus_200",
        "-400 to -200",
    ),
    "p_-200_0": ("predictions_categoricalsiprediction_from_minus_200_to_0", "-200 to 0"),
    "p_0_200": ("predictions_categoricalsiprediction_from_0_to_200", "0 to 200"),
    "p_200_400": ("predictions_categoricalsiprediction_from_200_to_400", "200 to 400"),
    "p_above_400": ("predictions_categoricalsiprediction_from_400_to_inf", "above 400"),
}

SELECTED_FIELDS = ",".join(
    [
        "predictions_forecastedtimeutc",
        "predictiontimeutc",
        "predictions_silinearregressionforecast",
        *(field for field, _ in BANDS.values()),
    ]
)

SCHEMA = pl.Schema(
    {
        "timestamp": pl.Datetime(time_zone="UTC"),
        "value": pl.Float64,
        **{name: pl.Float64 for name in BANDS},
    }
)


class EliaSystemImbalanceForecastSourceSettings(NumericSourceSettings):
    type: Literal["elia_system_imbalance_forecast"] = "elia_system_imbalance_forecast"
    integration: IntegrationRef[EliaIntegrationSettings] = integration_field(
        "The Elia integration to read the system imbalance forecast from."
    )


class EliaSystemImbalanceForecastSource(NumericSource, settings=EliaSystemImbalanceForecastSourceSettings):
    """Elia's system imbalance forecast, as MW with the probability of each of six MW bands.

    Served per forecasted quarter-hour, at the newest prediction known for it. The probabilities are fractions
    between 0 and 1 and sum to one; the point forecast is the linear-regression prediction in MW.
    """

    kind: TimeseriesKind = TimeseriesKind.OTHER
    unit = Unit.MW
    aggregation = Aggregation.MEAN

    # A forecast is for a quarter-hour, and this is the only resolution it is served at: the probabilities of
    # several quarter-hours do not average into one
    SUPPORTED_RESOLUTIONS: list[str] = ["PT15M"]

    def __init__(
        self,
        integration: EliaIntegration | None = None,
        cache: CacheSettings | None = None,
    ) -> None:
        """Elia's system imbalance forecast for the running and the coming quarter-hour.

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
                f"Resolution {resolution_iso} is not supported. A forecast of the system imbalance is served per "
                f"quarter-hour, as Elia issues it.",
                loc=("query", "resolution"),
            )

        async with self.integration.client() as client:
            responses = await asyncio.gather(
                self._fetch_dataset(client, CURRENT_QUARTER_DATASET, start, end),
                self._fetch_dataset(client, NEXT_QUARTER_DATASET, start, end),
            )

        records = [record for response in responses for record in response]
        return Timeseries(
            frame=self._build_frame(records),
            metadata=self._metadata(records),
        )

    async def _fetch_dataset(
        self, client: httpx.AsyncClient, dataset: str, start: dt.datetime, end: dt.datetime
    ) -> list[dict]:
        return await self._export(
            client,
            dataset,
            where=(
                f'predictions_forecastedtimeutc>="{start.isoformat()}" '
                f'and predictions_forecastedtimeutc<"{end.isoformat()}"'
            ),
            select=SELECTED_FIELDS,
            order_by="predictiontimeutc",
        )

    @staticmethod
    async def _export(client: httpx.AsyncClient, dataset: str, **params) -> list[dict]:
        response = await client.get(f"/{dataset}/exports/json", params=params)
        response.raise_for_status()
        return response.json()

    def _build_frame(self, records: list[dict]) -> pl.DataFrame:
        frame = pl.DataFrame(schema=SCHEMA)
        if records:
            frame = (
                pl.DataFrame(
                    records,
                    schema_overrides={
                        "predictions_silinearregressionforecast": pl.Float64,
                        **{field: pl.Float64 for field, _ in BANDS.values()},
                    },
                )
                .select(
                    timestamp=pl.col("predictions_forecastedtimeutc").str.to_datetime(time_zone="UTC"),
                    issued_at=pl.col("predictiontimeutc").str.to_datetime(time_zone="UTC"),
                    value=pl.col("predictions_silinearregressionforecast"),
                    **{name: pl.col(field) for name, (field, _) in BANDS.items()},
                )
                # The newest prediction of each forecasted quarter-hour wins; the next quarter's (ods147) predicts
                # it before the running quarter's (ods136) does
                .sort("issued_at", descending=True)
                .unique(subset=["timestamp"], keep="first", maintain_order=True)
                .drop("issued_at")
                .sort("timestamp")
                .cast(SCHEMA)
            )
        return frame

    def _metadata(self, records: list[dict]) -> dict:
        metadata: dict = {"unit": Unit.MW, "source": "Elia Open Data"}
        if records:
            # When each forecasted quarter-hour's newest prediction was made: the moment this data was known
            metadata["issued_at"] = max(dt.datetime.fromisoformat(record["predictiontimeutc"]) for record in records)
        return metadata

    @property
    def columns(self) -> list[TimeseriesColumn]:
        return [
            TimeseriesColumn(
                name="value",
                description="The expected system imbalance, in MW, at the newest prediction known for it.",
                unit=Unit.MW,
                aggregation=Aggregation.MEAN,
            ),
            *(
                TimeseriesColumn(
                    name=name,
                    description=f"The probability of the system imbalance landing in the {band} MW band.",
                    aggregation=Aggregation.MEAN,
                )
                for name, (_, band) in BANDS.items()
            ),
        ]

    @property
    def supported_resolutions(self) -> list[str]:
        return self.SUPPORTED_RESOLUTIONS

    @property
    def max_age(self) -> dt.timedelta:
        # Elia re-issues the forecast every minute
        return dt.timedelta(minutes=1)
