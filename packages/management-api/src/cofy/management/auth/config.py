from __future__ import annotations

import datetime as dt

from cofy.modules.timeseries.model import ISOTimedelta
from pydantic import BaseModel, Field, SecretStr


class OidcConfig(BaseModel):
    """How the management API knows who calls it: the OpenID Connect provider whose access tokens it takes.

    Browsers log in at the provider themselves (PKCE) and send the access token as a bearer; only the client it
    was issued to says the token is COFY's.
    """

    issuer: str = Field(description="The identity provider's issuer URL, where its discovery document lives.")
    client_id: str = Field(
        "cofy-console", description="The public client whose access tokens are taken, by the `client_id` claim."
    )


def metadata_url(issuer: str) -> str:
    """Where *issuer*'s discovery document lives."""
    return f"{issuer.rstrip('/')}/.well-known/openid-configuration"


class CommunityTokensConfig(BaseModel):
    """The short-lived tokens the management API issues for one community, and the key it signs them with."""

    key: SecretStr | None = Field(
        None,
        description="The key tokens are signed with, hexadecimal, shared with the runner that serves the communities' "
        "APIs. Without it, no tokens are issued.",
    )
    # Capped, since expiry is the only revocation: a config mistake must not mint long-lived tokens.
    ttl: ISOTimedelta = Field(
        dt.timedelta(minutes=5),
        le=dt.timedelta(hours=1),
        description="How long an issued token works; at most an hour.",
    )
