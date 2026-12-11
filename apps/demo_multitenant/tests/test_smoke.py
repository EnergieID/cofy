"""Check a running management API end to end, with the API keys the demo's seed data lists.

Standard library only, so this also runs ad hoc with a bare python3:

    python3 test_smoke.py [http://localhost:8080]

Under `task demo-multitenant-e2e` it runs as a pytest test, against the containers that task started, with
E2E_API_URL pointing at them.
"""

import json
import os
import sys
import urllib.error
import urllib.request

API = os.environ.get("E2E_API_URL", "http://localhost:8080").rstrip("/")


def status(url: str, key: str | None = None) -> int:
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}"} if key else {})
    try:
        with urllib.request.urlopen(request) as response:
            return response.status
    except urllib.error.HTTPError as error:
        return error.code


def get_json(url: str, key: str) -> dict:
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(request) as response:
        return json.loads(response.read())


def run(api: str) -> None:
    assert status(f"{api}/") == 200, "the console loads"
    assert status(f"{api}/management/communities") == 401, "the API refuses anyone without a token"

    admin = "smoke-key"
    assert get_json(f"{api}/auth/me", admin)["name"] == "smoke", "a client with grants is known"
    slugs = [community["slug"] for community in get_json(f"{api}/management/communities", admin)]
    assert {"demo", "empty"} <= set(slugs), f"it sees its communities ({', '.join(slugs)})"
    state = get_json(f"{api}/management/communities/demo/status", admin)["state"]
    assert state == "live", "the runner serves a community's saved settings"

    assert status(f"{api}/auth/me", "smoke-nobody-key") == 200, "a client without any grants is known"
    assert status(f"{api}/management/communities", "smoke-nobody-key") == 403, (
        "a client without any grants is refused the communities"
    )


def test_smoke() -> None:
    run(API)


if __name__ == "__main__":
    run(sys.argv[1].rstrip("/") if len(sys.argv) > 1 else API)
    print("ok")
