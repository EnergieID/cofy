"""Short-lived tokens a logged-in person asks for one community, which that community's API accepts beside its own
API keys.

The management API signs them; it never verifies one, so it holds only the key. Whoever is logged in - by session or
by a host's token - mints one for a community they have a role in, and acts on the community's API as themselves,
carrying that role.
"""

from __future__ import annotations

import datetime as dt
from typing import Annotated, cast

from cofy.api import community_token_key_from_env, issue_community_token
from fastapi import Depends, Path
from pydantic import BaseModel, Field

from ..auth.access import Role
from ..auth.config import CommunityTokensConfig
from ..auth.user import Principal, User, current_principal
from ..errors import CommunityTokensNotConfiguredError, ForbiddenError
from ..persitance.communities import CommunitiesPersistence
from ..policies.policy import Policy, PolicyRouter


class CommunityTokenPolicy(Policy):
    """Minting a token for a community: for people with a role in it, never for clients."""

    def mint(self) -> bool:
        return isinstance(self.user, User) and self.slug in self.user.communities()


class IssuedToken(BaseModel):
    """A community token, with the moment it stops working."""

    token: str = Field(description="The token, sent as `Authorization: Bearer` to the community's API.")
    expires_at: dt.datetime = Field(description="When it stops working; ask for a new one after that.")


class CommunityTokensRouter:
    def __init__(self, config: CommunityTokensConfig, communities: CommunitiesPersistence):
        self.key = config.key.get_secret_value() if config.key is not None else None
        if self.key is not None:
            # Checked here too, so a deployment starts only with a key its community APIs accept.
            community_token_key_from_env(self.key)
        self.ttl = config.ttl
        self.communities = communities
        self.router = PolicyRouter(
            subject=None, policy=CommunityTokenPolicy, prefix="/management/communities", tags=["Community tokens"]
        )
        self.router.add_api_route("/{slug}/token", self.mint, methods=["POST"], rule=CommunityTokenPolicy.mint)

    def mint(
        self,
        slug: Annotated[str, Path(description="Community slug")],
        principal: Annotated[Principal, Depends(current_principal)],
    ) -> IssuedToken:
        """A token for the community, carrying the role the person asking has there.

        The policy lets a system admin through without a grant; here the grant is required after all, so a system
        admin who is not part of the community gets no token for it.
        """
        key = self.key
        if key is None:
            raise CommunityTokensNotConfiguredError(
                "This COFY deployment does not issue community tokens: no signing key is configured"
            )
        self.communities.get(slug)
        user = cast(User, principal)
        role = user.role_in(slug)
        if role is None:
            raise ForbiddenError("You are not allowed to do this")
        return self._issue(key, slug, role, user)

    def _issue(self, key: str, slug: str, role: Role, user: User) -> IssuedToken:
        issued_at = dt.datetime.now(dt.UTC)
        token = issue_community_token(
            key=key,
            slug=slug,
            role=role.value,
            sub=user.identity.subject,
            email=user.identity.email,
            name=user.identity.name,
            ttl=self.ttl,
            now=issued_at,
        )
        return IssuedToken(token=token, expires_at=issued_at + self.ttl)
