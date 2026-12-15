import hashlib
import secrets
import string
import zlib
from abc import ABC, abstractmethod
from datetime import UTC, datetime
from typing import Any, Literal, Self
from urllib.parse import parse_qsl, urlencode

from fastapi import Depends, Request
from fastapi.security import APIKeyHeader, APIKeyQuery
from opentelemetry import trace
from pydantic import BaseModel, Field, PrivateAttr, ValidationInfo, model_validator
from starlette.types import ASGIApp, Receive, Scope, Send

from .community_tokens import COMMUNITY_TOKEN_KEY, COMMUNITY_TOKEN_SLUG, PREFIX, CommunityTokens
from .errors import NotAuthenticatedError
from .from_settings_mixin import BaseSettingsModel, FromSettingsMixin, _resolve
from .secret import NAME_PATTERN, SecretValue

KEY_PREFIX = "cofy_"
QUERY_PARAMETER = "token"
"""The query parameter a client may pass its key in, instead of the Authorization header."""
HASH_PATTERN = r"^sha256:[0-9a-f]{64}$"
_BASE62 = string.digits + string.ascii_letters


def _base62(number: int, length: int) -> str:
    digits = ""
    while number:
        number, digit = divmod(number, 62)
        digits = _BASE62[digit] + digits
    return digits.rjust(length, "0")


def generate_key() -> str:
    """A new random API key: `cofy_`, 32 random base62 characters and a 6 character CRC32 checksum of those."""
    random = "".join(secrets.choice(_BASE62) for _ in range(32))
    return f"{KEY_PREFIX}{random}{_base62(zlib.crc32(random.encode()), 6)}"


def hash_key(key: str) -> str:
    """The hash an API key is stored as."""
    return f"sha256:{hashlib.sha256(key.encode()).hexdigest()}"


class AuthSettings(BaseSettingsModel):
    type: Literal["auth"] = "auth"


class Auth(FromSettingsMixin, ABC, settings=AuthSettings, abstract=True):
    @abstractmethod
    def verify(self, request: Request, *args, **kwargs):
        """Verify the request."""


class TokenInfo(BaseModel):
    """An API token, given as its key, its hash, or both - in which case the hash is the one used."""

    name: str = Field(description="The machine name of the token.", pattern=NAME_PATTERN)
    description: str | None = Field(None, description="A short description of the token, e.g. who uses it.")
    expires: datetime | None = Field(None, description="When the token stops being accepted.")
    hash: str | None = Field(None, description="The hash of the key, see `hash_key`.", pattern=HASH_PATTERN)
    key: SecretValue | None = Field(None, description="The key itself.", min_length=1)

    @model_validator(mode="after")
    def _check_key_or_hash(self) -> Self:
        if self.hash is None and self.key is None:
            raise ValueError(f"Token {self.name!r} needs a hash or a key")
        return self

    def digest(self) -> str:
        """The hash of this token's key."""
        if self.hash is not None:
            return self.hash
        assert self.key is not None
        return hash_key(self.key.get_secret_value())

    def is_expired(self) -> bool:
        if self.expires:
            if self.expires.tzinfo is None:
                self.expires = self.expires.replace(tzinfo=UTC)

            return datetime.now(UTC) > self.expires
        return False


class TokenAuthSettings(AuthSettings):
    type: Literal["token"] = "token"
    tokens: list[TokenInfo] = []

    # From the validation context, so the deployment's community-tokens key and this community's slug never become
    # part of the settings; with a key, the API takes the management API's short-lived community tokens too.
    _community_tokens: CommunityTokens | None = PrivateAttr(default=None)

    @model_validator(mode="after")
    def _check_unique(self) -> Self:
        names = [token.name for token in self.tokens]
        if len(set(names)) != len(names):
            raise ValueError("Token names must be unique")
        digests = [token.digest() for token in self.tokens]
        if len(set(digests)) != len(digests):
            raise ValueError("Token keys must be unique")
        return self

    @model_validator(mode="after")
    def _capture_community_tokens(self, info: ValidationInfo) -> Self:
        key = (info.context or {}).get(COMMUNITY_TOKEN_KEY)
        slug = (info.context or {}).get(COMMUNITY_TOKEN_SLUG)
        if key is not None:
            if slug is None:
                raise ValueError("Community tokens are accepted for a community only, but no slug was given")
            self._community_tokens = CommunityTokens(key, slug)
        return self

    def convert(self, **overrides: Any) -> "TokenAuth":
        fields = self.__class__.model_fields
        kwargs = {name: _resolve(getattr(self, name)) for name in fields if name not in self._not_converted}
        return self._model(**kwargs, **overrides, community_tokens=self._community_tokens)


class TokenAuth(Auth, settings=TokenAuthSettings):
    def __init__(self, tokens: list[TokenInfo], community_tokens: CommunityTokens | None = None):
        self.tokens = {token.digest(): token for token in tokens}
        self.community_tokens = community_tokens

    def verify(
        self,
        request: Request,
        header_token: str = Depends(APIKeyHeader(name="Authorization", auto_error=False, scheme_name="header")),
        query_token: str = Depends(APIKeyQuery(name=QUERY_PARAMETER, auto_error=False, scheme_name="query")),
    ):
        token = None
        auth_info = None
        if header_token and header_token.lower().startswith("bearer "):
            token = header_token[7:]
            auth_info = {
                "scheme": "header",
                "content": header_token,
            }
        elif query_token:
            token = query_token
            auth_info = {
                "scheme": "query",
                "content": query_token,
            }
        if not token:
            if header_token:
                raise NotAuthenticatedError("Invalid token format")

            raise NotAuthenticatedError("Missing token")

        # A community token says so; its verification is from the deployment's key, not a lookup here.
        if token.startswith(PREFIX):
            if self.community_tokens is None:
                raise NotAuthenticatedError("Invalid token")
            claims = self.community_tokens.verify(token)
            # The token itself is a live credential: the request keeps what it says, never what it is.
            request.state.token = claims.sub
            request.state.auth_info = {"scheme": "community-token", "subject": claims.sub, "role": claims.role}
            request.state.community_token = claims
            return

        # Looked up by hash, which an attacker can't steer, so the lookup's timing reveals nothing of the stored keys.
        token_info = self.tokens.get(hash_key(token))
        if not token_info:
            raise NotAuthenticatedError("Invalid token")

        if token_info.is_expired():
            raise NotAuthenticatedError("Token expired")
        request.state.token = token
        request.state.auth_info = auth_info


class RedactQueryToken:
    """Keeps a key passed in the query out of the request's trace."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        span = trace.get_current_span()
        if scope["type"] == "http" and span.is_recording() and scope.get("query_string"):
            query = parse_qsl(scope["query_string"].decode("latin-1"), keep_blank_values=True)
            if any(key == QUERY_PARAMETER for key, _ in query):
                redacted = [(key, "REDACTED" if key == QUERY_PARAMETER else value) for key, value in query]
                span.set_attribute("url.query", urlencode(redacted))
        await self.app(scope, receive, send)
