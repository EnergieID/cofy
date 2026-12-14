"""Check a running management API end to end, without logging in: the console loads and the API refuses
anyone without a token. Logging in is covered by test_login.py, with real users.

Standard library only, so this also runs ad hoc with a bare python3:

    python3 test_smoke.py [http://localhost:8080]

Under `task demo-multitenant-e2e` it runs as a pytest test, against the containers that task started, with
E2E_API_URL and E2E_RUNNER_URL pointing at them.
"""

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

API = os.environ.get("E2E_API_URL", "http://localhost:8080").rstrip("/")
RUNNER = os.environ.get("E2E_RUNNER_URL", "http://localhost:8001").rstrip("/")
IDP = os.environ.get("E2E_IDP_URL", "http://localhost:8081").rstrip("/")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        return None


def status(url: str) -> int:
    try:
        with urllib.request.urlopen(url) as response:
            return response.status
    except urllib.error.HTTPError as error:
        return error.code


def run(api: str, runner: str, idp: str) -> None:
    assert status(f"{api}/") == 200, "the console loads"
    assert status(f"{api}/management/communities") == 401, "the API refuses anyone without a token"
    assert status(f"{runner}/demo/health") == 200, "the runner serves the community's API"

    # The login client the API reports must be one the identity provider knows: an authorize request for
    # it goes to the login page, not to an error. (The login flow itself is covered by test_login.py.)
    with urllib.request.urlopen(f"{api}/auth/config") as response:
        config = json.loads(response.read())
    query = urllib.parse.urlencode({
        "client_id": config["oidc_client_id"],
        "redirect_uri": f"{api}/console/auth/callback",
        "response_type": "code",
        "scope": "openid",
        "code_challenge": "e" * 43,
        "code_challenge_method": "S256",
    })
    request = urllib.request.Request(f"{idp}/connect/authorize?{query}")
    opener = urllib.request.build_opener(_NoRedirect())
    try:
        with opener.open(request) as response:
            location = response.headers.get("Location", "")
    except urllib.error.HTTPError as error:
        location = error.headers.get("Location", "")
    assert "/Account/Login" in location, f"the identity provider knows the API's login client ({location[:80]})"


def test_smoke() -> None:
    run(API, RUNNER, IDP)


if __name__ == "__main__":
    run(sys.argv[1].rstrip("/") if len(sys.argv) > 1 else API, RUNNER, IDP)
    print("ok")
