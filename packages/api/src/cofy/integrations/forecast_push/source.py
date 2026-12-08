"""The source a pushed forecast is read through: what the store holds, as of now or as it was known then."""

import datetime as dt
from typing import TYPE_CHECKING, Annotated, Literal

import narwhals as nw
from fastapi import Query
from isodate import strftime
from pydantic import Field

from cofy.api import IntegrationRef, ValidationFailedError, integration_field
from cofy.api.secret import NAME_PATTERN
from cofy.modules.timeseries import (
    Aggregation,
    CacheSettings,
    ISODuration,
    ISOTimedelta,
    NumericSource,
    NumericSourceSettings,
    Timeseries,
    TimeseriesColumn,
    TimeseriesKind,
    Unit,
)

from .ingest import QUANTILES
from .integration import ForecastPushIntegration, ForecastPushIntegrationSettings

if TYPE_CHECKING:
    from cofy.store import SeriesRow


class PushedForecastSourceSettings(NumericSourceSettings):
    type: Literal["pushed_forecast"] = "pushed_forecast"
    integration: IntegrationRef[ForecastPushIntegrationSettings] = integration_field(
        "The forecast_push integration to read what was pushed from."
    )
    series: str = Field(
        pattern=NAME_PATTERN,
        description="The pushed series to read, as its pushes' `source` field names it, e.g. `ecopower`.",
    )
    unit: Unit | str | None = Field(
        None, description="The unit of the values, such as EUR/MWh; shown to consumers of the series."
    )
    resolution: ISOTimedelta = Field(
        dt.timedelta(minutes=15),
        description="The resolution the pushes come at, such as PT15M. This is the only resolution the series is "
        "served at: pushed quantiles are not resampled.",
        json_schema_extra={"x-advanced": True},
    )


class PushedForecastSource(NumericSource, settings=PushedForecastSourceSettings):
    """A forecast pushed to this community through its forecast_push integration, read back from the store.

    Every timestamp carries the newest value known for it, and its issue time is the series' `issued_at`. A read
    with `as_of` answers what was known at that moment instead: the newest issue at or before it, per timestamp.
    """

    kind: TimeseriesKind = TimeseriesKind.OTHER

    def __init__(
        self,
        series: str,
        integration: ForecastPushIntegration,
        unit: Unit | str | None = None,
        resolution: dt.timedelta = dt.timedelta(minutes=15),
        cache: CacheSettings | None = None,
    ) -> None:
        """A pushed forecast, read from the store.

        Args:
            series: The pushed series to read, as its pushes' `source` field names it.
            integration: The forecast_push integration holding the store the pushes are kept in.
            unit: The unit of the values, shown to consumers of the series.
            resolution: The resolution the pushes come at; the only one the series is served at.
            cache: Cache what this source fetches, see `TimeseriesSource`.
        """
        super().__init__(cache=cache)
        self.integration = integration
        self.series = series
        self.unit = unit
        self.resolution = resolution

    async def _fetch_timeseries(
        self,
        start: dt.datetime,
        end: dt.datetime,
        resolution: ISODuration,
        *,
        as_of: dt.datetime | None = None,
        **kwargs,
    ) -> Timeseries:
        resolution_iso = strftime(resolution, "P%P")
        if resolution_iso != strftime(self.resolution, "P%P"):
            raise ValidationFailedError(
                f"Resolution {resolution_iso} is not supported. A pushed forecast is served at the resolution its "
                f"pushes come at: {strftime(self.resolution, 'P%P')}.",
                loc=("query", "resolution"),
            )
        rows = await self.integration.repository.read(self.integration.series_id(self.series), start, end, as_of=as_of)
        return Timeseries(
            frame=self._frame(rows),
            metadata=self._metadata(rows),
        )

    def _frame(self, rows: list["SeriesRow"]) -> nw.DataFrame:
        data: dict[str, list] = {"timestamp": [row.timestamp for row in rows]}
        # `value` is what was pushed as one, or the median when only quantiles were pushed
        data["value"] = [
            row.columns.get("value") if row.columns.get("value") is not None else row.columns.get("p50") for row in rows
        ]
        for name in QUANTILES:
            data[name] = [row.columns.get(name) for row in rows]
        return nw.from_dict(data, backend="polars")

    def _metadata(self, rows: list["SeriesRow"]) -> dict:
        metadata: dict = {}
        if self.unit is not None:
            metadata["unit"] = self.unit
        elif rows and (pushed_unit := max(rows, key=lambda row: row.issued_at).columns.get("unit")) is not None:
            # The configured unit wins when there is one; otherwise what the newest push carried is reported
            metadata["unit"] = pushed_unit
        if rows:
            metadata["issued_at"] = max(row.issued_at for row in rows)
        return metadata

    @property
    def columns(self) -> list[TimeseriesColumn]:
        unit = self.unit
        return [
            TimeseriesColumn(
                name="value",
                description="The forecast itself, as it was pushed; its median when only quantiles were pushed.",
                unit=unit,
                aggregation=Aggregation.MEAN,
            ),
            *(
                TimeseriesColumn(
                    name=name,
                    description=f"The {name[1:]}th percentile of the forecast, as it was pushed.",
                    unit=unit,
                    aggregation=Aggregation.MEAN,
                )
                for name in QUANTILES
            ),
        ]

    @property
    def supported_resolutions(self) -> list[str]:
        return [strftime(self.resolution, "P%P")]

    @property
    def max_age(self) -> dt.timedelta:
        # Pushes arrive continuously; a minute keeps a cached read close to the newest known forecast while
        # sparing the store the repeated reads
        return dt.timedelta(minutes=1)

    @property
    def extra_args(self) -> dict:
        return {
            "as_of": Annotated[
                dt.datetime | None,
                Query(
                    default=None,
                    description="Serve what was known at this moment: the newest issue at or before it, per timestamp.",
                ),
            ]
        }
