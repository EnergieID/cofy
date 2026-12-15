"""Serves a directory of community settings, each as the COFY API it describes, rebuilt whenever its settings change."""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
from collections.abc import AsyncGenerator, Sequence
from contextlib import asynccontextmanager, suppress
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

import yaml
from cofy.api import COMMUNITY_TOKEN_KEY, COMMUNITY_TOKEN_SLUG, DECRYPTION_KEY, CofyAPI
from opentelemetry import trace
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Mount
from starlette.types import Receive, Scope, Send

logger = logging.getLogger(__name__)

_serving: ContextVar[str | None] = ContextVar("serving", default=None)
"""The slug of the community whose request is being served."""


def log_communities() -> None:
    """Has every record say which community's request it was logged for, as its `context`: ` [<slug>]`, or empty;
    and in which trace, as its `trace`: ` trace_id=<id>`, or empty."""
    factory = logging.getLogRecordFactory()

    def record(*args, **kwargs) -> logging.LogRecord:
        record = factory(*args, **kwargs)
        slug = _serving.get()
        record.context = f" [{slug}]" if slug else ""
        span = trace.get_current_span().get_span_context()
        record.trace = f" trace_id={trace.format_trace_id(span.trace_id)}" if span.is_valid else ""
        return record

    logging.setLogRecordFactory(record)


Signature = tuple[int, int, int]
"""What tells one version of a settings file from the next: its inode, modification time and size."""


@dataclass
class Community:
    """A community as the runner has it, and what serving it holds open."""

    app: CofyAPI | None
    """The API it serves, or `None` when its settings have never built."""
    signature: Signature
    """The version of the settings file last built, or tried to."""
    inflight: int = 0
    """The requests this community is serving right now; a replaced app stops only when this is back to zero."""
    closed: bool = False
    """Whether this community was replaced or dropped, so its app should stop once drained."""


class CommunityRunner(Starlette):
    """Every community in *directory*, each `<slug>.yaml` served under `/<slug>/`.

    The directory is checked every *poll_interval*, and a community whose file changed is rebuilt and swapped in; one
    that fails to build keeps serving what it served before. *communities* limits which slugs are served, so several
    runners can share one directory. *decryption_key* is the private key the communities' encrypted secrets are
    decrypted with; without it, only their plain ones can be used. *community_token_key* is the key the management
    API signs its short-lived community tokens with; with it, every community served also takes those tokens, beside
    its own API keys. *cors_origins* are the browser origins the community APIs answer; every origin when `None`,
    which is safe because requests carry a bearer token and no cookie.
    """

    def __init__(
        self,
        directory: Path,
        communities: frozenset[str] | None = None,
        poll_interval: dt.timedelta = dt.timedelta(seconds=2),
        decryption_key: str | None = None,
        community_token_key: str | None = None,
        cors_origins: Sequence[str] | None = None,
    ):
        self.directory = directory
        self.communities = communities
        self.poll_interval = poll_interval
        self.decryption_key = decryption_key
        self.community_token_key = community_token_key
        self.cors_origins = cors_origins
        self._served: dict[str, Community] = {}
        super().__init__(
            routes=[Mount("/{slug}", app=self.dispatch)],
            lifespan=self._lifespan,
        )

    def community(self, slug: str) -> Community | None:
        return self._served.get(slug)

    async def refresh(self) -> None:
        """Build every community whose settings changed since they were last built, and drop those that are gone."""
        found = {
            path.stem: path
            for path in sorted(self.directory.glob("*.yaml"))
            if self.communities is None or path.stem in self.communities
        }

        for slug in self._served.keys() - found.keys():
            await self._retire(self._served.pop(slug))
            logger.info("Community %r is no longer served", slug, extra={"community": slug})

        for slug, path in found.items():
            try:
                stat = path.stat()
            except FileNotFoundError:
                continue  # deleted since it was listed; the next refresh drops it
            signature = (stat.st_ino, stat.st_mtime_ns, stat.st_size)
            previous = self._served.get(slug)
            if previous is None or previous.signature != signature:
                # In a thread, as building one may read files or wait on the network, which mustn't hold up requests.
                built = await asyncio.to_thread(self._build, slug, path, signature, previous)
                if previous is not None and built.app is previous.app:
                    # A failed build keeps serving the previous app: keep its record, so its inflight
                    # accounting stays whole; only the file version this app was built for moves.
                    built = previous
                    built.signature = signature
                elif built.app is not None:
                    try:
                        await built.app.start()
                    except Exception:
                        # As with a failed build: this community keeps serving what it served before.
                        logger.exception(
                            "Community %r failed to start; keeps what it served", slug, extra={"community": slug}
                        )
                        with suppress(Exception):
                            await built.app.stop()
                        if previous is None:
                            built = Community(app=None, signature=signature)
                        else:
                            built = previous
                            built.signature = signature
                self._served[slug] = built
                if previous is not None and previous.app is not None and previous.app is not built.app:
                    await self._retire(previous)

    async def _retire(self, community: Community) -> None:
        """Stop a replaced or dropped community's app, once the requests it is still serving are done."""
        if community.app is None or community.closed:
            return
        community.closed = True
        await self._stop_when_drained(community)

    async def _stop_when_drained(self, community: Community) -> None:
        """Stop a community's app once nothing is served on it, keeping a failing stop from breaking the caller."""
        if community.app is None or community.inflight > 0:
            return
        try:
            await community.app.stop()
        except Exception:
            logger.exception("Stopping a retired community's app failed")

    def _build(self, slug: str, path: Path, signature: Signature, previous: Community | None) -> Community:
        try:
            settings = yaml.safe_load(path.read_text(encoding="utf-8"))
            if not isinstance(settings, dict):
                raise ValueError(f"{path.name} must be a YAML mapping")
            context = {DECRYPTION_KEY: self.decryption_key}
            if self.community_token_key is not None:
                context[COMMUNITY_TOKEN_KEY] = self.community_token_key
                context[COMMUNITY_TOKEN_SLUG] = slug
            app = CofyAPI.create(settings, context=context, cors_origins=self.cors_origins)
        except Exception:
            logger.exception("Community %r failed to build from %s", slug, path.name, extra={"community": slug})
            return Community(app=previous.app if previous else None, signature=signature)

        logger.info("Community %r runs revision %s", slug, app.revision, extra={"community": slug})
        return Community(app=app, signature=signature)

    async def dispatch(self, scope: Scope, receive: Receive, send: Send) -> None:
        slug = scope["path_params"]["slug"]
        community = self._served.get(slug)
        if community is None:
            response = JSONResponse({"detail": "Not Found"}, status_code=404)
        elif community.app is None:
            response = JSONResponse({"detail": "Service Unavailable"}, status_code=503)
        else:
            community.inflight += 1
            serving = _serving.set(slug)
            try:
                await community.app(scope, receive, send)
            finally:
                _serving.reset(serving)
                community.inflight -= 1
                if community.closed:
                    # This community was replaced mid-request; its app waits for the last one it held.
                    await self._stop_when_drained(community)
            return
        await response(scope, receive, send)

    @asynccontextmanager
    async def _lifespan(self, app: Starlette) -> AsyncGenerator[None]:
        await self.refresh()
        polling = asyncio.create_task(self._poll())
        try:
            yield
        finally:
            polling.cancel()
            with suppress(asyncio.CancelledError):
                await polling
            for community in list(self._served.values()):
                await self._retire(community)

    async def _poll(self) -> None:
        while True:
            await asyncio.sleep(self.poll_interval.total_seconds())
            try:
                await self.refresh()
            except Exception:
                logger.exception("Checking %s for changed settings failed", self.directory)
