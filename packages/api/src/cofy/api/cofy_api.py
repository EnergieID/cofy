from collections.abc import AsyncGenerator, Sequence
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any, ClassVar, Literal

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import ConfigDict, model_validator
from starlette.middleware.cors import CORSMiddleware

from .asset import AssetSettings
from .docs_router import DocsRouter
from .errors import EXCEPTION_HANDLERS
from .from_settings_mixin import BaseSettingsModel, FromSettingsMixin
from .integration import Integration, IntegrationSettings
from .module import Module, ModuleSettings
from .references import check_references, resolving
from .resource import ResourceSettings
from .token_auth import Auth, AuthSettings, RedactQueryToken
from .version import get_installed_version

if TYPE_CHECKING:
    # Published at runtime by finalize(); the base class is the static stand-in.
    AnyModuleSettings = ModuleSettings
    AnyAuthSettings = AuthSettings
    AnyResourceSettings = ResourceSettings
    AnyIntegrationSettings = IntegrationSettings
    AnyAssetSettings = AssetSettings

DEFAULT_ARGS: dict[str, Any] = {
    "title": "COFY API",
    "version": get_installed_version(),
    "description": "Modular cloud API for energy data",
    "docs_url": None,
    "redoc_url": None,
    "openapi_url": None,
}


class CofyAPISettings(BaseSettingsModel):
    # A configuration holds its integrations' secrets, which a validation error would otherwise quote.
    model_config = ConfigDict(hide_input_in_errors=True)

    type: Literal["cofy_api"] = "cofy_api"
    title: str = DEFAULT_ARGS["title"]
    description: str = DEFAULT_ARGS["description"]
    revision: int | None = None
    modules: "list[AnyModuleSettings]" = []
    auth: "AnyAuthSettings | None" = None
    integrations: "list[AnyIntegrationSettings]" = []
    assets: "list[AnyAssetSettings]" = []
    resources: "list[AnyResourceSettings]" = []

    # Integrations, assets and resources are only built when referenced, see convert().
    _not_converted: ClassVar[frozenset[str]] = frozenset({"type", "integrations", "assets", "resources"})

    @model_validator(mode="after")
    def _check_references(self):
        check_references(self.resources, self.integrations, self.assets, self.modules, self.auth)
        return self

    def convert(self, **overrides: Any) -> Any:
        with resolving(self.resources, self.integrations, self.assets) as resolver:
            app = super().convert(**overrides)
        # Adopt what the build resolved, so the app's lifespan starts and stops the integrations its
        # modules' sources actually share. Integrations nothing references were never built.
        app.register_integrations(resolver.resolved_integrations)
        return app


class CofyAPI(FastAPI, FromSettingsMixin, settings=CofyAPISettings):
    def __init__(
        self,
        *,
        auth: Auth | None = None,
        revision: int | None = None,
        modules: list[Module] | None = None,
        cors_origins: Sequence[str] | None = None,
        **kwargs,
    ):
        if auth is not None:
            if "dependencies" in kwargs:
                kwargs["dependencies"].append(Depends(auth.verify))
            else:
                kwargs["dependencies"] = [Depends(auth.verify)]
        if revision is not None:
            # As semver build metadata, so the version changes with both the software and the configuration.
            kwargs["version"] = f"{kwargs.get('version', DEFAULT_ARGS['version'])}+{revision}"
        # Problem documents for every failure, unless the caller handles an exception class its own way.
        kwargs["exception_handlers"] = EXCEPTION_HANDLERS | kwargs.get("exception_handlers", {})
        kwargs.setdefault("lifespan", self._lifespan)
        super().__init__(**(DEFAULT_ARGS | kwargs))
        self.revision = revision
        self.add_middleware(RedactQueryToken)
        # Any website holding a token may call the API from a browser. Tokens travel in the Authorization
        # header or a query parameter, never in cookies, so a wildcard origin exposes no credentials. A
        # deployment may instead name the hosts its console is embedded in - `CofyAPI.create(...,
        # cors_origins=...)`, e.g. the runner's COFY_RUNNER_CORS_ORIGINS - which is then all a browser on
        # another origin may do.
        self.add_middleware(
            CORSMiddleware,
            allow_origins=list(cors_origins) if cors_origins is not None else ["*"],
            allow_methods=["*"],
            allow_headers=["*"],
        )
        self._modules: list[Module] = []
        self._integrations: list[Integration] = []
        self._started = False
        self.include_router(DocsRouter(self.openapi))
        self.add_route("/health", self.health_check, methods=["GET"])

        if modules is not None:
            for module in modules:
                self.register_module(module)

    def register_integrations(self, integrations: list[Integration]) -> None:
        """Adopt the integrations this configuration's sources resolve to, for the lifespan to start and stop, and
        mount the routes those that receive data offer, under `/ingest/<name>`."""
        self._integrations = integrations
        for integration in integrations:
            if (routes := integration.routes()) is not None:
                self.mount(f"/ingest/{integration.name}", routes)

    async def start(self) -> None:
        """Open what the API holds: its integrations, then its modules.

        The runner calls this when it swaps a community in; served standalone, the ASGI lifespan does. Runs once.
        """
        if self._started:
            return
        self._started = True
        for integration in self._integrations:
            await integration.start()
        for module in self._modules:
            await module.start()

    async def stop(self) -> None:
        """Release what start() opened, modules first, in reverse; safe to run when it never started."""
        if not self._started:
            return
        self._started = False
        for module in reversed(self._modules):
            await module.stop()
        for integration in reversed(self._integrations):
            await integration.stop()

    @asynccontextmanager
    async def _lifespan(self, app: FastAPI) -> AsyncGenerator[None]:
        await self.start()
        try:
            yield
        finally:
            await self.stop()

    def openapi(self, request: Request | None = None) -> dict[str, Any]:
        """The schema, with the path *request* was served under as its first server, as it may be mounted in another."""
        self.openapi_tags = self.tags_metadata
        schema = super().openapi()
        root_path = request.scope.get("root_path", "").rstrip("/") if request else ""
        if root_path and root_path not in {server.get("url") for server in schema.get("servers", [])}:
            # A copy, as FastAPI keeps the schema to hand out again.
            schema = {**schema, "servers": [{"url": root_path}, *schema.get("servers", [])]}
        return schema

    def register_module(self, module: Module):
        self._modules.append(module)
        self.include_router(module)

    def health_check(self, request: Request) -> JSONResponse:
        return JSONResponse({"status": "ok", "revision": self.revision})

    @property
    def tags_metadata(self) -> list[dict[str, Any]]:
        return [module.tag for module in self._modules]

    @property
    def modules(self) -> tuple[Module, ...]:
        return tuple(self._modules)

    @property
    def integrations(self) -> tuple[Integration, ...]:
        """The integrations this configuration's sources resolve to, each once however many references share it."""
        return tuple(self._integrations)
