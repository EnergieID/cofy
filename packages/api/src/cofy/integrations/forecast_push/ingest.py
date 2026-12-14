"""The ingest route: what a pusher posts, and what a bad push gets back.

The route is its own app, mounted at `/ingest/<name>` by the API, because a mounted app does not run the API's auth:
this one admits a pusher holding the integration's ingest key, and nothing else. TLS is assumed to end upstream, so
the key crosses the network encrypted.
"""

import datetime as dt
import hmac
import time
from collections import deque
from typing import TYPE_CHECKING, Self

from cofy.store import JsonValue, SeriesRow
from fastapi import Depends, FastAPI, HTTPException, Request
from isodate import strftime
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from cofy.api import NotAuthenticatedError
from cofy.api.errors import EXCEPTION_HANDLERS
from cofy.api.secret import NAME_PATTERN
from cofy.modules.timeseries import ISOTimedelta

if TYPE_CHECKING:
    from .integration import ForecastPushIntegration

ISSUED_AT_PAST_LIMIT = dt.timedelta(days=7)
"""How far in the past a record's `issued_at` may be: a forecast issued longer ago is never pushed now. Backfilling
older history is a deliberate relaxation of this constant, not a shape the route takes."""

ISSUED_AT_FUTURE_LIMIT = dt.timedelta(days=1)
"""How far in the future a record's `issued_at` may be: a guard against clock errors, not a feature."""

MAX_PUSHES_PER_MINUTE = 60
"""The most pushes an ingest route takes per minute; each push may hold any number of records."""

MAX_FAILED_AUTH_PER_MINUTE = 10
"""The most failed authentications a minute may bring. Garbage stays throttled, but cannot starve the real pusher's
budget: an unauthenticated flood that counted against the push limit would silence the legitimate signal for free."""

QUANTILES = ("p10", "p50", "p90")


class PushedRecord(BaseModel):
    """One interval of a pushed forecast, as the architecture's signal shape names it.

    The `value` is the forecast itself; the quantiles say how sure it is. A record may carry quantiles and no
    `value`, in which case `p50` is read as the value. Unknown fields are refused.
    """

    model_config = ConfigDict(extra="forbid")

    source: str = Field(
        pattern=NAME_PATTERN,
        description="The name of the pushed series, as the `pushed_forecast` source reading it is configured.",
    )
    issued_at: dt.datetime = Field(description="When this forecast was issued: the moment the values became known.")
    start: dt.datetime = Field(description="The start of the interval the values are for, in UTC.")
    duration: ISOTimedelta = Field(description="The length of the interval, such as PT15M.")
    unit: str = Field(min_length=1, description="The unit of the value and quantiles, such as EUR/MWh.")
    value: float | None = Field(None, allow_inf_nan=False, description="The forecast itself.")
    p10: float | None = Field(None, allow_inf_nan=False, description="The 10th percentile, when pushed.")
    p50: float | None = Field(None, allow_inf_nan=False, description="The 50th percentile, when pushed.")
    p90: float | None = Field(None, allow_inf_nan=False, description="The 90th percentile, when pushed.")

    @field_validator("issued_at", "start")
    @classmethod
    def _assume_utc(cls, value: dt.datetime) -> dt.datetime:
        return value.replace(tzinfo=dt.UTC) if value.tzinfo is None else value

    @field_validator("issued_at")
    @classmethod
    def _recently_issued(cls, value: dt.datetime) -> dt.datetime:
        now = dt.datetime.now(dt.UTC)
        if value < now - ISSUED_AT_PAST_LIMIT:
            raise ValueError(f"A record's issued_at may be at most {ISSUED_AT_PAST_LIMIT.days} days in the past")
        if value > now + ISSUED_AT_FUTURE_LIMIT:
            raise ValueError("A record's issued_at may be at most one day in the future")
        return value

    @model_validator(mode="after")
    def _carries_a_value(self) -> Self:
        if self.value is None and self.p50 is None:
            raise ValueError("A record carries a value, or a p50 to read as one")
        if self.duration <= dt.timedelta(0):
            raise ValueError("A record's duration must be positive")
        # The store partitions series by month, so an extreme start cannot be stored; and a record forecasting a
        # year away from the moment it was issued is not a push this route means to take.
        if not dt.timedelta(days=-366) <= self.start - self.issued_at <= dt.timedelta(days=366):
            raise ValueError("A record's start must be within a year of its issued_at")
        return self


class _RateLimiter:
    """A sliding window of the pushes this route has taken, failed ones included."""

    def __init__(self, limit: int = MAX_PUSHES_PER_MINUTE, window: dt.timedelta = dt.timedelta(minutes=1)):
        self._limit = limit
        self._window = window.total_seconds()
        self._seen: deque[float] = deque()

    def admit(self) -> None:
        now = time.monotonic()
        while self._seen and self._seen[0] <= now - self._window:
            self._seen.popleft()
        if len(self._seen) >= self._limit:
            retry_after = max(1, round(self._seen[0] + self._window - now))
            raise HTTPException(429, "Too many pushes; slow down.", headers={"Retry-After": str(retry_after)})
        self._seen.append(now)


def ingest_app(integration: "ForecastPushIntegration") -> FastAPI:
    """The ingest route for *integration*, mounted at `/ingest/<name>`.

    A push is a record, or a list of them, stored as it came: one row per record under the series its `source` names.
    Re-pushing a timestamp with the same issue time replaces what was stored; with a later one it becomes the newest
    known value for that timestamp.
    """
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, exception_handlers=EXCEPTION_HANDLERS)
    pushes = _RateLimiter(limit=MAX_PUSHES_PER_MINUTE)
    failed_auth = _RateLimiter(limit=MAX_FAILED_AUTH_PER_MINUTE)

    async def authenticate(request: Request) -> None:
        authorization = request.headers.get("Authorization", "")
        if authorization[:7].lower() != "bearer ":
            raise NotAuthenticatedError("The ingest route takes the ingest key as a bearer token.")
        if not hmac.compare_digest(authorization[7:].encode(), integration.ingest_key.encode()):
            raise NotAuthenticatedError("Invalid ingest key.")

    async def admit(request: Request) -> None:
        try:
            await authenticate(request)
        except NotAuthenticatedError:
            # A failure costs its own budget, so brute force is throttled but cannot spend the pushers' budget
            failed_auth.admit()
            raise
        pushes.admit()

    async def ingest(records: PushedRecord | list[PushedRecord]) -> dict[str, int]:
        by_series: dict[str, list[SeriesRow]] = {}
        for record in records if isinstance(records, list) else [records]:
            row = SeriesRow(timestamp=record.start, issued_at=record.issued_at, columns=_columns(record))
            by_series.setdefault(record.source, []).append(row)
        stored = 0
        for series, rows in by_series.items():
            await integration.repository.save(integration.series_id(series), rows)
            stored += len(rows)
        return {"stored": stored}

    app.add_api_route("/", ingest, methods=["POST"], status_code=202, dependencies=[Depends(admit)])
    return app


def _columns(record: PushedRecord) -> dict[str, JsonValue]:
    columns: dict[str, JsonValue] = {"unit": record.unit, "duration": strftime(record.duration, "P%P")}
    if record.value is not None:
        columns["value"] = record.value
    for name in QUANTILES:
        if (quantile := getattr(record, name)) is not None:
            columns[name] = quantile
    return columns
