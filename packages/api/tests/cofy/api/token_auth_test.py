import re
import zlib
from datetime import UTC, timedelta, timezone
from datetime import datetime as dt

import pytest
from fastapi import Depends, FastAPI, Request
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import SpanKind
from pydantic import ValidationError
from starlette.status import HTTP_401_UNAUTHORIZED

from cofy.api import (
    COMMUNITY_TOKEN_KEY,
    COMMUNITY_TOKEN_SLUG,
    CofyAPI,
    TokenAuth,
    TokenAuthSettings,
    TokenInfo,
    generate_key,
    hash_key,
    issue_community_token,
)
from cofy.api.community_tokens import PREFIX, CommunityTokens, key_from_env
from cofy.api.errors import EXCEPTION_HANDLERS, NotAuthenticatedError
from cofy.api.token_auth import _base62

# Example tokens for testing
tokens = [
    TokenInfo(name="infinite", key="infinitetoken"),
    TokenInfo(name="valid", key="validtoken", expires=(dt.now() + timedelta(days=15))),
    TokenInfo(name="expired", key="expiredtoken", expires=dt.fromisoformat("2000-01-01T00:00:00")),
    TokenInfo(name="hashed", hash=hash_key("hashedtoken")),
    TokenInfo(name="both", key="ignoredtoken", hash=hash_key("preferredtoken")),
]


class TestTokenAuth:
    def protected(self):
        return {"message": "Access granted"}

    def setup_method(self):
        self.app = FastAPI(dependencies=[Depends(TokenAuth(tokens).verify)], exception_handlers=EXCEPTION_HANDLERS)
        self.app.add_api_route("/protected", self.protected)
        self.client = TestClient(self.app)

    def test_missing_token(self):
        response = self.client.get("/protected")
        assert response.status_code == HTTP_401_UNAUTHORIZED
        assert response.json()["detail"] == "Missing token"

    def test_invalid_token(self):
        response = self.client.get("/protected", headers={"Authorization": "Bearer wrongtoken"})
        assert response.status_code == HTTP_401_UNAUTHORIZED
        assert response.json()["detail"] == "Invalid token"

    def test_expired_token(self):
        response = self.client.get("/protected", headers={"Authorization": "Bearer expiredtoken"})
        assert response.status_code == HTTP_401_UNAUTHORIZED
        assert response.json()["detail"] == "Token expired"

    def test_valid_token_header(self):
        response = self.client.get("/protected", headers={"Authorization": "Bearer validtoken"})
        assert response.status_code == 200
        assert response.json()["message"] == "Access granted"

    def test_valid_token_query(self):
        response = self.client.get("/protected?token=validtoken")
        assert response.status_code == 200
        assert response.json()["message"] == "Access granted"

    def test_invalid_token_format(self):
        response = self.client.get("/protected", headers={"Authorization": "InvalidFormat validtoken"})
        assert response.status_code == HTTP_401_UNAUTHORIZED
        assert response.json()["detail"] == "Invalid token format"

    def test_infinitetoken(self):
        response = self.client.get("/protected", headers={"Authorization": "Bearer infinitetoken"})
        assert response.status_code == 200
        assert response.json()["message"] == "Access granted"

    def test_hashed_token(self):
        response = self.client.get("/protected", headers={"Authorization": "Bearer hashedtoken"})
        assert response.status_code == 200

    def test_a_hash_is_not_a_key(self):
        response = self.client.get("/protected", headers={"Authorization": f"Bearer {hash_key('hashedtoken')}"})
        assert response.status_code == HTTP_401_UNAUTHORIZED

    def test_hash_is_preferred_over_key(self):
        assert self.client.get("/protected?token=preferredtoken").status_code == 200
        assert self.client.get("/protected?token=ignoredtoken").status_code == HTTP_401_UNAUTHORIZED


def test_token_expiry_is_timezone_aware():
    token = TokenInfo(
        name="timezonetoken",
        key="key",
        # now + 1 minute in UTC-1, should not be expired
        expires=(dt.now(timezone(timedelta(hours=-1))) + timedelta(minutes=1)),
    )

    assert not token.is_expired()

    token = TokenInfo(
        name="timezonetoken",
        key="key",
        # now - 1 minute in UTC+1, should be expired
        expires=(dt.now(timezone(timedelta(hours=1))) - timedelta(minutes=1)),
    )

    assert token.is_expired()


