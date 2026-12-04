import asyncio
import datetime as dt
from typing import Annotated, Literal

import polars as pl
from fastapi import Query
from pydantic import Field

from cofy.api import IntegrationRef, ValidationFailedError, integration_field
from cofy.modules.timeseries import (
    CONSUMPTION,
    INJECTION,
    CacheSettings,
    EnergyBalanceSource,
    EnergyBalanceSourceSettings,
    ISODuration,
    Timeseries,
    Unit,
)

from .integration import EvoIntegration, EvoIntegrationSettings

EAN_PATTERN = r"^\d{18}$"


def kwh(amount: str | float | None) -> float | None:
    """An amount EvO gives, in kWh, or None when it gives none."""
    return None if amount is None else float(amount)


class EvoConnectionSourceSettings(EnergyBalanceSourceSettings):
    # Not registered itself: the shared fields of the EvO connection sources.
    type: Literal["evo_connection"] = "evo_connection"
    ean: str | None = Field(
        None,
        pattern=EAN_PATTERN,
        description="The EAN code of the connection. When empty, each request picks one.",
    )
    integration: IntegrationRef[EvoIntegrationSettings] = integration_field(
        "The EvO integration to read the connection with."
    )


class EvoConnectionSource(EnergyBalanceSource):
    """The energy balance of a connection, from EvO's (Energie van Ons) Connection Usage Service."""

    data_kind: str
    """The kind of data in the Connection Usage Service, as named in its path."""

    def __init__(
        self,
        integration: EvoIntegration,
        ean: str | None = None,
        cache: CacheSettings | None = None,
    ) -> None:
        """The energy one connection takes from the grid and gives to it, in kWh per quarter-hour.

        Args:
            integration: The EvO account to read the connection with.
            ean: EAN18 code of the connection; when None, each fetch passes one as `ean`.
            cache: Cache what this source fetches, see `TimeseriesSource`.
        """
        super().__init__(cache=cache)
        self.ean = ean
        self.client = integration.client

    def _balance(self, record: dict) -> tuple[float | None, float | None]:
        """The consumption and injection of a record, in kWh; None where it has no amount."""
        raise NotImplementedError

    async def _fetch_timeseries(
        self,
        start: dt.datetime,
        end: dt.datetime,
        resolution: ISODuration,
        ean: str | None = None,
        **kwargs,
    ) -> Timeseries:
        ean = ean or self.ean
        if ean is None:
            raise ValidationFailedError("An EAN must be provided.", loc=("query", "ean"))

        records = await asyncio.to_thread(self.client.connection_data, ean, self.data_kind, start, end)
        balances = [self._balance(record) for record in records]
        frame = pl.DataFrame(
            {
                "timestamp": [record["delivery_start"] for record in records],
                CONSUMPTION: [consumption for consumption, _ in balances],
                INJECTION: [injection for _, injection in balances],
            },
            schema={"timestamp": pl.String, CONSUMPTION: pl.Float64, INJECTION: pl.Float64},
        ).with_columns(pl.col("timestamp").str.to_datetime(time_zone="UTC"))
        # a quarter-hour without an amount is unknown, not zero; one given twice, as where parts meet, is counted once
        frame = (
            frame.drop_nulls()
            .filter((pl.col("timestamp") >= start) & (pl.col("timestamp") < end))
            .unique(subset="timestamp", keep="first", maintain_order=True)
        )
        return Timeseries(frame=frame, metadata={"unit": Unit.KWH})

    @property
    def supported_resolutions(self) -> list[str]:
        return ["PT15M"]

    @property
    def extra_args(self) -> dict:
        if self.ean is not None:
            return {}
        return {"ean": Annotated[str, Field(Query(pattern=EAN_PATTERN, description="The EAN code of the connection."))]}
