from __future__ import annotations

import datetime as dt

from cofy.modules.timeseries.model import ISOTimedelta
from pydantic import BaseModel, Field, SecretStr


class OidcConfig(BaseModel):
    """How the management API logs people in: the OpenID Connect provider it trusts, and the session it keeps."""

    issuer: str = Field(description="The identity provider's issuer URL, where its discovery document lives.")
    client_id: str = Field(description="This application's client id at the identity provider.")
    client_secret: SecretStr = Field(description="This application's client secret at the identity provider.")
    scopes: str = Field("openid profile email", description="The scopes asked for at login.")
    session_secret: SecretStr = Field(description="The key session cookies are signed with.")
    session_lifetime: ISOTimedelta = Field(dt.timedelta(hours=8), description="How long a login lasts.")
    secure_cookies: bool = Field(True, description="Whether the session cookie is only sent over HTTPS.")
    host_clients: list[str] = Field(
        [],
        description="The client ids of apps embedding the console whose access tokens, from this identity provider, "
        "log in whoever they were issued to.",
    )
    host_issuers: list[str] = Field(
        [],
        description="More identity providers whose access tokens, issued to those apps, are taken too. They must share "
        "this provider's users: a subject there is the same person here.",
    )

    @property
    def server_metadata_url(self) -> str:
        return metadata_url(self.issuer)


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
