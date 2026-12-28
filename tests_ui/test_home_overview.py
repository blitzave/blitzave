"""Home: the ring and its answer, and one tap down the details: four figures,
then budgets, goals and the next charges. Every string on the page must be the engine's own (conftest.py)."""

import os

import pytest
from conftest import SERVICE, ask
from playwright.sync_api import expect

TILES = {
    "Checking and savings": ("cash_display", "#/accounts"),
    "Set aside for goals": ("saved_for_goals_display", "#/savings"),
    "On your cards": ("owed_display", "#/accounts"),
    "Spent this month": ("spent_display", "#/transactions"),
}


def open_home(page):
    page.goto("/#/home")
    expect(page.locator("h1.home-headline")).to_be_visible()
    page.wait_for_load_state("networkidle")
    details = page.get_by_role("button", name="Show the details")
    if details.count():
        details.click()
    expect(page.locator(".panel").first).to_be_visible()
    settled(page)


def settled(page):
    """The ring has moved aside and the cards have arrived."""
    page.wait_for_function("() => !document.querySelector('.home').getAnimations({ subtree: true }).length")


def test_at_rest_home_is_the_answer_and_the_details_are_one_tap_down(page, watch, engine):
    home = ask("/api/home")
    page.goto("/#/home")
    expect(page.locator("h1.home-headline")).to_have_text(home["headline"])
    expect(page.locator(".tick")).to_have_count(home["days_in_month"])
    expect(page.locator(".strip")).to_be_hidden()
    expect(page.locator(".trio")).to_be_hidden()
    page.get_by_role("button", name="Show the details").click()
    expect(page.locator(".strip")).to_be_visible()
    expect(page.locator(".panel").first).to_be_visible()
    page.get_by_role("button", name="Hide the details").click()
    expect(page.locator(".strip")).to_be_hidden()
    page.wait_for_load_state("networkidle")
    watch.check()


def test_the_ring_reads_out_a_day(page, watch, engine):
    """From the keyboard: each day's figure is the engine's own."""
    home = ask("/api/home")
    page.goto("/#/home")
    dial = page.get_by_role("slider")
    dial.focus()
    page.keyboard.press("Home")
    first = home["daily_spending"][0]
    expect(page.locator("[data-day]")).to_have_text(f"{home['month_label']} {first['day']}")
    expect(page.locator(".disc-day .roll")).to_have_attribute("aria-label", first["spent_display"])
    page.wait_for_load_state("networkidle")
    watch.check()


def test_the_four_tiles_show_the_engines_own_figures(page, watch, engine):
    home = ask("/api/home")
    open_home(page)
    tiles = page.locator(".strip a")
    expect(tiles).to_have_count(4)
    for label, (key, href) in TILES.items():
        tile = page.locator(".strip a", has_text=label)
        expect(tile.locator(".fig")).to_have_text(home[key])
        expect(tile).to_have_attribute("href", href)
    watch.check()