def test_token_needs_a_key_or_a_hash():
    with pytest.raises(ValidationError, match="needs a hash or a key"):
        TokenInfo(name="nothing")


@pytest.mark.parametrize("fields", [{"key": ""}, {"hash": "md5:abc"}, {"hash": "sha256:" + "A" * 64}])
def test_token_rejects_an_invalid_key_or_hash(fields):
    with pytest.raises(ValidationError):
        TokenInfo(name="invalid", **fields)


def test_token_name_is_a_machine_name():
    with pytest.raises(ValidationError):
        TokenInfo(name="Demo User", key="key")


def test_token_key_is_only_revealed_on_disk():
    token = TokenInfo(name="demo", key="secretkey")

    assert "secretkey" not in str(token.model_dump())
    assert token.model_dump(round_trip=True)["key"] == "secretkey"


def test_token_names_are_unique():
    with pytest.raises(ValidationError, match="names must be unique"):
        TokenAuthSettings(tokens=[TokenInfo(name="demo", key="a"), TokenInfo(name="demo", key="b")])


def test_token_keys_are_unique():
    with pytest.raises(ValidationError, match="keys must be unique"):
        TokenAuthSettings(tokens=[TokenInfo(name="a", key="same"), TokenInfo(name="b", hash=hash_key("same"))])


def test_settings_build_token_auth():
    auth = TokenAuthSettings.model_validate({"tokens": [{"name": "demo", "key": "demokey"}]}).convert()

    assert isinstance(auth, TokenAuth)
    assert auth.tokens[hash_key("demokey")].name == "demo"


def test_generated_key_format():
    key = generate_key()

    assert re.fullmatch(r"cofy_[0-9A-Za-z]{38}", key)
    random, checksum = key[5:37], key[37:]
    assert checksum == _base62(zlib.crc32(random.encode()), 6)


def test_generated_keys_differ():
    assert generate_key() != generate_key()


def test_hash_key():
    assert hash_key("demo") == "sha256:2a97516c354b68848cdbd8f54a226a0a55b21ed138e207ad6c5cbb9c00aa5aea"


@pytest.mark.parametrize("key", ["validtoken", "wrongtoken"])
def test_a_key_in_the_query_stays_out_of_the_trace(key: str):
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    app = CofyAPI(auth=TokenAuth(tokens), telemetry={"tracer_provider": provider})
    app.add_api_route("/protected", lambda: {})

    TestClient(app).get("/protected", params={"token": key, "other": "kept"})

    [request] = [span for span in exporter.get_finished_spans() if span.kind == SpanKind.SERVER]
    assert (request.attributes or {})["url.query"] == "token=REDACTED&other=kept"


KEY = "1f4b" * 16
"""A 32-byte key as it is configured, shared by the signer and the verifier."""


def token_for(slug: str = "test", *, key: str = KEY, **overrides) -> str:
    return issue_community_token(
        key=key, slug=slug, role="community_editor", sub="user-1", email="ann@example.com", name="Ann", **overrides
    )


class TestCommunityTokens:
    def test_a_token_verifies_to_what_was_issued(self):
        claims = CommunityTokens(KEY, "test").verify(token_for())

        assert claims.slug == "test"
        assert claims.role == "community_editor"
        assert claims.sub == "user-1"
        assert claims.email == "ann@example.com"
        assert claims.name == "Ann"

    def test_a_token_for_another_community_is_refused_here(self):
        with pytest.raises(NotAuthenticatedError):
            CommunityTokens(KEY, "other").verify(token_for(slug="test"))

    def test_an_expired_token_is_refused(self):
        token = token_for(now=dt.now(UTC) - timedelta(minutes=10))

        with pytest.raises(NotAuthenticatedError, match="expired"):
            CommunityTokens(KEY, "test").verify(token)

    def test_a_token_signed_by_another_key_is_refused(self):
        with pytest.raises(NotAuthenticatedError):
            CommunityTokens(KEY, "test").verify(token_for(key="ab" * 32))

    @pytest.mark.parametrize(
        "tampered",
        [
            lambda token: token[:-2] + "aa",  # the MAC
            lambda token: PREFIX + token[len(PREFIX) :][:-4] + "aaaa",  # the payload, re-signed by nothing
            lambda token: PREFIX + "..",
            lambda token: PREFIX + "not.base64!",
            lambda token: token[len(PREFIX) :],  # the prefix removed, so it reads as an API key
        ],
        ids=["mac", "payload", "empty", "not-base64", "no-prefix"],
    )
    def test_a_tampered_token_is_refused(self, tampered):
        with pytest.raises(NotAuthenticatedError):
            CommunityTokens(KEY, "test").verify(tampered(token_for()))

    def test_a_key_must_be_long_enough(self):
        with pytest.raises(ValueError, match="32 bytes"):
            key_from_env("ab" * 8)

    def test_a_key_must_be_hexadecimal(self):
        with pytest.raises(ValueError, match="hexadecimal"):
            key_from_env("zz" * 32)


