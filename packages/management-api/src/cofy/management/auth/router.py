"""Who is asking: the only login-adjacent endpoint left, as browsers log in at the identity provider themselves
and send the access token as a bearer."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from pydantic import BaseModel, Field

from ..persitance.communities import CommunitiesPersistence
from ..policies.policy import PUBLIC, Policy, PolicyRouter
from .access import Permission
from .config import OidcConfig
from .user import Client, Principal, User, current_principal


class CommunityPermissions(BaseModel):
    """What the person logged in may do in one community, or outside any one community."""

    slug: str | None = Field(description="The community, or `null` for what lies outside any one community.")
    permissions: list[Permission]


class Me(BaseModel):
    """Who is asking: the person whose token the request carries, or a client."""

    email: str | None
    name: str | None = Field(description="The person's name, or the client's.")
    system_admin: bool
    permissions: list[CommunityPermissions] = Field(
        description="What they may do, outside any one community and in each community they may do anything in."
    )


class OidcProvider(BaseModel):
    """Where browsers log in, for the console to start its PKCE login there: both values are public."""

    oidc_authority: str = Field(description="The identity provider's issuer URL.")
    oidc_client_id: str = Field(description="The public client the console logs in as.")


class AuthRouter:
    def __init__(self, config: OidcConfig, communities: CommunitiesPersistence):
        self._config = config
        self.communities = communities
        self.router = PolicyRouter(subject=None, prefix="/auth", tags=["Authentication"])
        self.router.add_api_route("/config", self.config, methods=["GET"], rule=PUBLIC, name="auth_config")
        self.router.add_api_route("/me", self.me, methods=["GET"], rule=Policy.authenticated, name="auth_me")

    def config(self) -> OidcProvider:
        return OidcProvider(oidc_authority=self._config.issuer, oidc_client_id=self._config.client_id)

    def me(self, user: Annotated[Principal, Depends(current_principal)]) -> Me:
        slugs: list[str | None] = [None, *(slug for slug, _ in self.communities.all())]
        permissions = [(slug, user.permissions(slug)) for slug in slugs]
        if isinstance(user, User):
            email, name = user.identity.email, user.identity.name
        else:
            email, name = None, user.name if isinstance(user, Client) else None
        return Me(
            email=email,
            name=name,
            system_admin=user.system_admin,
            permissions=[
                CommunityPermissions(
                    slug=slug,
                    # In a stable order, for a client and a test alike.
                    permissions=[permission for permission in Permission.all() if permission in granted],
                )
                for slug, granted in permissions
                if granted
            ],
        )
