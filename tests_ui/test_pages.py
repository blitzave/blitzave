"""Check 5: every page the router knows, on the made-up household a new
folder opens on, drawn in light and dark at a laptop and an iPad size. Each
must draw its main content and raise no console error (conftest.py)."""

import os

import pytest
from conftest import SERVICE, ask
from playwright.sync_api import expect

from blitzave.store import db, users

LOOKS = {
    "laptop-light": {"viewport": {"width": 1280, "height": 800}, "color_scheme": "light"},
    "laptop-dark": {"viewport": {"width": 1280, "height": 800}, "color_scheme": "dark"},
    "ipad-light": {"viewport": {"width": 1180, "height": 820}, "color_scheme": "light"},
    "ipad-dark": {"viewport": {"width": 1180, "height": 820}, "color_scheme": "dark"},
}

# Each route in js/router.js, and one stable thing that shows it drew.
# {account} and {goal} are filled in from what the Demo household has.
PAGES = {
    "/onboarding": "#ob-h1",
    "/home": "h1.home-headline",
    "/accounts": ".group-head h2",
    "/accounts/{account}": ".detail-name",
    "/transactions": ".tx",
    "/categories": ".budget",
    "/categories?view=totals": ".total-row",
    "/categories?view=tags": ".total-row",
    "/recurring": ".lede",
    "/savings": ".lead .fig",
    "/savings/new": "#goal-name",
    "/savings/{goal}": "#goal-name",
    "/settings": ".set-row",
}


@pytest.mark.parametrize("browser_context_args", LOOKS.values(), ids=LOOKS, indirect=True)
@pytest.mark.parametrize("route", PAGES)
def test_the_page_draws(page, watch, engine, route, browser_context_args):
    path = route.format(
        account=ask("/api/accounts")[0]["id"],
        goal=ask("/api/goals")["accounts"][0]["goals"][0]["id"],
    )
    page.add_init_script("localStorage.setItem('bz.theme', 'auto')")  # light unless asked
    page.goto("/#" + path)
    expect(page.locator("html")).to_have_attribute("data-theme", browser_context_args["color_scheme"])
    expect(page.locator(PAGES[route]).first).to_be_visible()
    page.wait_for_load_state("networkidle")
    watch.check()


# ---- Recurring ----

def open_recurring(page):
    page.goto("/#/home")
    expect(page.locator("h1.home-headline")).to_be_visible()
    if page.viewport_size["width"] < 760:  # a phone keeps it behind the device button
        page.get_by_role("button", name="This device").click()
        page.get_by_role("menuitem", name="Recurring charges").click()
    else:
        page.get_by_role("navigation", name="Main").get_by_role("link", name="Recurring").click()
    expect(page.locator("#page-title")).to_have_text("Recurring")


def test_recurring_opens_from_the_sidebar_with_the_monthly_sentence(page, watch, engine):
    open_recurring(page)
    monthly = ask("/api/recurring")["monthly_display"]
    expect(page.locator(".lede")).to_have_text(
        f"About {monthly} a month in charges that repeat."
    )
    expect(page.locator(".rec")).to_have_count(len(ask("/api/recurring")["series"]))
    page.wait_for_load_state("networkidle")
    watch.check()


def test_recurring_says_so_quietly_when_a_price_moved(page, watch, engine):
    change = next(s["price_change"] for s in ask("/api/recurring")["series"] if s["price_change"])
    open_recurring(page)
    streamly_row(page).locator(".rec-line").click()  # said inside the row, one tap down
    line = page.locator(".rec-change")
    expect(line).to_have_count(1)
    expect(line).to_be_visible()
    expect(line).to_contain_text(f"Went from {change['from_display']} to {change['to_display']} in ")
    watch.check()


def streamly():
    return next(s for s in ask("/api/recurring")["series"] if "streamly" in s["merchant"].lower())


def streamly_row(page):
    return page.locator(".rec", has_text="Streamly")


def test_a_recurring_row_opens_in_place_to_every_charge(page, watch, engine):
    charges = streamly()["charges"]
    open_recurring(page)
    button = streamly_row(page).locator(".rec-line")
    list_ = streamly_row(page).locator(".rec-more")
    expect(button).to_have_attribute("aria-expanded", "false")
    expect(list_).to_be_hidden()
    button.click()
    expect(button).to_have_attribute("aria-expanded", "true")
    items = list_.locator("li")
    expect(items).to_have_count(len(charges))
    # Newest first, so the new price leads and the old one follows.
    expect(items.first.locator("b")).to_have_text("$17.99")
    expect(items.last.locator("b")).to_have_text("$15.49")
    assert charges[0]["amount_display"] == "$17.99"
    assert any(c["amount_display"] == "$15.49" for c in charges)
    dates = [d.strip() for d in items.locator("span").all_text_contents()]
    assert len(set(dates)) == len(dates)
    assert dates[0] == page.evaluate(
        # This year's dates leave the year out; an older one says it.
        "iso => { const [y, m, d] = iso.split('-').map(Number);"
        " const year = y === new Date().getFullYear() ? {} : { year: 'numeric' };"
        " return new Date(y, m - 1, d).toLocaleDateString(undefined, { month: 'short', day: 'numeric', ...year }); }",
        charges[0]["purchased_on"],
    )
    # Each row opens by itself.
    other = page.locator(".rec").filter(has_not_text="Streamly").first
    expect(other.locator(".rec-line")).to_have_attribute("aria-expanded", "false")
    button.click()
    expect(button).to_have_attribute("aria-expanded", "false")
    expect(list_).to_be_hidden()
    watch.check()


