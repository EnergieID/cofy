"""Short-lived tokens a logged-in person asks for one community, which that community's API accepts beside its own
API keys.

The management API signs them; it never verifies one, so it holds only the key. Whoever is logged in - by session or
by a host's token - mints one for a community they have a role in. A token's power at the community's API is that of
one of its own API keys, whichever role it carries, so only the roles that may hold that power are minted for.
"""

from __future__ import annotations

import datetime as dt
from typing import Annotated, cast

from cofy.api import community_token_key_from_env, issue_community_token
from fastapi import Depends, Path
from pydantic import BaseModel, Field

from ..auth.access import CLIENT_ROLES, Role
from ..auth.config import CommunityTokensConfig
from ..auth.user import Principal, User, current_principal
from ..errors import CommunityTokensNotConfiguredError, ForbiddenError
from ..persitance.communities import CommunitiesPersistence
from ..policies.policy import Policy, PolicyRouter

MINTED_ROLES = frozenset(Role) - CLIENT_ROLES - {Role.operator, Role.installer}
"""The roles a token may carry: the community API does not enforce the role yet, so only the roles whose bearers
hold full community-API power anyway are minted for. Widen it when the community API enforces the role."""


class CommunityTokenPolicy(Policy):
    """Minting a token for a community: for people with a mintable role in it, never for clients."""

    def mint(self) -> bool:
        return (
            isinstance(self.user, User)
            and self.slug in self.user.communities()
            and self.user.role_in(self.slug) in MINTED_ROLES
        )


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
        """A token for the community, carrying the role you have there; a system admin needs a grant here too."""
        key = self.key
        if key is None:
            raise CommunityTokensNotConfiguredError(
                "This COFY deployment does not issue community tokens: no signing key is configured"
            )
        self.communities.get(slug)
        user = cast(User, principal)
        role = user.role_in(slug)
        if role is None:
            # A system admin without a grant in the community passes the policy; minting still wants the grant.
            raise ForbiddenError("You are not allowed to do this")
        return self._issue(key, slug, role, user)

    def _issue(self, key: str, slug: str, role: Role, user: User) -> IssuedToken:
        issued_at = dt.datetime.now(dt.UTC)
        token = issue_community_token(
            key=key,
            slug=slug,
            role=role.value,
            sub=user.identity.subject,
            ttl=self.ttl,
            now=issued_at,
        )
        return IssuedToken(token=token, expires_at=issued_at + self.ttl)