class TestCommunityTokensBesideApiKeys:
    """The community's own API keys keep working; a community token opens the same door."""

    def setup_method(self):
        settings = TokenAuthSettings.model_validate(
            {"tokens": [{"name": "demo", "key": "demokey"}]},
            context={COMMUNITY_TOKEN_KEY: KEY, COMMUNITY_TOKEN_SLUG: "test"},
        )
        self.auth = settings.convert()

    def test_a_community_token_is_accepted(self):
        app = FastAPI(dependencies=[Depends(self.auth.verify)], exception_handlers=EXCEPTION_HANDLERS)
        app.add_api_route("/protected", lambda: {"ok": True})

        response = TestClient(app).get("/protected", headers={"Authorization": f"Bearer {token_for()}"})

        assert response.status_code == 200

    def test_the_api_keys_keep_working(self):
        app = FastAPI(dependencies=[Depends(self.auth.verify)], exception_handlers=EXCEPTION_HANDLERS)
        app.add_api_route("/protected", lambda: {"ok": True})

        response = TestClient(app).get("/protected", headers={"Authorization": "Bearer demokey"})

        assert response.status_code == 200

    def test_the_request_carries_what_the_token_says_not_the_token_itself(self):
        state = {}

        def read(request: Request):
            state["token"] = request.state.token
            state["auth_info"] = request.state.auth_info
            state["claims"] = request.state.community_token
            return {"ok": True}

        app = FastAPI(dependencies=[Depends(self.auth.verify)], exception_handlers=EXCEPTION_HANDLERS)
        app.add_api_route("/protected", read)

        token = token_for()
        TestClient(app).get("/protected", headers={"Authorization": f"Bearer {token}"})

        assert token not in str(state)
        assert state["claims"].sub == "user-1"
        assert state["auth_info"] == {"scheme": "community-token", "subject": "user-1", "role": "community_editor"}

    def test_without_the_key_a_community_token_is_refused(self):
        settings = TokenAuthSettings.model_validate({"tokens": [{"name": "demo", "key": "demokey"}]})
        auth = settings.convert()
        app = FastAPI(dependencies=[Depends(auth.verify)], exception_handlers=EXCEPTION_HANDLERS)
        app.add_api_route("/protected", lambda: {"ok": True})

        response = TestClient(app).get("/protected", headers={"Authorization": f"Bearer {token_for()}"})

        assert response.status_code == HTTP_401_UNAUTHORIZED

    def test_a_key_without_a_community_is_refused_at_build(self):
        with pytest.raises(ValidationError, match="slug"):
            TokenAuthSettings.model_validate(
                {"tokens": []}, context={COMMUNITY_TOKEN_KEY: KEY, COMMUNITY_TOKEN_SLUG: None}
            )


def test_the_token_reaches_the_api_through_the_build_context():
    """What the runner does: build from settings with the key and the slug in the context."""
    from cofy.api import DECRYPTION_KEY

    app = CofyAPI.create(
        {
            "type": "cofy_api",
            "auth": {"type": "token", "tokens": [{"name": "demo", "key": "demokey"}]},
            "modules": [],
        },
        context={DECRYPTION_KEY: None, COMMUNITY_TOKEN_KEY: KEY, COMMUNITY_TOKEN_SLUG: "test"},
    )
    app.add_api_route("/protected", lambda: {"ok": True})
    client = TestClient(app)

    assert client.get("/protected", headers={"Authorization": f"Bearer {token_for()}"}).status_code == 200
    assert client.get("/protected", headers={"Authorization": "Bearer demokey"}).status_code == 200
    expired = token_for(now=dt.now(UTC) - timedelta(days=1))
    assert client.get("/protected", headers={"Authorization": f"Bearer {expired}"}).status_code == HTTP_401_UNAUTHORIZED
    other = token_for(slug="other")
    assert client.get("/protected", headers={"Authorization": f"Bearer {other}"}).status_code == HTTP_401_UNAUTHORIZED
