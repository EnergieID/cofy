"""Logging in with an access token a browser got from the identity provider, with the provider's side stood in
for."""

from __future__ import annotations

import base64
import json
import secrets
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml

from cofy.management.auth.browser_tokens import BrowserTokens
from cofy.management.persitance.file.users import FileUsersPersistence

from ..access_fixture import ISSUER, OIDC_CONFIG
from .router_test import client_for, stored_user, with_client


class Provider:
    """The identity provider's side: its discovery document, and a userinfo endpoint answering for the tokens it
    issued that haven't expired."""

    def __init__(self) -> None:
        self.issued: set[str] = set()
        self.userinfo: dict[str, Any] = {"sub": "ann-sub", "email": "ann@example.com", "email_verified": True}
        self.userinfo_calls = 0
        # Set to answer every userinfo request with this status instead, or to not answer at all.
        self.userinfo_status: int | None = None
        self.down = False

    def token(self, *, issued: bool = True, **claims: Any) -> str:
        """An access token for Ann, minted for this API - unless *issued* is false: then only made to look like one."""
        now = int(time.time())
        payload = {"iss": ISSUER, "sub": "ann-sub", "client_id": "cofy-console", "exp": now + 3600} | claims
        token = ".".join(
            base64.urlsafe_b64encode(json.dumps(part).encode()).decode().rstrip("=")
            for part in ({"alg": "RS256", "typ": "at+jwt"}, payload)
        )
        token = f"{token}.{secrets.token_urlsafe(16)}"
        if issued:
            self.issued.add(token)
        return token

    def handle(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("the identity provider is down", request=request)
        issuer = f"{request.url.scheme}://{request.url.host}"
        if request.url.path == "/.well-known/openid-configuration":
            return httpx.Response(200, json={"issuer": issuer, "userinfo_endpoint": f"{issuer}/userinfo"})
        if request.url.path == "/userinfo":
            self.userinfo_calls += 1
            if self.userinfo_status is not None:
                return httpx.Response(self.userinfo_status)
            token = request.headers["Authorization"].removeprefix("Bearer ")
            payload = token.split(".")[1]
            claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
            if token not in self.issued or claims["exp"] < time.time() or claims["iss"] != issuer:
                return httpx.Response(401)
            return httpx.Response(200, json=self.userinfo)
        return httpx.Response(404)


@pytest.fixture()
def data(tmp_path: Path) -> Path:
    (tmp_path / "test.yaml").write_text(yaml.safe_dump({"type": "cofy_api"}))
    (tmp_path / "access").mkdir()
    users = [{"email": "ann@example.com", "grants": {"test": "community_admin"}}]
    (tmp_path / "access" / "users.yaml").write_text(yaml.safe_dump({"users": users}))
    return tmp_path


@pytest.fixture()
def provider() -> Provider:
    return Provider()


def client(data: Path, monkeypatch: pytest.MonkeyPatch, provider: Provider):
    users = FileUsersPersistence(data / "access" / "users.yaml")
    tokens = BrowserTokens(OIDC_CONFIG, users, httpx.Client(transport=httpx.MockTransport(provider.handle)))
    return client_for(data, monkeypatch, browser_tokens=tokens)


def me(api, token: str) -> httpx.Response:
    return api.get("/auth/me", headers={"Authorization": f"Bearer {token}"})


def test_a_token_for_this_api_logs_in_whom_it_was_issued_to(data: Path, monkeypatch, provider: Provider):
    r = me(client(data, monkeypatch, provider), provider.token())

    assert r.status_code == 200
    assert r.json()["email"] == "ann@example.com"
    assert [entry["slug"] for entry in r.json()["permissions"]] == ["test"]


def test_a_first_token_binds_what_was_granted_to_the_email(data: Path, monkeypatch, provider: Provider):
    me(client(data, monkeypatch, provider), provider.token())

    assert stored_user(data, "ann@example.com")["subject"] == "ann-sub"


def test_the_identity_provider_is_asked_once_per_token(data: Path, monkeypatch, provider: Provider):
    api = client(data, monkeypatch, provider)
    token = provider.token()

    me(api, token)
    me(api, token)

    assert provider.userinfo_calls == 1


def test_a_token_of_another_client_is_refused_without_asking(data: Path, monkeypatch, provider: Provider):
    r = me(client(data, monkeypatch, provider), provider.token(client_id="someone-else"))

    assert r.status_code == 401
    assert provider.userinfo_calls == 0


def test_a_token_without_any_audience_is_taken_when_its_client_is_ours(data: Path, monkeypatch, provider: Provider):
    # The client the token was issued to is what says it is COFY's; no audience is needed.
    r = me(client(data, monkeypatch, provider), provider.token(aud=None))

    assert r.status_code == 200


def test_a_token_of_another_identity_provider_is_refused_without_asking(data: Path, monkeypatch, provider: Provider):
    r = me(client(data, monkeypatch, provider), provider.token(iss="https://elsewhere.example"))

    assert r.status_code == 401
    assert provider.userinfo_calls == 0


def test_a_token_the_identity_provider_did_not_issue_is_refused(data: Path, monkeypatch, provider: Provider):
    r = me(client(data, monkeypatch, provider), provider.token(issued=False))

    assert r.status_code == 401


def test_an_expired_token_is_refused(data: Path, monkeypatch, provider: Provider):
    r = me(client(data, monkeypatch, provider), provider.token(exp=int(time.time()) - 60))

    assert r.status_code == 401


def test_a_token_the_identity_provider_turns_away_is_refused(data: Path, monkeypatch, provider: Provider):
    # As Duende does for a token without the `openid` scope.
    provider.userinfo_status = 403

    assert me(client(data, monkeypatch, provider), provider.token()).status_code == 401


def test_an_identity_provider_that_doesnt_answer_is_unavailable(data: Path, monkeypatch, provider: Provider):
    provider.down = True

    assert me(client(data, monkeypatch, provider), provider.token()).status_code == 503


def test_a_userinfo_answer_about_someone_else_is_refused(data: Path, monkeypatch, provider: Provider):
    provider.userinfo = {"sub": "bob-sub", "email": "ann@example.com", "email_verified": True}

    r = me(client(data, monkeypatch, provider), provider.token())

    assert r.status_code == 401
    assert "subject" not in stored_user(data, "ann@example.com")


def test_an_api_key_goes_before_a_token(data: Path, monkeypatch, provider: Provider):
    with_client(data)

    assert me(client(data, monkeypatch, provider), "energyid-key").json()["name"] == "energyid"


def test_without_a_bearer_me_is_401(data: Path, monkeypatch, provider: Provider):
    assert client(data, monkeypatch, provider).get("/auth/me").status_code == 401
