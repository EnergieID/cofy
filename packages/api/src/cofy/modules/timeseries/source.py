import datetime as dt
from abc import ABC, abstractmethod
from enum import StrEnum
from typing import Any, Literal

from opentelemetry import trace
from pydantic import BaseModel, ConfigDict, Field

from cofy.api import BaseSettingsModel, CofyError, FromSettingsMixin, Referable, SourceError, SourceUnauthorizedError

from .cache import CacheSettings, TimeseriesCache
from .model import ISODuration, Timeseries

TRACER = trace.get_tracer(__name__)


class TimeseriesKind(StrEnum):
    """What a timeseries shows, as its source declares it. `other` covers anything the enum doesn't."""

    ENERGY_BALANCE = "energy_balance"
    CONSUMPTION = "consumption"
    INJECTION = "injection"
    NET_VOLUME = "net_volume"
    PRODUCTION = "production"

    TARIFF = "tariff"
    SIMULTANEITY = "simultaneity"
    DIRECTIVE = "directive"
    OTHER = "other"


class Unit(StrEnum):
    """The units COFY knows, as they appear in the data. A unit is not limited to these: any other string is a unit
    too, which consumers should show as is. Sources use these where they fit, so consumers can map them reliably.
    """

    WH = "Wh"
    KWH = "kWh"
    MWH = "MWh"
    W = "W"
    KW = "kW"
    MW = "MW"
    EUR_PER_KWH = "EUR/kWh"
    EUR_PER_MWH = "EUR/MWh"
    PERCENT = "%"
    CUBIC_METRE = "m3"


class Aggregation(StrEnum):
    """How the values of a column combine into a coarser resolution.

    Every value covers the interval from its timestamp to the next one, so a consumer resampling a series knows what
    to do both ways: values of a `sum` column are totals over their interval, to be added up into a longer one; values
    of the other aggregations hold throughout their interval, so a finer resolution repeats them.
    """

    SUM = "sum"
    """A quantity per interval, such as energy in kWh."""
    MEAN = "mean"
    """A level or rate over the interval, such as a tariff, a power or a percentage."""
    MIN = "min"
    """The lowest level reached in the interval."""
    MAX = "max"
    """The highest level reached in the interval."""


