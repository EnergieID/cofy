import datetime as dt
from typing import TYPE_CHECKING, Annotated, Any, Generic, Literal, TypeVar

from fastapi import Depends, Query, Request, Response
from isodate import ISO8601Error, parse_duration
from pydantic import Field, create_model

from cofy.api import Module, ModuleSettings, ValidationFailedError
from cofy.api.errors import problem_response

from .alignment import ceil_datetime, floor_datetime
from .format import GenericTimeseriesFormat, GenericTimeseriesFormatSettings, TimeseriesFormat
from .formats.csv import CSVFormat
from .formats.json import JSONFormat
from .model import ISODuration
from .source import TimeseriesColumn, TimeseriesKind, TimeseriesSource, TimeseriesSourceSettings

if TYPE_CHECKING:
    # Published at runtime by finalize(); the base class is the static stand-in.
    AnyTimeseriesSourceSettings = TimeseriesSourceSettings
    AnyGenericTimeseriesFormatSettings = GenericTimeseriesFormatSettings

S = TypeVar("S", bound=TimeseriesSource)


class TimeseriesModuleSettings(ModuleSettings):
    type: Literal["timeseries"] = "timeseries"
    # Unresolved until cofy.api.finalize() publishes the discriminated unions - see there.
    source: "AnyTimeseriesSourceSettings" = Field(description="Where the data comes from.")
    formats: "list[AnyGenericTimeseriesFormatSettings] | None" = Field(
        None,
        description="The formats the data is offered in. Defaults to JSON and CSV.",
        json_schema_extra={"x-advanced": True},
    )


