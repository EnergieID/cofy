"""Log in to the console in a real browser, through the dev identity provider, and check what the
management API then lets the logged-in person do.

Runs under `task demo-multitenant-e2e`, against the containers that task started (E2E_API_URL, default
http://localhost:8080). The dev identity provider's users all have the password `pwd`: `admin` is a system
admin, `nobody` may log in but has no grants anywhere.
"""

import os

from playwright.sync_api import sync_playwright

API = os.environ.get("E2E_API_URL", "http://localhost:8080").rstrip("/")


def log_in(page, username: str) -> None:
    """Log *username* in at the identity provider, landing back on the console, logged in."""
    page.goto(f"{API}/console")
    page.wait_for_url("**/Account/Login**", timeout=15_000)
    page.fill('input[name="Input.Username"]', username)
    page.fill('input[name="Input.Password"]', "pwd")
    page.click('button:has-text("Login")')
    # Back at the console, the callback's code and state cleaned from the address.
    page.wait_for_function("location.pathname === '/console' && location.search === ''", timeout=15_000)
    page.wait_for_function(
        "document.querySelector('cofy-app')?.shadowRoot?.innerHTML.includes('wa-page')", timeout=15_000
    )


def api(page, path: str):
    """A GET of the management API as the person logged in on *page*, with their access token."""
    return page.evaluate(
        """async (path) => {
            const key = Object.keys(sessionStorage).find((k) => k.startsWith("oidc.user:"));
            const token = JSON.parse(sessionStorage.getItem(key)).access_token;
            const response = await fetch(path, { headers: { authorization: "Bearer " + token } });
            return { status: response.status, body: response.status === 200 ? await response.json() : null };
        }""",
        path,
    )


def test_admin_logs_in_and_sees_the_communities() -> None:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        try:
            log_in(page, "admin")

            me = api(page, "/auth/me")
            assert me["status"] == 200 and me["body"]["email"] == "admin@example.com", "the API takes the login's token"

            communities = api(page, "/management/communities")
            slugs = {community["slug"] for community in communities["body"]}
            assert {"demo", "empty"} <= slugs, f"the admin sees the communities ({', '.join(sorted(slugs))})"

            status = api(page, "/management/communities/demo/status")
            assert status["body"]["state"] == "live", "the runner serves the community's saved settings"
        finally:
            browser.close()


def test_user_without_grants_is_refused_the_communities() -> None:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        try:
            log_in(page, "nobody")

            me = api(page, "/auth/me")
            assert me["status"] == 200 and me["body"]["email"] == "nobody@example.com", "a user without grants is known"

            communities = api(page, "/management/communities")
            assert communities["status"] == 403, "a user without grants is refused the communities"
        finally:
            browser.close()
