"""Who is asking: `/auth/me` with a bearer API key or access token, and the shared client builder for the auth
tests."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient

from cofy.management.auth.access import Role
from cofy.management.auth.browser_tokens import BrowserTokens, install_browser_tokens
from cofy.management.auth.config import OidcConfig
from cofy.management.auth.router import AuthRouter
from cofy.management.auth.user import install_users
from cofy.management.errors import EXCEPTION_HANDLERS
from cofy.management.persitance.file.communities import FileCommunitiesPersistence
from cofy.management.persitance.file.users import FileUsersPersistence

from ..access_fixture import ISSUER, OIDC_CONFIG, client_record


@pytest.fixture()
def data(tmp_path: Path) -> Path:
    (tmp_path / "test.yaml").write_text(yaml.safe_dump({"type": "cofy_api"}))
    # Apart from the communities, as in the data directory, or it would be listed as one.
    (tmp_path / "access").mkdir()
    users = [
        {"email": "ann@example.com", "grants": {"test": "community_admin"}},
        {"email": "root@example.com", "system_admin": True},
    ]
    (tmp_path / "access" / "users.yaml").write_text(yaml.safe_dump({"users": users}))
    return tmp_path


def stored_user(data: Path, email: str) -> dict:
    return next(u for u in yaml.safe_load((data / "access" / "users.yaml").read_text())["users"] if u["email"] == email)


def client_for(
    data: Path,
    monkeypatch: pytest.MonkeyPatch,
    config: OidcConfig = OIDC_CONFIG,
    browser_tokens: BrowserTokens | None = None,
) -> TestClient:
    users = FileUsersPersistence(data / "access" / "users.yaml")
    app = FastAPI(exception_handlers=EXCEPTION_HANDLERS)
    install_users(app, users)
    if browser_tokens is not None:
        install_browser_tokens(app, browser_tokens)
    app.include_router(AuthRouter(config, FileCommunitiesPersistence(data)).router)
    return TestClient(app, raise_server_exceptions=False)


def with_client(data: Path) -> None:
    users = yaml.safe_load((data / "access" / "users.yaml").read_text())
    users["clients"] = [client_record(grants={"test": Role.integration}).model_dump(mode="json")]
    (data / "access" / "users.yaml").write_text(yaml.safe_dump(users))


# ── /auth/me ──────────────────────────────────────────────────────────────


def test_the_login_config_is_public(data: Path, monkeypatch: pytest.MonkeyPatch):
    r = client_for(data, monkeypatch).get("/auth/config")

    assert r.status_code == 200
    assert r.json() == {"oidc_authority": ISSUER, "oidc_client_id": "cofy-console"}


def test_without_a_token_me_is_401(data: Path, monkeypatch: pytest.MonkeyPatch):
    r = client_for(data, monkeypatch).get("/auth/me")

    assert r.status_code == 401
    assert r.json()["code"] == "not-authenticated"


def test_a_client_is_known_by_its_api_key(data: Path, monkeypatch: pytest.MonkeyPatch):
    with_client(data)

    r = client_for(data, monkeypatch).get("/auth/me", headers={"Authorization": "Bearer energyid-key"})

    assert r.json() == {
        "email": None,
        "name": "energyid",
        "system_admin": False,
        "permissions": [
            {
                "slug": "test",
                "permissions": [
                    {"action": "read", "subject": "community"},
                    {"action": "delete", "subject": "community"},
                    {"action": "create", "subject": "tokens"},
                    {"action": "read", "subject": "tokens"},
                    {"action": "update", "subject": "tokens"},
                    {"action": "delete", "subject": "tokens"},
                    {"action": "read", "subject": "grants"},
                    {"action": "update", "subject": "managed_grants"},
                ],
            }
        ],
    }


@pytest.mark.parametrize("authorization", ["Bearer someone-else", "energyid-key", "Basic energyid-key", "Bearer "])
def test_an_unknown_or_malformed_api_key_is_refused(data: Path, monkeypatch: pytest.MonkeyPatch, authorization: str):
    with_client(data)

    r = client_for(data, monkeypatch).get("/auth/me", headers={"Authorization": authorization})

    assert r.status_code == 401


def test_a_bearer_that_is_no_api_key_is_refused_without_a_token_validator(data: Path, monkeypatch: pytest.MonkeyPatch):
    r = client_for(data, monkeypatch).get("/auth/me", headers={"Authorization": "Bearer someone-else"})

    assert r.status_code == 401
