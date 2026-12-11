"""Calls from the console's pages, wherever they are hosted.

Any origin is allowed: requests carry a bearer token and there are no cookies, so a wildcard origin exposes no
credentials - a site can only do what the token it holds allows."""

from __future__ import annotations

from fastapi import FastAPI
from starlette.middleware.cors import CORSMiddleware


def install_cors(app: FastAPI) -> None:
    """Let pages on any origin call *app* and load its files."""
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
        allow_credentials=False,
    )
