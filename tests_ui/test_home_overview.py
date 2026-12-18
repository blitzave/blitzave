"""Home's overview board: four figure tiles, then budgets, goals and the next
charges. Every string on the page must be the engine's own (conftest.py)."""

import os

from conftest import SERVICE, ask
from playwright.sync_api import expect

TILES = {
    "In checking and savings": ("cash_display", "#/accounts"),
    "Set aside for goals": ("saved_for_goals_display", "#/savings"),
    "On your cards": ("owed_display", "#/accounts"),
    "Spent this month": ("spent_display", "#/transactions"),
}


def open_home(page):
    page.goto("/#/home")
    expect(page.locator("h1.home-headline")).to_be_visible()
    page.wait_for_load_state("networkidle")
    expect(page.locator(".home-card").first).to_be_visible()


def test_the_four_tiles_show_the_engines_own_figures(page, watch, engine):
    home = ask("/api/home")
    open_home(page)
    tiles = page.locator("a.home-tile")
    expect(tiles).to_have_count(4)
    for label, (key, href) in TILES.items():
        tile = page.locator("a.home-tile", has_text=label)
        expect(tile.locator(".home-tile-figure")).to_have_text(home[key])
        expect(tile).to_have_attribute("href", href)
    watch.check()


def test_a_phone_shows_the_tiles_two_by_two(page, watch, engine):
    """At phone width the four figures sit two to a row, each figure whole."""
    page.set_viewport_size({"width": 390, "height": 844})
    open_home(page)
    boxes = page.locator("a.home-tile").evaluate_all(
        """tiles => tiles.map(t => {
            const box = t.getBoundingClientRect();
            const figure = t.querySelector('.home-tile-figure');
            return {top: Math.round(box.top), whole: figure.scrollWidth <= figure.clientWidth + 1};
        })"""
    )
    assert boxes[0]["top"] == boxes[1]["top"], "the first two tiles aren't side by side"
    assert boxes[2]["top"] == boxes[3]["top"] > boxes[0]["top"]
    assert all(b["whole"] for b in boxes), "a figure is cut off"
    watch.check()


def test_a_tile_with_no_figure_is_left_out(page, watch, engine, tmp_path_factory):
    from blitzave import host
    from blitzave.store import db

    # An empty Live folder has no cards, no savings and no checking account.
    host.stop()
    folder = tmp_path_factory.mktemp("empty")
    os.environ["BLITZAVE_HOME"] = str(folder)
    db.connect().close()
    host.start(folder, SERVICE, keychain_in_folder=True)
    assert ask("/api/profile")["name"] == "live"
    home = ask("/api/home")
    missing = [k for k, _ in TILES.values() if home[k] is None]
    assert missing, "this folder should have a figure the engine leaves out"
    page.goto("/")
    expect(page.locator(".onboarding-brand-name")).to_be_visible()
    # A Live folder with no bank connected opens on setup, so Home is one hash away.
    page.evaluate("location.hash = '#/home'")
    expect(page.locator("h1.home-headline")).to_be_visible()
    shown = [label for label, (key, _) in TILES.items() if home[key] is not None]
    expect(page.locator("a.home-tile")).to_have_count(len(shown))
    for label, (key, _) in TILES.items():
        expect(page.locator("a.home-tile", has_text=label)).to_have_count(
            0 if home[key] is None else 1
        )
    watch.check()


def percent(style):
    """'width: 83.3%' -> 83.3"""
    return float(style.split(":")[1].strip().rstrip("%;"))


def card(page, title):
    return page.locator("section.home-card", has=page.locator("h2", has_text=title))


def test_the_budgets_card_lists_five_most_spent_first(page, watch, engine):
    home = ask("/api/home")
    month = home["date"][:8]
    summary = ask(f"/api/categories/summary?start={month}01&end={month}31")
    budgeted = [c for c in summary["categories"] if c["kind"] == "expense" and c["budget_cents"]]
    assert len(budgeted) > 5, "the Demo should have more budgets than the card shows"
    expected = sorted(budgeted, key=lambda c: -c["spent_cents"])[:5]
    open_home(page)
    rows = card(page, "This month's budgets").locator("a.home-row")
    expect(rows).to_have_count(5)
    for i, c in enumerate(expected):
        row = rows.nth(i)
        expect(row.locator(".home-name")).to_have_text(c["name"])
        expect(row.locator(".home-amount")).to_have_text(f"{c['spent_display']} of {c['budget_display']}")
    spent = [r["spent_cents"] for r in expected]
    assert spent == sorted(spent, reverse=True)
    # The bar's fill and its month marker are the engine's percents, never past the track.
    first = rows.first
    fill = first.locator(".home-bar b").get_attribute("style")
    assert percent(fill) == min(expected[0]["budget_used_percent"], 100)
    assert percent(first.locator(".home-marker").get_attribute("style")) == expected[0]["month_elapsed_percent"]
    expect(first.locator(".home-bar")).to_have_attribute("aria-hidden", "true")
    watch.check()


