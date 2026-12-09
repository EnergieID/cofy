"""Tests for the console's static-file mount, which `main` sets up at import time from
`COFY_MANAGEMENT_STATIC_DIR` - nothing else in this suite imports the module, so each test
reimports it fresh under the environment it wants to observe."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


def _import_main(monkeypatch: pytest.MonkeyPatch, static_dir: Path | None):
    if static_dir is None:
        monkeypatch.delenv("COFY_MANAGEMENT_STATIC_DIR", raising=False)
    else:
        monkeypatch.setenv("COFY_MANAGEMENT_STATIC_DIR", str(static_dir))
    sys.modules.pop("cofy.management.main", None)
    return importlib.import_module("cofy.management.main")


def test_mounts_console_when_static_dir_is_set(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "index.html").write_text("<html>console</html>")

    main = _import_main(monkeypatch, tmp_path)
    client = TestClient(main.app)

    response = client.get("/")

    assert response.status_code == 200
    assert "console" in response.text


def test_no_console_mount_without_static_dir(monkeypatch: pytest.MonkeyPatch) -> None:
    main = _import_main(monkeypatch, None)
    client = TestClient(main.app, raise_server_exceptions=False)

    response = client.get("/")

    assert response.status_code == 404


def test_does_not_start_without_login_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("COFY_MANAGEMENT_OIDC_CLIENT_SECRET")
    monkeypatch.setenv("COFY_MANAGEMENT_SESSION_LIFETIME", "P1M")

    with pytest.raises(RuntimeError, match="COFY_MANAGEMENT_OIDC_CLIENT_SECRET, COFY_MANAGEMENT_SESSION_LIFETIME"):
        _import_main(monkeypatch, None)


def test_does_not_start_without_the_communities_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("COFY_MANAGEMENT_COMMUNITIES_URL")

    with pytest.raises(RuntimeError, match="COFY_MANAGEMENT_COMMUNITIES_URL"):
        _import_main(monkeypatch, None)


@pytest.mark.parametrize("key", [None, "not a key"], ids=["unset", "unusable"])
def test_does_not_start_without_a_key_to_encrypt_secrets_with(monkeypatch: pytest.MonkeyPatch, key: str | None) -> None:
    if key is None:
        monkeypatch.delenv("COFY_MANAGEMENT_SECRETS_ENCRYPTION_KEY")
    else:
        monkeypatch.setenv("COFY_MANAGEMENT_SECRETS_ENCRYPTION_KEY", key)

    with pytest.raises(RuntimeError, match="COFY_MANAGEMENT_SECRETS_ENCRYPTION_KEY"):
        _import_main(monkeypatch, None)


def test_does_not_start_with_an_unusable_community_tokens_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COFY_MANAGEMENT_COMMUNITY_TOKENS_KEY", "zz")

    with pytest.raises(RuntimeError, match="COFY_MANAGEMENT_COMMUNITY_TOKENS_KEY"):
        _import_main(monkeypatch, None)


def test_the_community_tokens_configuration_comes_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COFY_MANAGEMENT_COMMUNITY_TOKENS_KEY", "ab" * 32)
    monkeypatch.setenv("COFY_MANAGEMENT_COMMUNITY_TOKENS_TTL", "PT10M")

    config = _import_main(monkeypatch, None).community_tokens_config_from_env()

    assert config.key is not None and config.key.get_secret_value() == "ab" * 32
    assert config.ttl.total_seconds() == 600


def test_no_tokens_are_issued_without_a_community_tokens_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("COFY_MANAGEMENT_COMMUNITY_TOKENS_KEY", raising=False)
    monkeypatch.delenv("COFY_MANAGEMENT_COMMUNITY_TOKENS_TTL", raising=False)

    config = _import_main(monkeypatch, None).community_tokens_config_from_env()

    assert config.key is None
    assert config.ttl.total_seconds() == 300