def test_a_phone_shows_the_tiles_two_by_two(page, watch, engine):
    """At phone width the four figures sit two to a row, each figure whole."""
    page.set_viewport_size({"width": 390, "height": 844})
    open_home(page)
    boxes = page.locator(".strip a").evaluate_all(
        """tiles => tiles.map(t => {
            const box = t.getBoundingClientRect();
            const figure = t.querySelector('.fig');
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
    expect(page.get_by_role("heading", name="BlitZave")).to_be_visible()
    # A Live folder with no bank connected opens on setup, so Home is one hash away.
    page.evaluate("location.hash = '#/home'")
    expect(page.locator("h1.home-headline")).to_be_visible()
    shown = [label for label, (key, _) in TILES.items() if home[key] is not None]
    expect(page.locator(".strip a")).to_have_count(len(shown))
    for label, (key, _) in TILES.items():
        expect(page.locator(".strip a", has_text=label)).to_have_count(
            0 if home[key] is None else 1
        )
    watch.check()


def card(page, title):
    return page.locator("section.panel", has=page.locator("h2", has_text=title))


def test_the_budgets_card_lists_four_most_spent_first(page, watch, engine):
    home = ask("/api/home")
    month = home["date"][:8]
    summary = ask(f"/api/categories/summary?start={month}01&end={month}31")
    budgeted = [
        c for c in summary["categories"]
        # One used to the cent (rent, once it's paid) has nothing left to say on Home.
        if c["kind"] == "expense" and c["budget_cents"] and c["remaining_cents"]
    ]
    assert len(budgeted) > 4, "the Demo should have more budgets than the card shows"
    expected = sorted(budgeted, key=lambda c: -c["spent_cents"])[:4]
    open_home(page)
    rows = card(page, "Left to spend").locator("a.line-btn")
    expect(rows).to_have_count(4)
    for i, c in enumerate(expected):
        row = rows.nth(i)
        expect(row.locator(".name")).to_have_text(c["name"])
        word = "over" if c["remaining_cents"] < 0 else "of"
        expect(row.locator(".amt")).to_have_text(f"{c['remaining_magnitude_display']} {word} {c['budget_display']}")
    # The bar's fill and its month marker are the engine's percents, never past the track.
    def drawn(part, name):
        return float(rows.first.locator(f".meter {part}").evaluate("(el, name) => el.style.getPropertyValue(name)", name))
    assert drawn("b", "--v") == min(expected[0]["budget_used_percent"], 100)
    assert drawn("i", "--at") == expected[0]["month_elapsed_percent"]
    expect(rows.first.locator(".meter")).to_have_attribute("aria-hidden", "true")
    watch.check()


def test_the_goals_card_leaves_out_done_goals_and_milestone_parts(page, watch, engine):
    goals = ask("/api/goals")
    single = [
        g for a in goals["accounts"] for g in a["goals"]
        if g["state"] != "done" and g["milestone_id"] is None
    ]
    milestones = [m for m in goals["milestones"] if m["state"] != "done"]
    names = [g["name"] for g in single + milestones][:4]
    open_home(page)
    rows = card(page, "Goals").locator("a.line-btn")
    expect(rows).to_have_count(len(names))
    for i, name in enumerate(names):
        expect(rows.nth(i).locator(".name")).to_contain_text(name)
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
    rows = section.locator("a.line-btn")
    expect(rows).to_have_count(len(upcoming))
    dates = []
    for i, s in enumerate(upcoming):
        row = rows.nth(i)
        # Said in ordinary case: "STREAMLY MONTHLY" is "Streamly Monthly".
        shown = row.locator(".name").inner_text()
        assert s["merchant"].lower().startswith(shown.lower())
        expect(row.locator(".amt")).to_have_text(s["amount_display"])
        dates.append(row.locator("time").get_attribute("datetime"))
    assert dates == [s["next_on"] for s in upcoming]
    assert dates == sorted(dates)
    assert all(d >= home["date"] for d in dates)
    expect(section.locator(".panel-foot span")).to_have_text(
        f"About {recurring['monthly_display']} a month repeats."
    )
    watch.check()


def test_each_card_links_to_its_page(page, watch, engine):
    open_home(page)
    for title, text, href in [
        ("Left to spend", "All budgets", "#/categories"),
        ("Coming up", "Recurring", "#/recurring"),
    ]:
        link = card(page, title).locator(".panel-foot a")
        expect(link).to_have_text(text)
        expect(link).to_have_attribute("href", href)
    card(page, "Coming up").locator(".panel-foot a").click()
    expect(page.locator(".lede")).to_be_visible()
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
    budget_row = card(page, "Left to spend").locator("a.line-btn").first
    assert budget_row.get_attribute("href").startswith("#/transactions?category=")
    assert f"month={month}" in budget_row.get_attribute("href")
    for title, href in [("Goals", "#/savings"), ("Coming up", "#/recurring")]:
        for row in card(page, title).locator("a.line-btn").all():
            assert row.get_attribute("href") == href
    assert summary_cat["id"] is not None

    budget_row.click()
    expect(page.locator("#page-title")).to_be_visible()
    assert page.evaluate("location.hash").startswith("#/transactions?category=")
    page.go_back()
    open_home(page)
    card(page, "Goals").locator("a.line-btn").first.click()
    assert page.evaluate("location.hash") == "#/savings"
    page.go_back()
    open_home(page)
    card(page, "Coming up").locator("a.line-btn").first.click()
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
    expect(page.locator(".strip a")).to_have_count(4)
    page.get_by_role("button", name="Show the details").click()
    expect(page.locator(".strip a").first).to_be_visible()
    expect(page.locator("section.panel")).to_have_count(0)
    page.wait_for_timeout(300)
    assert held, "the board should be waiting on /api/recurring"
    held[0].fulfill(status=200, content_type="application/json", body=json.dumps(answer))
    expect(card(page, "Coming up")).to_be_visible()
    expect(card(page, "Goals")).to_be_visible()
    page.wait_for_load_state("networkidle")
    watch.check()


@pytest.mark.parametrize("size", [(1200, 768), (900, 568)], ids=["as it opens", "smallest"])
def test_words_and_figures_stay_whole_in_the_apps_window(page, watch, engine, size):
    """The app's window as it first opens, and as small as it goes: no name is broken inside a
    word, and no figure touches the edge of its tile."""
    page.set_viewport_size({"width": size[0], "height": size[1]})
    open_home(page)
    broken = page.locator(".panel .name").evaluate_all(
        """names => names.flatMap(name => {
            const text = name.firstChild, words = [...text.data.matchAll(/[^\\s-]+/g)];
            return words.filter(word => {
                const range = document.createRange();
                range.setStart(text, word.index);
                range.setEnd(text, word.index + word[0].length);
                return range.getClientRects().length > 1;
            }).map(word => word[0]);
        })"""
    )
    assert broken == []
    room = page.locator(".strip a").evaluate_all(
        """tiles => tiles.map(tile => {
            const range = document.createRange();
            range.selectNodeContents(tile.querySelector('.fig'));
            return tile.getBoundingClientRect().right - range.getBoundingClientRect().right;
        })"""
    )
    assert min(room) >= 12, f"room to the right of each figure: {room}"
    watch.check()
