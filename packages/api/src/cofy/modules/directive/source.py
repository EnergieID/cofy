from typing import Literal

from cofy.modules.timeseries import TimeseriesColumn, TimeseriesKind, TimeseriesSource, TimeseriesSourceSettings


class DirectiveSeriesSourceSettings(TimeseriesSourceSettings):
    type: Literal["directive_series_source"] = "directive_series_source"


class DirectiveSeriesSource(TimeseriesSource, settings=DirectiveSeriesSourceSettings, abstract=True):
    """A source of directive steps."""

    kind: TimeseriesKind = TimeseriesKind.DIRECTIVE
    # A step is an instruction for its interval: no aggregation of steps means anything, so none is declared.


class BoundarySourceSettings(TimeseriesSourceSettings):
    type: Literal["boundary_source"] = "boundary_source"


class BoundarySource(TimeseriesSource, settings=BoundarySourceSettings, abstract=True):
    """A source of directive boundaries, in four ascending columns `b0` to `b3` per timestamp."""

    kind: TimeseriesKind = TimeseriesKind.OTHER

    @property
    def columns(self) -> list[TimeseriesColumn]:
        return [
            TimeseriesColumn(
                name=f"b{i}",
                description=f"The value on or above which the directive moves up from step {i - 2} to step {i - 1}.",
            )
            for i in range(4)
        ]
