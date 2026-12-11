"""Check a running management API end to end, without logging in: the console loads and the API refuses
anyone without a token. Logging in is covered by test_login.py, with real users.

Standard library only, so this also runs ad hoc with a bare python3:

    python3 test_smoke.py [http://localhost:8080]

Under `task demo-multitenant-e2e` it runs as a pytest test, against the containers that task started, with
E2E_API_URL and E2E_RUNNER_URL pointing at them.
"""

import os
import sys
import urllib.error
import urllib.request

API = os.environ.get("E2E_API_URL", "http://localhost:8080").rstrip("/")
RUNNER = os.environ.get("E2E_RUNNER_URL", "http://localhost:8001").rstrip("/")


def status(url: str) -> int:
    try:
        with urllib.request.urlopen(url) as response:
            return response.status
    except urllib.error.HTTPError as error:
        return error.code


def run(api: str, runner: str) -> None:
    assert status(f"{api}/") == 200, "the console loads"
    assert status(f"{api}/management/communities") == 401, "the API refuses anyone without a token"
    assert status(f"{runner}/demo/health") == 200, "the runner serves the community's API"


def test_smoke() -> None:
    run(API, RUNNER)


if __name__ == "__main__":
    run(sys.argv[1].rstrip("/") if len(sys.argv) > 1 else API, RUNNER)
    print("ok")