class TimeseriesModule(Module, Generic[S], settings=TimeseriesModuleSettings):
    type: str = "timeseries"
    type_description: str = "Serves any time series."
    source: S
    formats: list[TimeseriesFormat]

    def __init__(
        self,
        *,
        source: S,
        formats: list[TimeseriesFormat] | None = None,
        extra_args: dict | None = None,
        supported_resolutions: list[str] | None = None,
        default_args: dict | None = None,
        **kwargs,
    ):
        self.source = source
        self.formats = [
            format.for_columns(source.columns) if isinstance(format, GenericTimeseriesFormat) else format
            for format in (formats if formats is not None else [JSONFormat(), CSVFormat()])
        ]
        self._extra_args = extra_args or source.extra_args
        self._supported_resolutions = supported_resolutions or source.supported_resolutions
        self._default_args_override = default_args or {}
        super().__init__(**kwargs)

    def init_routes(self):
        super().init_routes()

        for i, format in enumerate(self.formats):
            self.create_format_endpoint(format, default=(i == 0))

    @property
    def DynamicParameters(self):
        return create_model("DynamicParameters", **self._extra_args)

    def _resolve_end(
        self,
        *,
        start: dt.datetime,
        end: dt.datetime | None,
        limit: int | None,
        resolution: ISODuration,
        end_provided_by_api: bool,
        limit_provided_by_api: bool,
    ) -> dt.datetime | None:
        explicit_end = end
        limit_end = start + limit * resolution if limit is not None else None

        if end_provided_by_api and not limit_provided_by_api:
            return explicit_end
        if limit_provided_by_api and not end_provided_by_api:
            return limit_end

        if explicit_end is None:
            return limit_end
        if limit_end is None:
            return explicit_end

        return max(explicit_end, limit_end)

    @property
    def kind(self) -> TimeseriesKind:
        """What this module's series shows, as its source declares it, e.g. `TimeseriesKind.TARIFF`."""
        return self.source.kind

    @property
    def tag(self) -> dict[str, Any]:
        """The tag info of the implementation, with the kind of series and its columns alongside the module type.

        `x-columns` describes every column next to `timestamp` as `TimeseriesColumn` does, the same as each response's
        `columns` metadata, so a consumer knows the columns, their units and how they aggregate before fetching data.
        """
        return super().tag | {
            "x-kind": self.source.kind.value,
            "x-columns": [column.model_dump(mode="json") for column in self.source.columns],
        }

    def _columns(self, metadata: dict) -> list[TimeseriesColumn]:
        """The source's columns as served: the unit a single column was fetched in, when the source reports one,
        overrides the unit it declares."""
        columns = self.source.columns
        unit = metadata.get("unit")
        if len(columns) == 1 and unit is not None and unit != columns[0].unit:
            return [columns[0].model_copy(update={"unit": unit})]
        return columns

    def create_format_endpoint(self, format: TimeseriesFormat, default: bool = False):
        supported_resolutions = self._supported_resolutions

        # Always documented, so a client can tell what it may ask for: the resolutions the source supports, or any
        # ISO 8601 duration when it supports all. An empty enum would allow nothing in JSON Schema.
        resolution_schema = {"enum": supported_resolutions} if supported_resolutions else {"format": "duration"}

        def resolution_query(
            resolution: Annotated[
                str | None,
                Query(
                    description="Resolution of the timeseries in ISO8601 duration format (e.g. PT1H for 1 hour).",
                    json_schema_extra=resolution_schema,
                ),
            ] = self.merged_default_args["resolution"],
        ) -> ISODuration | None:
            if resolution is None:
                raise ValidationFailedError("Resolution must be provided.", loc=("query", "resolution"))

            if supported_resolutions and resolution not in supported_resolutions:
                raise ValidationFailedError(
                    f"Resolution {resolution} is not supported. Supported resolutions are: {', '.join(supported_resolutions)}",
                    loc=("query", "resolution"),
                )

            try:
                return parse_duration(resolution) if resolution is not None else None
            except ISO8601Error as e:
                raise ValidationFailedError(
                    f"Invalid resolution format: {resolution}. Must be a valid ISO8601 duration string.",
                    loc=("query", "resolution"),
                ) from e

        # ty doesn't allow defining these inside the function definitions
        resolution_default = Depends(resolution_query)
        params_default = Depends()

        async def get_timeseries(
            request: Request,
            response: Response,
            start: Annotated[
                dt.datetime,
                Query(
                    default_factory=self.merged_default_args["start"],
                    description="Start datetime in ISO8601 format",
                ),
            ],
            end: Annotated[
                dt.datetime | None,
                Query(
                    default_factory=self.merged_default_args["end"],
                    description="End datetime in ISO8601 format, if both end and limit are provided, the later of the two will be used",
                ),
            ],
            offset: Annotated[
                int | None, Query(description="Offset in number of resolution steps")
            ] = self.merged_default_args["offset"],
            limit: Annotated[
                int | None,
                Query(
                    description="Limit number of resolution steps, if both end and limit are provided, the later of the two will be used"
                ),
            ] = self.merged_default_args["limit"],
            resolution: ISODuration = resolution_default,
            params: self.DynamicParameters = params_default,
        ):
            # validate inputs
            if start is None:
                raise ValidationFailedError("Start datetime must be provided.", loc=("query", "start"))
            # If no timezone is provided, assume UTC
            if start.tzinfo is None:
                start = start.replace(tzinfo=dt.UTC)
            if end is not None and end.tzinfo is None:
                end = end.replace(tzinfo=dt.UTC)
            # align defaulted bounds to the resolution, so repeated default requests ask for the same range
            if isinstance(resolution, dt.timedelta):
                if "start" not in request.query_params:
                    start = floor_datetime(start, resolution)
                if end is not None and "end" not in request.query_params:
                    end = ceil_datetime(end, resolution)
            # calculate adjusted start and end based on offset and limit
            if offset is not None:
                start += offset * resolution
                if end is not None:
                    end += offset * resolution

            end = self._resolve_end(
                start=start,
                end=end,
                limit=limit,
                resolution=resolution,
                end_provided_by_api="end" in request.query_params,
                limit_provided_by_api="limit" in request.query_params,
            )

            if end is None:
                raise ValidationFailedError("Either end datetime or limit must be provided.")
            if start >= end:
                raise ValidationFailedError("Start datetime must be before end datetime.", loc=("query", "end"))

            assert end is not None  # for type checker, we know end is not None here

            # extract extra args
            extra_args = params.model_dump(exclude_unset=True)

            # fetch timeseries data
            timeseries = await self.source.fetch_timeseries(start=start, end=end, resolution=resolution, **extra_args)

            # add metadata
            timeseries.metadata["start"] = start
            timeseries.metadata["end"] = end
            timeseries.metadata["resolution"] = resolution
            timeseries.metadata["format"] = format.name
            columns = self._columns(timeseries.metadata)
            timeseries.metadata["columns"] = columns
            if len(columns) == 1 and columns[0].unit is not None:
                timeseries.metadata.setdefault("unit", columns[0].unit)
            now = dt.datetime.now(dt.UTC)
            max_age = self.source.max_age
            if "expires" not in timeseries.metadata and max_age is not None:
                timeseries.metadata["expires"] = now + max_age

            # return in requested format, built for the columns this response actually has
            result = (
                format.for_columns(columns).format(timeseries)
                if isinstance(format, GenericTimeseriesFormat)
                else format.format(timeseries)
            )

            expires = timeseries.metadata.get("expires")
            if expires is not None:
                # formats returning their own Response ignore headers set on the injected one
                target = result if isinstance(result, Response) else response
                target.headers["Cache-Control"] = f"max-age={max(round((expires - now).total_seconds()), 0)}"

            return result

        self.add_api_route(
            "" if default else f".{format.name}",
            get_timeseries,
            methods=["GET"],
            responses={**format.responses, 502: problem_response("The source failed to deliver its data")},
            response_class=format.response_class,
            operation_id=(None if default else f"{get_timeseries.__name__}:{format.name}"),
        )

    @property
    def default_args(self):
        return {
            "start": lambda: dt.datetime.now(dt.UTC) - dt.timedelta(days=1),
            "end": lambda: dt.datetime.now(dt.UTC),
            "offset": 0,
            "limit": None,
            "resolution": "PT1H" if not self._supported_resolutions else self._supported_resolutions[0],
        }

    @property
    def merged_default_args(self):
        return self.default_args | self._default_args_override
