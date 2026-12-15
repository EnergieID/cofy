import datetime as dt
import logging
import os
from pathlib import Path

import isodate
from cofy.api import community_token_key_from_env as _checked_community_token_key
from cofy.modules.discovery import discover_all_types

from .runner import CommunityRunner, log_communities
from .tracing import setup_tracing

DIRECTORY_ENV_VAR = "COFY_RUNNER_DIRECTORY"
COMMUNITIES_ENV_VAR = "COFY_RUNNER_COMMUNITIES"
POLL_INTERVAL_ENV_VAR = "COFY_RUNNER_POLL_INTERVAL"
DECRYPTION_KEY_ENV_VAR = "COFY_RUNNER_SECRETS_DECRYPTION_KEY"
COMMUNITY_TOKEN_KEY_ENV_VAR = "COFY_RUNNER_COMMUNITY_TOKEN_KEY"
CORS_ORIGINS_ENV_VAR = "COFY_RUNNER_CORS_ORIGINS"


def cors_origins_from_env() -> list[str] | None:
    """The browser origins the community APIs answer, comma separated, or every origin when unset.

    Requests carry a bearer token and no cookie, so the default wildcard exposes no credentials; a deployment that
    embeds the console in known hosts names those instead, e.g. `https://app.energyid.eu`.
    """
    configured = os.environ.get(CORS_ORIGINS_ENV_VAR)
    if not configured:
        return None
    return [origin.strip() for origin in configured.split(",") if origin.strip()]


def directory_from_env() -> Path:
    """The directory of community settings to serve."""
    configured = os.environ.get(DIRECTORY_ENV_VAR)
    if not configured:
        raise RuntimeError(f"{DIRECTORY_ENV_VAR} must be set to the directory of community settings to serve")
    return Path(configured)


def communities_from_env() -> frozenset[str] | None:
    """The slugs to serve, comma separated, or every community when unset."""
    configured = os.environ.get(COMMUNITIES_ENV_VAR)
    if not configured:
        return None
    return frozenset(slug.strip() for slug in configured.split(",") if slug.strip())


def poll_interval_from_env() -> dt.timedelta:
    """How often to check for changed settings, as an ISO 8601 duration; `PT2S` by default."""
    configured = os.environ.get(POLL_INTERVAL_ENV_VAR, "PT2S")
    try:
        interval = isodate.parse_duration(configured)
    except isodate.ISO8601Error as exc:
        raise RuntimeError(f"{POLL_INTERVAL_ENV_VAR} must be an ISO 8601 duration, such as PT2S") from exc
    if not isinstance(interval, dt.timedelta) or interval <= dt.timedelta(0):
        raise RuntimeError(f"{POLL_INTERVAL_ENV_VAR} must be a positive duration without months or years")
    return interval


def decryption_key_from_env() -> str | None:
    """The private key the communities' encrypted secrets are decrypted with, if any."""
    return os.environ.get(DECRYPTION_KEY_ENV_VAR) or None


def community_token_key_from_env() -> str | None:
    """The key the management API signs its short-lived community tokens with, if any; checked, so a typo fails at
    startup instead of as unexplained 401s at the communities' APIs."""
    configured = os.environ.get(COMMUNITY_TOKEN_KEY_ENV_VAR) or None
    if configured is None:
        return None
    try:
        return _checked_community_token_key(configured)
    except ValueError as exc:
        raise RuntimeError(f"{COMMUNITY_TOKEN_KEY_ENV_VAR} is not usable: {exc}") from exc


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s%(context)s: %(message)s%(trace)s")
log_communities()
setup_tracing()

# Register every installed module, source and format type, so the settings can use any of them.
discover_all_types()

app = CommunityRunner(
    directory_from_env(),
    communities_from_env(),
    poll_interval_from_env(),
    decryption_key_from_env(),
    community_token_key_from_env(),
    cors_origins_from_env(),
)
