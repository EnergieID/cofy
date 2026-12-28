import datetime as dt
import re
from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, create_model

from ..format import GenericTimeseriesFormat, TimeseriesFormat, TimeseriesFormatSettings
from ..model import ISODuration, Timeseries
from ..source import TimeseriesColumn

DataType = TypeVar("DataType", bound=BaseModel)
MetadataType = TypeVar("MetadataType", bound=BaseModel)


class DefaultDataType(BaseModel):
    timestamp: dt.datetime
    value: float


class DefaultMetadataType(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)
    start: dt.datetime | None = None
    end: dt.datetime | None = None
    format: str = "json"
    resolution: ISODuration | None = None
    issued_at: dt.datetime | None = Field(
        None, description="When this data was issued, as far as its source says: what it was known at."
    )
    unit: str | None = Field(
        None, description="The unit of the values, when one unit fits them all; `columns` gives the unit of each."
    )
    columns: list[TimeseriesColumn] | None = Field(
        None, description="The columns next to `timestamp` in each record, in order: their unit and how they aggregate."
    )


class ResponseModel(BaseModel, Generic[DataType, MetadataType]):
    metadata: MetadataType
    data: list[DataType]


class BaseJSONFormat(TimeseriesFormat, Generic[DataType, MetadataType]):
    """Timeseries format for JSON, shared by the formats of each family that respond with it."""

    name = "json"

    # We need to pass the typing info at runtime, otherwise we don't have enough info to create the openapi schema
    # root cause is type erasure, see https://github.com/python/typing/issues/629#issuecomment-1831106590
    def __init__(self, DT: type[DataType] | None = None, MT: type[MetadataType] | None = None):
        super().__init__()
        self.DT = DT or DefaultDataType
        self.MT = MT or DefaultMetadataType
        # ty can't follow the runtime parameterization of the generic model from instance variables.
        self.ResponseModel = ResponseModel[self.DT, self.MT]  # ty: ignore[invalid-type-form]

    def format(self, timeseries: Timeseries) -> ResponseModel:
        return self.ResponseModel(
            metadata=self.MT(**timeseries.metadata),
            data=[self.DT(**row) for row in timeseries.to_arr()],
        )

    @property
    def ReturnType(self) -> type:
        return self.ResponseModel


class JSONFormatSettings(TimeseriesFormatSettings):
    type: Literal["json"] = "json"


class JSONFormat(
    BaseJSONFormat[DataType, MetadataType],
    GenericTimeseriesFormat,
    Generic[DataType, MetadataType],
    settings=JSONFormatSettings,
):
    """The data as JSON, with its unit and resolution alongside."""

    def for_columns(self, columns: list[TimeseriesColumn]) -> "JSONFormat":
        if [column.name for column in columns] == ["value"]:
            return self
        return JSONFormat(_record_model(columns), self.MT)


def _record_model(columns: list[TimeseriesColumn]) -> type[BaseModel]:
    """A record with `timestamp` and a number per column, keyed by the column's name as is, dots included.

    The record is named after its columns, so formats for other columns get schemas of their own in an OpenAPI
    document. Column names need not be identifiers: each field carries its name as alias.
    """
    fields: dict[str, Any] = {"timestamp": (dt.datetime, ...)}
    for column in columns:
        field = _field_name(column.name, fields)
        fields[field] = (float | None, Field(alias=column.name, description=column.description))
    name = _pascal("_".join(column.name for column in columns)) + "Record"
    return create_model(name, __config__=ConfigDict(populate_by_name=True), **fields)


def _field_name(column: str, taken: dict[str, Any]) -> str:
    """A Python identifier for a column name such as `consumption.total`, unique among the fields `taken`."""
    base = re.sub(r"\W", "_", column).strip("_") or "column"
    if base[0].isdigit():
        base = f"c_{base}"
    field, n = base, 1
    while field in taken:
        n += 1
        field = f"{base}_{n}"
    return field


def _pascal(name: str) -> str:
    return "".join(word.capitalize() for word in re.split(r"[\W_]+", name))
