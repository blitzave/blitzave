"""Check 5: every page the router knows, on the made-up household a new
folder opens on, drawn in light and dark at a laptop and an iPad size. Each
must draw its main content and raise no console error (conftest.py)."""

import pytest
from conftest import ask
from playwright.sync_api import expect

LOOKS = {
    "laptop-light": {"viewport": {"width": 1280, "height": 800}, "color_scheme": "light"},
    "laptop-dark": {"viewport": {"width": 1280, "height": 800}, "color_scheme": "dark"},
    "ipad-light": {"viewport": {"width": 1180, "height": 820}, "color_scheme": "light"},
    "ipad-dark": {"viewport": {"width": 1180, "height": 820}, "color_scheme": "dark"},
}

# Each route in js/router.js, and one stable thing that shows it drew.
# {account} and {goal} are filled in from what the Demo household has.
PAGES = {
    "/onboarding": ".onboarding-brand-name",
    "/home": "h1.home-headline",
    "/accounts": "h2.accounts-group-title",
    "/accounts/{account}": "h1.account-detail-name",
    "/transactions": ".txn-row",
    "/categories": "h2.section-title",
    "/savings": "h2.savings-section-title",
    "/savings/new": "#goal-name",
    "/savings/{goal}": "h1.savings-intro-title",
    "/settings": "h1.settings-intro-title",
}


@pytest.mark.parametrize("browser_context_args", LOOKS.values(), ids=LOOKS, indirect=True)
@pytest.mark.parametrize("route", PAGES)
def test_the_page_draws(page, watch, engine, route):
    path = route.format(
        account=ask("/api/accounts")[0]["id"],
        goal=ask("/api/goals")["accounts"][0]["goals"][0]["id"],
    )
    page.goto("/#" + path)
    expect(page.locator(PAGES[route]).first).to_be_visible()
    page.wait_for_load_state("networkidle")
    watch.check()
