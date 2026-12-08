"""The short-lived tokens the management API issues to a logged-in person for one community.

A community API accepts one beside its own API keys: whoever is logged in at the management API - by session or by
an app embedding the console - reaches the community's API as themselves, carrying the role their grant gives them
there. The token is verified from a shared key, never looked up, so no community API needs the management API to be
reachable; it stops working when its short lifetime is up, and revoking a grant waits out at most that long.

The key is a deployment secret, shared by the management API that signs and the runner that serves; like the
secrets' decryption key it reaches the build through the validation context, never through community settings.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from .errors import NotAuthenticatedError

COMMUNITY_TOKEN_KEY = "community_token_key"
"""The validation-context key the signing/verifying key arrives under."""

COMMUNITY_TOKEN_SLUG = "community_token_slug"
"""The validation-context key the slug the built API serves arrives under."""

PREFIX = "cot1."
"""What a community token starts with: a version, so a key or claim change can be a new one."""

DEFAULT_TTL = timedelta(minutes=5)
"""How long a community token works; the community API never has to be reachable by the management API, so expiry
is the only revocation."""


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _unb64url(encoded: str) -> bytes:
    return base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))


@dataclass(frozen=True)
class CommunityTokenClaims:
    """Who a community token is for, where, until when - everything a community API may act on."""

    slug: str
    role: str
    """The role their grant gives them in this community, as the management API names it."""
    sub: str
    """The person as their identity provider knows them."""
    email: str | None
    name: str | None
    issued_at: datetime
    expires_at: datetime


def issue(
    *,
    key: str | bytes,
    slug: str,
    role: str,
    sub: str,
    email: str | None = None,
    name: str | None = None,
    ttl: timedelta = DEFAULT_TTL,
    now: datetime | None = None,
) -> str:
    """A token for *sub*, holding *role* in community *slug*, working until *ttl* from now."""
    issued = now or datetime.now(UTC)
    payload = {
        "slug": slug,
        "role": role,
        "sub": sub,
        "iat": int(issued.timestamp()),
        "exp": int((issued + ttl).timestamp()),
        **({"email": email} if email is not None else {}),
        **({"name": name} if name is not None else {}),
    }
    body = json.dumps(payload, separators=(",", ":")).encode()
    mac = hmac.new(_as_bytes(key), body, hashlib.sha256).digest()
    return f"{PREFIX}{_b64url(body)}.{_b64url(mac)}"


class CommunityTokens:
    """The verifier one community API holds: checks a token's MAC, its expiry, and that it is for this community."""

    def __init__(self, key: str | bytes, slug: str):
        self.key = _as_bytes(key)
        self.slug = slug

    def verify(self, token: str, *, now: datetime | None = None) -> CommunityTokenClaims:
        """What *token* says, if it was issued by the key holder for this community and still holds."""
        if not token.startswith(PREFIX):
            raise NotAuthenticatedError("Invalid token")
        body, _, mac = token[len(PREFIX) :].rpartition(".")
        if not body or not mac:
            raise NotAuthenticatedError("Invalid token")
        try:
            expected = hmac.new(self.key, _unb64url(body), hashlib.sha256).digest()
            # Compared whole, so a wrong MAC says nothing about how near a forged one was.
            if not hmac.compare_digest(expected, _unb64url(mac)):
                raise NotAuthenticatedError("Invalid token")
            payload = json.loads(_unb64url(body))
        except (ValueError, UnicodeDecodeError, binascii.Error):
            raise NotAuthenticatedError("Invalid token") from None
        try:
            claims = CommunityTokenClaims(
                slug=payload["slug"],
                role=payload["role"],
                sub=payload["sub"],
                email=payload.get("email"),
                name=payload.get("name"),
                issued_at=datetime.fromtimestamp(payload["iat"], UTC),
                expires_at=datetime.fromtimestamp(payload["exp"], UTC),
            )
        except (KeyError, TypeError, ValueError, OverflowError, OSError):
            raise NotAuthenticatedError("Invalid token") from None
        if claims.slug != self.slug:
            raise NotAuthenticatedError("Invalid token")
        if (now or datetime.now(UTC)) >= claims.expires_at:
            raise NotAuthenticatedError("Token expired")
        return claims


def _as_bytes(key: str | bytes) -> bytes:
    return key.encode() if isinstance(key, str) else key


def key_from_env(value: str) -> str:
    """*value* as the key itself, checked: hexadecimal, at least 32 bytes of it, so brute force is out of the
    question. The configured string is the key: signing and verifying both run over these very bytes."""
    try:
        key = bytes.fromhex(value)
    except ValueError:
        raise ValueError("The community tokens key must be hexadecimal") from None
    if len(key) < 32:
        raise ValueError("The community tokens key must be at least 32 bytes (64 hexadecimal characters)")
    return value