def test_a_recurring_row_opens_from_the_keyboard(page, watch, engine):
    open_recurring(page)
    button = streamly_row(page).locator(".rec-line")
    button.focus()
    page.keyboard.press("Enter")
    expect(button).to_have_attribute("aria-expanded", "true")
    expect(streamly_row(page).locator(".rec-more li")).to_have_count(len(streamly()["charges"]))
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
    expect(page.get_by_role("heading", name="BlitZave")).to_be_visible()
    # A Live folder with no bank connected opens on setup, so the page is one hash away.
    page.evaluate("location.hash = '#/recurring'")
    empty = page.locator(".empty-state")
    expect(empty).to_contain_text("Nothing repeats yet")
    expect(empty).to_contain_text("Charges that come at a steady rhythm show up here.")
    expect(page.locator(".lede")).to_have_count(0)
    watch.check()


@pytest.mark.parametrize(
    "browser_context_args", [{"viewport": {"width": 390, "height": 844}}], indirect=True
)
def test_recurring_fits_a_phone(page, watch, engine):
    open_recurring(page)
    expect(page.locator(".lede")).to_be_visible()
    wide = page.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth")
    assert not wide
    watch.check()


@pytest.mark.parametrize(
    "browser_context_args", [{"viewport": {"width": 390, "height": 844}}], indirect=True
)
def test_an_open_recurring_row_fits_a_phone(page, watch, engine):
    open_recurring(page)
    streamly_row(page).locator(".rec-line").click()
    expect(streamly_row(page).locator(".rec-more")).to_be_visible()
    wide = page.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth")
    assert not wide
    watch.check()


def test_accounts_names_what_was_left_out(page, watch, engine):
    """Demo never skips an account, so one is planted the way a sync leaves it."""
    conn = db.connect()
    try:
        users.update_meta(
            conn,
            users.get_or_create_user(conn),
            {"skipped_accounts": [
                {"name": "Roth IRA", "bank_name": "Fidelity"},
                {"name": "Mortgage", "bank_name": "Chase"},
            ]},
        )
    finally:
        conn.close()
    page.goto("/#/accounts")
    line = page.locator(".left-out")
    expect(line).to_have_text(
        "Left out: Roth IRA at Fidelity and Mortgage at Chase. "
        "BlitZave tracks checking, savings and credit card accounts."
    )
    watch.check()


def test_accounts_says_nothing_when_nothing_was_left_out(page, watch, engine):
    page.goto("/#/accounts")
    expect(page.locator(".group-head h2").first).to_be_visible()
    expect(page.locator(".left-out")).to_have_count(0)
    watch.check()


def _plant_a_guess(external_id="demo-chk-4821"):
    """Demo's accounts are never asked about, so one is flagged the way a
    first sync flags a new account."""
    conn = db.connect()
    try:
        conn.execute(
            "UPDATE accounts SET meta = json_set(meta, '$.job_guessed', json('true')) "
            "WHERE external_id = ?",
            (external_id,),
        )
        conn.commit()
    finally:
        conn.close()


def _group_titles(page):
    return page.locator(".group-head h2").all_inner_texts()


def test_accounts_asks_about_a_guessed_job_above_the_rest(page, watch, engine):
    _plant_a_guess()
    page.goto("/#/accounts")
    expect(page.locator(".group-head h2").first).to_have_text("Not sorted yet")
    asked = page.locator(".asked")
    expect(asked).to_have_count(1)
    expect(asked.locator(".asked-line p")).to_have_text(
        "Looks like checking. Is that right?"
    )
    watch.check()


def test_that_is_right_moves_the_account_to_its_group(page, watch, engine):
    _plant_a_guess()
    page.goto("/#/accounts")
    page.get_by_role("button", name="That's right").click()
    expect(page.locator(".asked-line")).to_have_count(0)
    assert "Not sorted yet" not in _group_titles(page)
    page.reload()
    expect(page.locator(".group-head h2").first).to_be_visible()
    expect(page.locator(".asked-line")).to_have_count(0)
    assert "Not sorted yet" not in _group_titles(page)
    watch.check()


def test_change_it_asks_what_it_is_for_and_saving_answers(page, watch, engine):
    _plant_a_guess()
    page.goto("/#/accounts")
    page.get_by_role("button", name="Change it").click()
    sheet = page.get_by_role("dialog")
    expect(sheet).to_contain_text("for?")
    sheet.locator("label", has=page.locator("input[value=savings]")).click()
    sheet.get_by_role("button", name="Save").click()
    expect(page.locator(".asked-line")).to_have_count(0)
    assert "Not sorted yet" not in _group_titles(page)
    watch.check()


def test_accounts_has_no_not_sorted_group_when_nothing_is_guessed(page, watch, engine):
    page.goto("/#/accounts")
    expect(page.locator(".group-head h2").first).to_be_visible()
    assert "Not sorted yet" not in _group_titles(page)
    watch.check()
