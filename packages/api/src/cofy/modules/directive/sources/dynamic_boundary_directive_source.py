import asyncio
import datetime as dt
from typing import TYPE_CHECKING, Literal

import narwhals as nw
from pydantic import Field

from cofy.api import SourceError
from cofy.modules.timeseries import CacheSettings, ISODuration, NumericSource, NumericSourceSettings, Timeseries

from ..formats.directive import DIRECTIVE_STEPS
from ..source import BoundarySource, BoundarySourceSettings, DirectiveSeriesSource, DirectiveSeriesSourceSettings

if TYPE_CHECKING:
    # Published at runtime by finalize(); the base class is the static stand-in.
    AnyNumericSourceSettings = NumericSourceSettings
    AnyBoundarySourceSettings = BoundarySourceSettings

BOUNDARY_COLUMNS = ("b0", "b1", "b2", "b3")


class DynamicBoundaryDirectiveSourceSettings(DirectiveSeriesSourceSettings):
    type: Literal["dynamic_boundary_directive"] = "dynamic_boundary_directive"
    signal_source: "AnyNumericSourceSettings" = Field(
        description="The values to turn into directive steps, e.g. a price or a forecast."
    )
    boundary_source: "AnyBoundarySourceSettings" = Field(
        description="The four values, in ascending order, on or above which the directive moves up a step, at each moment."
    )
    reverse: bool = Field(
        default=False,
        description="Turn higher values into lower steps instead, e.g. for a price, where a high one should mean using less.",
    )


class DynamicBoundaryDirectiveSource(DirectiveSeriesSource, settings=DynamicBoundaryDirectiveSourceSettings):
    """Directive steps, from a numeric source and boundaries between the steps that change over time."""

    def __init__(
        self,
        signal_source: NumericSource,
        boundary_source: BoundarySource,
        reverse: bool = False,
        cache: CacheSettings | None = None,
    ):
        """A TimeseriesSource that maps numeric values to directive steps using per-timestamp dynamic boundaries.

        Args:
            signal_source: The underlying TimeseriesSource providing the numeric signal values.
            boundary_source: A TimeseriesSource whose dataframe contains a 'timestamp' column and
                four boundary columns ('b0', 'b1', 'b2', 'b3') in ascending order, defining the
                thresholds between directive steps at each timestamp.
            reverse: If True, the mapping of values to directive steps will be reversed (i.e.,
                higher values will correspond to more negative steps).
            cache: Cache what this source fetches, see `TimeseriesSource`.
        """
        super().__init__(cache=cache)
        self.signal_source = signal_source
        self.boundary_source = boundary_source
        self.reverse = reverse

    async def _fetch_timeseries(
        self,
        start: dt.datetime,
        end: dt.datetime,
        resolution: ISODuration,
        **kwargs,
    ) -> Timeseries:
        signal_ts, boundary_ts = await asyncio.gather(
            self.signal_source.fetch_timeseries(start, end, resolution, **kwargs),
            self.boundary_source.fetch_timeseries(start, end, resolution, **kwargs),
        )

        invalid = boundary_ts.frame.filter(
            (nw.col("b0") > nw.col("b1")) | (nw.col("b1") > nw.col("b2")) | (nw.col("b2") > nw.col("b3"))
        )
        if len(invalid) > 0:
            raise SourceError("Boundary columns must be in ascending order (b0 ≤ b1 ≤ b2 ≤ b3).")

        combined = signal_ts.frame.join(boundary_ts.frame, on="timestamp", how="inner")

        steps = DIRECTIVE_STEPS if not self.reverse else list(reversed(DIRECTIVE_STEPS))

        expr = nw.lit(steps[0])
        # [lower, upper): a value exactly on a boundary belongs to the step above it - the one boundary rule,
        # shared with the dispatch strategies.
        for col_name, step in zip(BOUNDARY_COLUMNS, steps[1:], strict=True):
            expr = nw.when(nw.col("value") >= nw.col(col_name)).then(nw.lit(step)).otherwise(expr)

        combined = combined.with_columns(value=expr).select(["timestamp", "value"])

        result = Timeseries(frame=combined, metadata=signal_ts.metadata)
        result.metadata["unit"] = "directive"
        # the result is only as fresh as its least fresh input
        expires = [ts.metadata["expires"] for ts in (signal_ts, boundary_ts) if "expires" in ts.metadata]
        if expires:
            result.metadata["expires"] = min(expires)
        return result

    @property
    def supported_resolutions(self) -> list[str]:
        # The supported resolutions are the intersection of the signal source and boundary source resolutions
        # if one returns an empty list, it means it supports all resolutions, so we can ignore it in the intersection
        signal_resolutions = set(self.signal_source.supported_resolutions)
        boundary_resolutions = set(self.boundary_source.supported_resolutions)
        if not signal_resolutions:
            return list(boundary_resolutions)
        if not boundary_resolutions:
            return list(signal_resolutions)
        return list(signal_resolutions & boundary_resolutions)

    @property
    def extra_args(self) -> dict:
        # The extra args are the union of the signal source and boundary source extra args, with signal source taking precedence in case of conflicts
        return {**self.boundary_source.extra_args, **self.signal_source.extra_args}

    @property
    def max_age(self) -> dt.timedelta | None:
        # The result is only as fresh as its least fresh input, and unknown if either input is unknown
        signal_max_age = self.signal_source.max_age
        boundary_max_age = self.boundary_source.max_age
        if signal_max_age is None or boundary_max_age is None:
            return None
        return min(signal_max_age, boundary_max_age)
