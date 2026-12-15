"""The dispatch module: groups of assets with a strategy each, plus the loop's read/write endpoints.

The module is the planning half of dispatch plus the community API's window onto the running
loop: twins and decisions are read here, overrides are requested here and decided by the
dispatcher process. The store is the contract between the two - this module writes override
requests and reads twins, the dispatcher writes twins, leases and decisions.
"""

import asyncio
import datetime as dt
import json
import uuid
from collections.abc import AsyncGenerator
from typing import TYPE_CHECKING, Annotated, Literal

from cofy.store import DispatchStateLike, OverrideState, StoreSettings, create_engine, dispatch_state
from fastapi import Depends, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import Field

from cofy.api import Module, ModuleSettings, NotFoundError, ServiceUnavailableError

from .api import DecisionOut, OverrideOut, OverrideRequest, TwinOut, require_override_write
from .group import DispatchGroup, DispatchGroupSettings

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncEngine


class DispatchModuleSettings(ModuleSettings):
    type: Literal["dispatch"] = "dispatch"

    groups: list[DispatchGroupSettings] = Field(
        min_length=1,
        description="The groups of assets this module decides for, each by one strategy.",
    )


LIVE_POLL_INTERVAL = 1.0
"""How often, in seconds, the live stream re-reads the twins to see whether the snapshot changed."""

MAX_LIVE_STREAMS = 50
"""The most streams one module instance serves at once; past that a new one gets a 503, so a token holder
cannot park hundreds of full-table polls on the database."""


