"""Check a running management API end to end, with the API keys the demo's seed data lists.

Usage: python3 smoke_test.py [http://localhost:8080]

The API has to run on the demo's seed data, with the runner serving the same data. Standard library only, so it runs
wherever Python does.
"""

import json
import sys
import urllib.error
import urllib.request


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


def check(description: str, condition: bool) -> None:
    print(f"{'ok  ' if condition else 'FAIL'} {description}")
    if not condition:
        raise SystemExit(1)


def main(api: str) -> None:
    check("the console loads", status(f"{api}/") == 200)
    check("the API refuses anyone without a token", status(f"{api}/management/communities") == 401)

    admin = "smoke-key"
    check("a client with grants is known", get_json(f"{api}/auth/me", admin)["name"] == "smoke")
    slugs = [community["slug"] for community in get_json(f"{api}/management/communities", admin)]
    check(f"it sees its communities ({', '.join(slugs)})", {"demo", "empty"} <= set(slugs))
    state = get_json(f"{api}/management/communities/demo/status", admin)["state"]
    check(f"the runner serves a community's saved settings ({state})", state == "live")

    check("a client without any grants is known", status(f"{api}/auth/me", "smoke-nobody-key") == 200)
    check(
        "a client without any grants is refused the communities",
        status(f"{api}/management/communities", "smoke-nobody-key") == 403,
    )


if __name__ == "__main__":
    main(sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://localhost:8080")