def test_the_goals_card_leaves_out_done_goals_and_milestone_parts(page, watch, engine):
    goals = ask("/api/goals")
    single = [
        g for a in goals["accounts"] for g in a["goals"]
        if g["state"] != "done" and g["milestone_id"] is None
    ]
    milestones = [m for m in goals["milestones"] if m["state"] != "done"]
    names = [g["name"] for g in single + milestones][:5]
    open_home(page)
    rows = card(page, "Goals").locator("a.home-row")
    expect(rows).to_have_count(len(names))
    for i, name in enumerate(names):
        expect(rows.nth(i).locator(".home-name")).to_have_text(name)
    watch.check()


def test_coming_up_is_in_date_order_and_none_is_past(page, watch, engine):
    home = ask("/api/home")
    recurring = ask("/api/recurring")
    upcoming = sorted(
        (s for s in recurring["series"] if s["active"] and s["next_on"] and s["next_on"] >= home["date"]),
        key=lambda s: s["next_on"],
    )[:4]
    assert len(upcoming) >= 2
    open_home(page)
    section = card(page, "Coming up")
    rows = section.locator("a.home-row")
    expect(rows).to_have_count(len(upcoming))
    dates = []
    for i, s in enumerate(upcoming):
        row = rows.nth(i)
        expect(row.locator(".home-name")).to_have_text(s["merchant"])
        expect(row.locator(".home-amount")).to_have_text(s["amount_display"])
        dates.append(row.locator("time").get_attribute("datetime"))
    assert dates == [s["next_on"] for s in upcoming]
    assert dates == sorted(dates)
    assert all(d >= home["date"] for d in dates)
    expect(section.locator(".home-note")).to_have_text(
        f"About {recurring['monthly_display']} a month repeats."
    )
    watch.check()


def test_each_card_links_to_its_page(page, watch, engine):
    open_home(page)
    for title, text, href in [
        ("This month's budgets", "All", "#/categories"),
        ("Goals", "All", "#/savings"),
        ("Coming up", "Recurring", "#/recurring"),
    ]:
        link = card(page, title).locator(".home-card-head a")
        expect(link).to_have_text(text)
        expect(link).to_have_attribute("href", href)
    card(page, "Coming up").locator(".home-card-head a").click()
    expect(page.locator("p.recurring-lede")).to_be_visible()
    page.wait_for_load_state("networkidle")
    watch.check()


def test_a_charge_already_past_is_not_coming_up(page, watch, engine):
    """The Demo has nothing overdue, so one is planted in the engine's answer."""
    import json

    home = ask("/api/home")
    answer = ask("/api/recurring")
    late = answer["series"][0]
    late["next_on"] = "2020-01-01"
    page.route(
        "**/api/recurring",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(answer)
        ),
    )
    open_home(page)
    dates = card(page, "Coming up").locator("time").evaluate_all(
        "els => els.map(e => e.getAttribute('datetime'))"
    )
    assert dates and all(d >= home["date"] for d in dates)
    assert "2020-01-01" not in dates
    watch.check()


def test_each_row_is_a_link_to_its_page(page, watch, engine):
    summary_cat = next(
        c for c in ask("/api/categories/summary?start=2026-12-01&end=2026-12-31")["categories"]
        if c["kind"] == "expense" and c["budget_cents"]
    )
    home = ask("/api/home")
    month = home["date"][:7]
    open_home(page)
    budget_row = card(page, "This month's budgets").locator("a.home-row").first
    assert budget_row.get_attribute("href").startswith("#/transactions?category=")
    assert f"month={month}" in budget_row.get_attribute("href")
    for title, href in [("Goals", "#/savings"), ("Coming up", "#/recurring")]:
        for row in card(page, title).locator("a.home-row").all():
            assert row.get_attribute("href") == href
    assert summary_cat["id"] is not None

    budget_row.click()
    expect(page.locator("h1.txns-page-title")).to_be_visible()
    assert page.evaluate("location.hash").startswith("#/transactions?category=")
    page.go_back()
    open_home(page)
    card(page, "Goals").locator("a.home-row").first.click()
    assert page.evaluate("location.hash") == "#/savings"
    page.go_back()
    open_home(page)
    card(page, "Coming up").locator("a.home-row").first.click()
    assert page.evaluate("location.hash") == "#/recurring"
    page.wait_for_load_state("networkidle")
    watch.check()


def test_the_ring_and_tiles_do_not_wait_for_the_board(page, watch, engine):
    import json

    answer = ask("/api/recurring")
    held = []
    # Hold /api/recurring until the test lets it go (sleeping in the handler
    # would freeze the page along with it).
    page.route("**/api/recurring", lambda route: held.append(route))
    page.goto("/#/home")
    expect(page.locator("h1.home-headline")).to_be_visible()
    expect(page.locator("a.home-tile")).to_have_count(4)
    expect(page.locator("a.home-tile").first).to_be_visible()
    expect(page.locator("section.home-card")).to_have_count(0)
    page.wait_for_timeout(300)
    assert held, "the board should be waiting on /api/recurring"
    held[0].fulfill(status=200, content_type="application/json", body=json.dumps(answer))
    expect(card(page, "Coming up")).to_be_visible()
    expect(card(page, "Goals")).to_be_visible()
    page.wait_for_load_state("networkidle")
    watch.check()
