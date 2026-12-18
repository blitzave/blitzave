"""Check 5: every page the router knows, on the made-up household a new
folder opens on, drawn in light and dark at a laptop and an iPad size. Each
must draw its main content and raise no console error (conftest.py)."""

import os

import pytest
from conftest import SERVICE, ask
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
    "/recurring": "p.recurring-lede",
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


# ---- Recurring ----

def open_recurring(page):
    page.goto("/#/home")
    expect(page.locator("h1.home-headline")).to_be_visible()
    page.locator(".sidebar a", has_text="Recurring").click()
    expect(page.locator("h1.topbar-title, .topbar-title").first).to_have_text("Recurring")


def test_recurring_opens_from_the_sidebar_with_the_monthly_sentence(page, watch, engine):
    open_recurring(page)
    monthly = ask("/api/recurring")["monthly_display"]
    expect(page.locator(".recurring-lede")).to_have_text(
        f"About {monthly} a month in charges that repeat."
    )
    expect(page.locator(".recurring-row")).to_have_count(len(ask("/api/recurring")["series"]))
    page.wait_for_load_state("networkidle")
    watch.check()


def test_recurring_says_so_quietly_when_a_price_moved(page, watch, engine):
    change = next(s["price_change"] for s in ask("/api/recurring")["series"] if s["price_change"])
    open_recurring(page)
    line = page.locator(".recurring-change")
    expect(line).to_have_count(1)
    expect(line).to_contain_text(f"Went from {change['from_display']} to {change['to_display']} in ")
    watch.check()


def test_recurring_with_nothing_repeating_says_so(page, watch, engine, new_engine, tmp_path_factory):
    from blitzave import host
    from blitzave.store import db

    # An empty Live folder: a database with no rows opens as Live.
    host.stop()
    folder = tmp_path_factory.mktemp("empty")
    os.environ["BLITZAVE_HOME"] = str(folder)
    db.connect().close()
    host.start(folder, SERVICE, keychain_in_folder=True)
    assert ask("/api/profile")["name"] == "live"
    page.goto("/")
    expect(page.locator(".onboarding-brand-name")).to_be_visible()
    # A Live folder with no bank connected opens on setup, so the page is one hash away.
    page.evaluate("location.hash = '#/recurring'")
    expect(page.locator(".recurring-empty")).to_have_text(
        "Nothing repeats yet. Charges that come at a steady rhythm show up here."
    )
    expect(page.locator(".recurring-lede")).to_have_count(0)
    watch.check()


@pytest.mark.parametrize(
    "browser_context_args", [{"viewport": {"width": 390, "height": 844}}], indirect=True
)
def test_recurring_fits_a_phone(page, watch, engine):
    open_recurring(page)
    expect(page.locator(".recurring-lede")).to_be_visible()
    wide = page.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth")
    assert not wide
    watch.check()


def test_a_recurring_row_opens_that_merchants_charges_and_clearing_returns_to_the_month(
    page, watch, engine
):
    streamly = next(s for s in ask("/api/recurring")["series"] if "STREAMLY" in s["merchant"])
    assert len(streamly["transaction_ids"]) > 1
    open_recurring(page)
    page.locator(".recurring-row a", has_text=streamly["merchant"]).click()
    expect(page.locator(".txns-page-title")).to_be_visible()

    rows = page.locator(".txn-row")
    expect(rows).to_have_count(len(streamly["transaction_ids"]))
    expect(page.locator(".txn-merchant-chip")).to_have_text(f"From {streamly['merchant']}")
    expect(page.locator(".txns-monthbar")).to_be_hidden()  # every month at once

    page.locator(".txn-clear-filters").click()
    expect(page.locator(".txn-merchant-chip")).to_have_count(0)
    expect(page.locator(".txns-monthbar .month-nav")).to_be_visible()
    expect(rows.first).to_be_visible()
    assert rows.count() != len(streamly["transaction_ids"])
    page.wait_for_load_state("networkidle")
    watch.check()
