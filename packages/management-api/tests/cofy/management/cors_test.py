"""Calls from the console's pages, hosted anywhere."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from cofy.management.cors import install_cors


def client() -> TestClient:
    app = FastAPI()
    app.get("/auth/me")(lambda: {"email": "ann@example.com"})
    install_cors(app)
    return TestClient(app)


def test_any_site_may_call_with_its_token():
    r = client().get("/auth/me", headers={"Origin": "https://anywhere.example"})

    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "*"


def test_a_preflight_from_any_site_is_answered():
    r = client().options(
        "/auth/me",
        headers={
            "Origin": "https://anywhere.example",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization",
        },
    )

    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "*"
    assert "authorization" in r.headers["access-control-allow-headers"].lower()


def test_no_credentials_are_allowed_cross_origin():
    # There are no cookies to send: requests carry a bearer token, which a wildcard origin never exposes.
    r = client().get("/auth/me", headers={"Origin": "https://anywhere.example"})

    assert "access-control-allow-credentials" not in r.headers