class TimeseriesColumn(BaseModel):
    """One column next to `timestamp` in a timeseries: what it holds, in which unit, and how it aggregates.

    Published as is to consumers, both in the OpenAPI document (`x-columns` on the module's tag) and in every response
    (`columns` in its metadata), so they can label, convert and resample the data without guessing.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(
        description="The column's key in a JSON record and its header in CSV. Dots may group related columns, as in "
        "`consumption.total`, but are part of the name: the data stays flat."
    )
    description: str | None = Field(None, description="What the column holds.")
    unit: Unit | str | None = Field(
        None,
        description="The unit of the values: one of the known units where it fits, such as `kWh`, `EUR/MWh` or `%`, "
        "and any other string otherwise, to be shown as is.",
    )
    aggregation: Aggregation | None = Field(
        None, description="How the values combine into a coarser resolution; not declared when left out."
    )


class TimeseriesSourceSettings(BaseSettingsModel):
    type: Literal["timeseries_source"] = "timeseries_source"
    cache: CacheSettings | None = Field(
        None,
        description="Keep what this source fetches, to answer repeated requests faster and spare the upstream service.",
        json_schema_extra={"x-advanced": True},
    )

    @classmethod
    def union_annotations(cls) -> tuple[Any, ...]:
        # Wherever a source of this family fits, a reference to a source resource holding one fits too.
        return (Referable("source", family=cls),)


class TimeseriesSource(FromSettingsMixin, ABC, settings=TimeseriesSourceSettings, abstract=True):
    """A source of any timeseries."""

    kind: TimeseriesKind = TimeseriesKind.OTHER
    """What this source's series shows, e.g. `TimeseriesKind.TARIFF`. Consumers may use it to pick a label or an icon,
    or to decide where to offer the series; how to read the values is up to `columns`. Sources that fit a family
    declare their kind there.
    """

    unit: Unit | str | None = None
    """The unit of the single `value` column, e.g. `Unit.KWH`; any other string where no known unit fits. Sources naming their own `columns` give each its unit."""

    aggregation: Aggregation | None = None
    """How the single `value` column aggregates, see `Aggregation`. Sources naming their own `columns` give each its
    aggregation."""

    def __init__(self, cache: CacheSettings | None = None):
        """A source caching what it fetches if `cache` is given, for the source's own max_age unless it says otherwise."""
        self._cache = (
            TimeseriesCache(self._fetch_timeseries, cache, lambda: self.max_age) if cache is not None else None
        )

    async def fetch_timeseries(
        self,
        start: dt.datetime,
        end: dt.datetime,
        resolution: ISODuration,
        **kwargs,
    ) -> Timeseries:
        """Fetch timeseries data between start and end datetimes with the given resolution, from the cache if enabled.

        Anything the source raises other than a `CofyError` is a `SourceError`, its cause logged rather than shown.
        """
        attributes = {
            "cofy.source": type(self).__name__,
            "cofy.timeseries.start": start.isoformat(),
            "cofy.timeseries.end": end.isoformat(),
            "cofy.timeseries.resolution": str(resolution),
        }
        with TRACER.start_as_current_span("fetch timeseries", attributes=attributes) as span:
            try:
                if self._cache is not None:
                    timeseries = await self._cache.fetch(start, end, resolution, **kwargs)
                else:
                    timeseries = await self._fetch_timeseries(start, end, resolution, **kwargs)
            except CofyError:
                raise
            except Exception as exc:
                raise _source_error(exc) from exc
            span.set_attributes(_summary(timeseries))
            return timeseries

    @abstractmethod
    async def _fetch_timeseries(
        self,
        start: dt.datetime,
        end: dt.datetime,
        resolution: ISODuration,
        **kwargs,
    ) -> Timeseries:
        """Fetch the timeseries data itself, uncached."""

    @property
    def cache(self) -> TimeseriesCache | None:
        """The cache this source serves from, if enabled."""
        return self._cache

    @property
    def supported_resolutions(self) -> list[str]:
        """Optionally specify supported resolutions for this source, e.g. ["PT15M", "P1D"]. If empty, all resolutions are supported."""
        return []

    @property
    def extra_args(self) -> dict:
        """Optionally specify extra keyword args that this source supports, e.g. {"country_code": str}. This can be used by the frontend to dynamically generate query forms."""
        return {}

    @property
    def max_age(self) -> dt.timedelta | None:
        """Optionally specify how long fetched data stays valid, used for caching. None means unknown."""
        return None

    @property
    def columns(self) -> list[TimeseriesColumn]:
        """The columns next to `timestamp` in what this source fetches, in order; one `value` by default.

        The default describes `value` with the source's `unit` and `aggregation`. A source fetching other columns
        names them all here, each with its own unit and aggregation.
        """
        return [
            TimeseriesColumn(
                name="value",
                description="The value at the timestamp.",
                unit=self.unit,
                aggregation=self.aggregation,
            )
        ]


def _source_error(exc: Exception) -> SourceError:
    # httpx and requests both raise for an error status with the response attached
    response = getattr(exc, "response", None)
    if getattr(response, "status_code", None) in (401, 403):
        return SourceUnauthorizedError("The service this source fetches from rejected its credentials.")
    return SourceError("The source failed to deliver its data.")


def _summary(timeseries: Timeseries) -> dict[str, int | str]:
    frame = timeseries.frame
    summary: dict[str, int | str] = {"cofy.timeseries.rows": len(frame)}
    if len(frame) > 0 and "timestamp" in frame.columns:
        summary["cofy.timeseries.first"] = str(frame.item(0, "timestamp"))
        summary["cofy.timeseries.last"] = str(frame.item(len(frame) - 1, "timestamp"))
    return summary


class NumericSourceSettings(TimeseriesSourceSettings):
    type: Literal["numeric_source"] = "numeric_source"


class NumericSource(TimeseriesSource, settings=NumericSourceSettings, abstract=True):
    """A source of numeric values."""


CONSUMPTION = "consumption.total"
"""The column of an energy balance holding all energy taken from the grid."""
INJECTION = "injection.total"
"""The column of an energy balance holding all energy given to the grid."""


class EnergyBalanceSourceSettings(TimeseriesSourceSettings):
    type: Literal["energy_balance_source"] = "energy_balance_source"


class EnergyBalanceSource(TimeseriesSource, settings=EnergyBalanceSourceSettings, abstract=True):
    """A source of the energy a connection takes from the grid and gives to it, both positive in kWh."""

    kind: TimeseriesKind = TimeseriesKind.ENERGY_BALANCE

    unit = Unit.KWH
    aggregation = Aggregation.SUM

    @property
    def columns(self) -> list[TimeseriesColumn]:
        return [
            TimeseriesColumn(
                name=CONSUMPTION,
                description="All energy taken from the grid.",
                unit=Unit.KWH,
                aggregation=Aggregation.SUM,
            ),
            TimeseriesColumn(
                name=INJECTION, description="All energy given to the grid.", unit=Unit.KWH, aggregation=Aggregation.SUM
            ),
        ]
