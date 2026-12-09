"""Integration tests for CommunityTokensRouter: who mints a community token, and what the minted token works for."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml
from cofy.api import (
    COMMUNITY_TOKEN_KEY,
    COMMUNITY_TOKEN_SLUG,
    DECRYPTION_KEY,
    CofyAPI,
    CommunityTokens,
)
from cofy.api.errors import NotAuthenticatedError
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

from cofy.management.api.community_tokens import CommunityTokensRouter
from cofy.management.auth.access import Role, UserRecord
from cofy.management.auth.config import CommunityTokensConfig
from cofy.management.auth.host_tokens import HostTokens, install_host_tokens
from cofy.management.auth.user import install_users
from cofy.management.errors import EXCEPTION_HANDLERS
from cofy.management.persitance.file.communities import FileCommunitiesPersistence
from cofy.management.persitance.file.users import FileUsersPersistence

from ..access_fixture import OIDC_CONFIG, api_client, log_in, log_in_as_system_admin, user
from ..auth.host_tokens_test import HOST, Provider

KEY = "1f4b" * 16
CONFIG = CommunityTokensConfig(key=SecretStr(KEY), ttl=dt.timedelta(minutes=5))
ROUTE = "/management/communities/test/token"


@pytest.fixture()
def provider() -> Provider:
    return Provider()


@pytest.fixture()
def data(tmp_path: Path) -> Path:
    (tmp_path / "test.yaml").write_text(yaml.safe_dump({"type": "cofy_api"}))
    (tmp_path / "other.yaml").write_text(yaml.safe_dump({"type": "cofy_api"}))
    return tmp_path


def client_for(data: Path, config: CommunityTokensConfig = CONFIG) -> TestClient:
    app = FastAPI(exception_handlers=EXCEPTION_HANDLERS)
    app.include_router(CommunityTokensRouter(config, FileCommunitiesPersistence(data)).router)
    return TestClient(app, raise_server_exceptions=False)


def mint(client: TestClient, slug: str = "test") -> Any:
    return client.post(f"/management/communities/{slug}/token")


# ── minting ───────────────────────────────────────────────────────────────


def test_a_person_with_a_role_mints_a_token_for_that_community(data: Path):
    client = client_for(data)
    log_in(client.app, user("ann", grants={"test": Role.community_editor}))

    r = mint(client)

    assert r.status_code == 200
    claims = CommunityTokens(KEY, "test").verify(r.json()["token"])
    assert (claims.slug, claims.role, claims.sub) == ("test", "community_editor", "ann-sub")
    reported = dt.datetime.fromisoformat(r.json()["expires_at"])
    expected = dt.datetime.now(dt.UTC) + dt.timedelta(minutes=5)
    assert abs((reported - expected).total_seconds()) < 5


def test_the_ttl_is_the_configured_one(data: Path):
    client = client_for(data, CommunityTokensConfig(key=SecretStr(KEY), ttl=dt.timedelta(seconds=90)))
    log_in(client.app, user("ann", grants={"test": Role.community_editor}))

    r = mint(client)

    assert r.status_code == 200
    claims = CommunityTokens(KEY, "test").verify(r.json()["token"])
    expected = dt.datetime.now(dt.UTC) + dt.timedelta(seconds=90)
    assert abs((claims.expires_at - expected).total_seconds()) < 5


def test_the_ttl_is_capped_since_expiry_is_the_only_revocation():
    with pytest.raises(ValidationError, match="less_than_equal|le"):
        CommunityTokensConfig(key=SecretStr(KEY), ttl=dt.timedelta(days=1))


def test_a_token_stop_working_when_its_ttl_is_up(data: Path):
    client = client_for(data, CommunityTokensConfig(key=SecretStr(KEY), ttl=dt.timedelta(seconds=90)))
    log_in(client.app, user("ann", grants={"test": Role.community_editor}))

    token = mint(client).json()["token"]

    after = dt.datetime.now(dt.UTC) + dt.timedelta(minutes=10)
    with pytest.raises(NotAuthenticatedError):
        CommunityTokens(KEY, "test").verify(token, now=after)


def test_no_token_for_a_community_without_a_role(data: Path):
    client = client_for(data)
    log_in(client.app, user("ann", grants={"other": Role.community_editor}))

    assert mint(client).status_code == 403


@pytest.mark.parametrize("role", [Role.operator, Role.installer])
def test_no_token_for_a_role_whose_bearer_does_not_hold_full_community_api_power(data: Path, role: Role):
    """A token's power at the community's API is that of one of its own API keys, whichever role it carries; the
    roles that may not hold that power get none, until the community's API enforces the role."""
    client = client_for(data)
    log_in(client.app, user("ann", grants={"test": role}))

    assert mint(client).status_code == 403


def test_a_client_role_in_a_persons_grants_is_refused():
    with pytest.raises(ValueError, match="client roles"):
        UserRecord(email="ann@example.com", grants={"test": Role.integration})


def test_a_client_is_refused(data: Path):
    client = client_for(data)
    log_in(client.app, api_client("energyid", grants={"test": Role.integration}))

    assert mint(client).status_code == 403


