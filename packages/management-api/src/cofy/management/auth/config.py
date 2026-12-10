from __future__ import annotations

from pydantic import BaseModel, Field


class OidcConfig(BaseModel):
    """How the management API knows who calls it: the OpenID Connect provider whose access tokens it takes.

    There is no login flow here anymore - browsers log in at the provider themselves (PKCE) and send the access
    token as a bearer; only the client it was issued to says the token is COFY's.
    """

    issuer: str = Field(description="The identity provider's issuer URL, where its discovery document lives.")
    client_id: str = Field(
        "cofy-console", description="The public client whose access tokens are taken, by the `client_id` claim."
    )


def metadata_url(issuer: str) -> str:
    """Where *issuer*'s discovery document lives."""
    return f"{issuer.rstrip('/')}/.well-known/openid-configuration"