class DispatchModule(Module, settings=DispatchModuleSettings):
    type: str = "dispatch"
    live_poll_interval: float = LIVE_POLL_INTERVAL
    """The live stream's poll interval; a class attribute so tests can shorten it, not a setting."""
    type_description: str = (
        "Decides desired states for groups of assets from signal strategies: the planning half of dispatch, "
        "arbitrated through the safety layer stack down to each group's default. The dispatcher - the loop that "
        "commands devices - runs it and records its decisions; this module serves the loop's twins, overrides "
        "and decisions over the API."
    )

    def __init__(
        self,
        *,
        groups: list[DispatchGroup],
        store: StoreSettings | None = None,
        state: DispatchStateLike | None = None,
        **kwargs,
    ):
        names = [group.name for group in groups]
        duplicates = sorted({name for name in names if names.count(name) > 1})
        if duplicates:
            raise ValueError(f"Group name {duplicates[0]!r} is used more than once")
        # one asset, one commander: groups are arbitrated per group, so two groups commanding the same
        # asset could give it contradictory states with no defined winner
        seen: set[str] = set()
        for group in groups:
            for asset in group.assets:
                if asset.name in seen:
                    raise ValueError(
                        f"Asset {asset.name!r} is in more than one group ({group.name!r} and the earlier one); "
                        "an asset is commanded by one group only"
                    )
                seen.add(asset.name)
        self.groups = groups
        self._store_settings = store
        self._state: DispatchStateLike | None = state
        self._live_streams = 0
        self._engine: AsyncEngine | None = None
        super().__init__(**kwargs)

    @property
    def state(self) -> DispatchStateLike:
        """The store's dispatch state; only there once the module has started."""
        if self._state is None:
            raise NotFoundError("The dispatch module has not started, so its store is not open.")
        return self._state

    async def start(self) -> None:
        """Open the store this module's endpoints read and write; the dispatcher process is its other client."""
        if self._state is None:
            store = self._store_settings or StoreSettings.from_env()
            self._engine = create_engine(store)
            self._state = dispatch_state(self._engine, store.schema)

    async def stop(self) -> None:
        if self._engine is not None:
            await self._engine.dispose()
            self._engine = None
            self._state = None

    def init_routes(self):
        self.add_api_route("/twins", self.twins, methods=["GET"], response_model=list[TwinOut])
        self.add_api_route("/twins/{asset_id}", self.twin, methods=["GET"], response_model=TwinOut)
        self.add_api_route("/overrides", self.overrides, methods=["GET"], response_model=list[OverrideOut])
        self.add_api_route(
            "/overrides",
            self.request_override,
            methods=["POST"],
            status_code=201,
            response_model=OverrideOut,
            dependencies=[Depends(require_override_write)],
        )
        self.add_api_route(
            "/overrides/{override_id}",
            self.cancel_override,
            methods=["DELETE"],
            status_code=204,
            dependencies=[Depends(require_override_write)],
        )
        self.add_api_route("/decisions", self.decisions, methods=["GET"], response_model=list[DecisionOut])
        self.add_api_route("/live", self.live, methods=["GET"])

    # --- the loop's endpoints ------------------------------------------------------------------------------------

    async def twins(self) -> list[TwinOut]:
        """Every asset's twin: what it is asked for, what it reports, its lease and verdict."""
        return [TwinOut.from_record(twin) for twin in await self.state.twins.list()]

    async def twin(self, asset_id: str) -> TwinOut:
        """One asset's twin."""
        twin = await self.state.twins.get(asset_id)
        if twin is None:
            raise NotFoundError(f"No twin for asset {asset_id!r}")
        return TwinOut.from_record(twin)

    async def overrides(self, state: Annotated[OverrideState | None, Query()] = None) -> list[OverrideOut]:
        """The overrides, all of them or one state's (requested, active, rejected, cancelled)."""
        states = (state,) if state is not None else None
        return [OverrideOut.from_record(o) for o in await self.state.overrides.list(states=states)]

    async def request_override(self, request: Request, payload: OverrideRequest) -> OverrideOut:
        """Request an override: stored as *requested* and the dispatcher decides it (active or rejected, with a reason)."""
        now = dt.datetime.now(dt.UTC)
        info = getattr(request.state, "auth_info", None)
        subject = info.get("subject") if isinstance(info, dict) else None
        override = await self.state.overrides.request(
            id=uuid.uuid4().hex,
            scope=payload.scope.model_dump(mode="json"),
            layer=payload.resolved_layer(),
            target=payload.target,
            reason=payload.reason,
            requested_by=subject,
            end_at=payload.end_at,
            now=now,
        )
        return OverrideOut.from_record(override)

    async def cancel_override(self, override_id: str) -> None:
        """Cancel a requested or active override; nothing to cancel is a 404."""
        cancelled = await self.state.overrides.cancel(override_id, dt.datetime.now(dt.UTC))
        if cancelled is None:
            raise NotFoundError(f"No override {override_id!r} to cancel")
        return None

    async def decisions(
        self,
        since: Annotated[dt.datetime | None, Query()] = None,
        group: Annotated[str | None, Query()] = None,
        limit: Annotated[int, Query(le=10000)] = 1000,
    ) -> list[DecisionOut]:
        """The decisions the dispatcher recorded, newest last, optionally from one moment or one group."""
        records = await self.state.decisions.list(since=since, group=group, limit=limit)
        return [DecisionOut.from_record(d) for d in records]

    async def live(self, request: Request) -> StreamingResponse:
        """The twins as a stream of snapshots: one JSON array of {@link TwinOut} per line, sent on connect and
        whenever the list changes.

        NDJSON over a plain GET, so the bearer header rides along - an `EventSource` cannot send one - and the
        reader reconnects like any other fetch. The whole snapshot each time: at a few hundred assets a line is a
        few kilobytes, and replacing the list is the one thing a reader cannot get wrong.

        Each stream polls the twins once a second, so their number is capped ({@link MAX_LIVE_STREAMS}) and each
        checks the connection before polling again: a client that vanished without the server noticing yet must
        not keep a poll loop alive on a quiet fleet.
        """
        state = self.state  # before the response, so an unstarted module answers a clean 404, not a dead stream
        if self._live_streams >= MAX_LIVE_STREAMS:
            raise ServiceUnavailableError(f"Already serving {MAX_LIVE_STREAMS} live streams; try again shortly")
        self._live_streams += 1

        async def snapshots() -> AsyncGenerator[str]:
            try:
                last: str | None = None
                while not await request.is_disconnected():
                    snapshot = json.dumps(
                        [TwinOut.from_record(twin).model_dump(mode="json") for twin in await state.twins.list()],
                        separators=(",", ":"),
                    )
                    if snapshot != last:
                        last = snapshot
                        yield snapshot + "\n"
                    await asyncio.sleep(self.live_poll_interval)
            finally:
                self._live_streams -= 1

        return StreamingResponse(
            snapshots(),
            media_type="application/x-ndjson",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