def test_a_system_admin_without_a_grant_is_refused_too(data: Path):
    """The policy lets a system admin through; minting still wants a role in the community, and fails closed."""
    client = client_for(data)
    log_in_as_system_admin(client.app)

    assert mint(client).status_code == 403


def test_a_system_admin_is_told_when_the_community_doesnt_exist(data: Path):
    """A system admin passes the policy, so the community itself is looked up: unknown means 404, not 403."""
    client = client_for(data)
    log_in_as_system_admin(client.app)

    assert mint(client, slug="nope").status_code == 404


def test_without_a_configured_key_no_token_is_issued(data: Path):
    client = client_for(data, CommunityTokensConfig())
    log_in(client.app, user("ann", grants={"test": Role.community_editor}))

    r = mint(client)

    assert r.status_code == 503
    assert r.json()["code"] == "community-tokens-not-configured"


def test_a_configured_key_that_is_too_short_does_not_start(data: Path):
    with pytest.raises(ValueError, match="32 bytes"):
        CommunityTokensRouter(CommunityTokensConfig(key=SecretStr("ab" * 8)), FileCommunitiesPersistence(data))


# ── the token works on the community's API ────────────────────────────────


def community_api(slug: str = "test") -> CofyAPI:
    app = CofyAPI.create(
        {
            "type": "cofy_api",
            "auth": {"type": "token", "tokens": [{"name": "demo", "key": "demokey"}]},
            "modules": [],
        },
        context={DECRYPTION_KEY: None, COMMUNITY_TOKEN_KEY: KEY, COMMUNITY_TOKEN_SLUG: slug},
    )
    app.add_api_route("/protected", lambda: {"ok": True})
    return app


def test_a_minted_token_reaches_the_community_api_it_was_minted_for(data: Path):
    client = client_for(data)
    log_in(client.app, user("ann", grants={"test": Role.community_editor}))
    api = TestClient(community_api())

    token = mint(client).json()["token"]

    assert api.get("/protected", headers={"Authorization": f"Bearer {token}"}).status_code == 200


def test_a_minted_token_does_not_reach_another_community(data: Path):
    client = client_for(data)
    log_in(
        client.app,
        user("ann", grants={"test": Role.community_editor, "other": Role.community_editor}),
    )
    api = TestClient(community_api())

    token = mint(client, slug="other").json()["token"]

    assert api.get("/protected", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_a_minted_token_is_refused_once_expired(data: Path):
    client = client_for(data, CommunityTokensConfig(key=SecretStr(KEY), ttl=dt.timedelta(seconds=-1)))
    log_in(client.app, user("ann", grants={"test": Role.community_editor}))
    api = TestClient(community_api())

    token = mint(client).json()["token"]

    assert api.get("/protected", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_the_communitys_own_api_keys_keep_working(data: Path):
    api = TestClient(community_api())

    assert api.get("/protected", headers={"Authorization": "Bearer demokey"}).status_code == 200


# ── minting from a host-token login ───────────────────────────────────────


def host_client(data: Path, monkeypatch: pytest.MonkeyPatch, provider: Provider) -> TestClient:
    app = FastAPI(exception_handlers=EXCEPTION_HANDLERS)
    users = FileUsersPersistence(data / "access" / "users.yaml")
    install_users(app, users)
    install_host_tokens(
        app,
        HostTokens(
            OIDC_CONFIG.model_copy(update={"host_clients": [HOST]}),
            users,
            httpx.Client(transport=httpx.MockTransport(provider.handle)),
        ),
    )
    app.include_router(CommunityTokensRouter(CONFIG, FileCommunitiesPersistence(data)).router)
    return TestClient(app, raise_server_exceptions=False)


def test_a_token_minted_from_a_host_token_login_reaches_the_community_api(
    data: Path, monkeypatch: pytest.MonkeyPatch, provider: Provider
):
    (data / "access").mkdir()
    users = [{"email": "ann@example.com", "grants": {"test": "community_editor"}}]
    (data / "access" / "users.yaml").write_text(yaml.safe_dump({"users": users}))
    api = TestClient(community_api())
    client = host_client(data, monkeypatch, provider)

    r = client.post(ROUTE, headers={"Authorization": f"Bearer {provider.token()}"})

    assert r.status_code == 200
    claims = CommunityTokens(KEY, "test").verify(r.json()["token"])
    assert claims.sub == "ann-sub"
    assert api.get("/protected", headers={"Authorization": f"Bearer {r.json()['token']}"}).status_code == 200


def test_from_a_host_token_login_too_no_token_without_a_role(
    data: Path, monkeypatch: pytest.MonkeyPatch, provider: Provider
):
    (data / "access").mkdir()
    (data / "access" / "users.yaml").write_text(yaml.safe_dump({"users": []}))
    client = host_client(data, monkeypatch, provider)

    r = client.post(ROUTE, headers={"Authorization": f"Bearer {provider.token()}"})

    assert r.status_code == 403
