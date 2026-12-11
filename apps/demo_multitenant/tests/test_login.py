"""Log in to the console in a real browser, through the dev identity provider, and land logged in.

Runs under `task demo-multitenant-e2e`, against the containers that task started (E2E_API_URL, default
http://localhost:8080). The dev identity provider's users all have the password `pwd`; this logs in as `admin`.
"""

import os

from playwright.sync_api import sync_playwright

API = os.environ.get("E2E_API_URL", "http://localhost:8080").rstrip("/")


def test_login_through_the_identity_provider() -> None:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        try:
            page.goto(f"{API}/console")
            # Sent to the identity provider to log in.
            page.wait_for_url("**/Account/Login**", timeout=15_000)
            page.fill('input[name="Input.Username"]', "admin")
            page.fill('input[name="Input.Password"]', "pwd")
            page.click('button:has-text("Login")')
            # Back at the console, the callback's code and state cleaned from the address.
            page.wait_for_function("location.pathname === '/console' && location.search === ''", timeout=15_000)
            page.wait_for_function(
                "document.querySelector('cofy-app')?.shadowRoot?.innerHTML.includes('wa-page')",
                timeout=15_000,
            )
            # The login's access token is what the API takes: who is logged in comes back.
            me_status = page.evaluate(
                """async () => {
                    const key = Object.keys(sessionStorage).find((k) => k.startsWith("oidc.user:"));
                    const token = JSON.parse(sessionStorage.getItem(key)).access_token;
                    const response = await fetch("/auth/me", { headers: { authorization: "Bearer " + token } });
                    return response.status;
                }"""
            )
            assert me_status == 200, "the API takes the login's access token"
        finally:
            browser.close()
