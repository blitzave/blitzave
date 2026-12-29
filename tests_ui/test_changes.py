"""What a person changes: each is saved by the engine, and what can be undone is.
The journeys (test_journeys.py) cover filing one transaction, goals and restoring."""

import json
import re

from conftest import ORIGIN, ask
from playwright.sync_api import expect

from blitzave import host


def posted(page):
    page.goto("/#/transactions")
    expect(page.locator(".tx").first).to_be_visible()
    return page.locator(".tx").filter(has_not_text="Pending").filter(has=page.locator(".pick-chip"))


def tx(tx_id):
    return next(t for t in ask("/api/transactions?limit=500")["transactions"] if t["id"] == tx_id)


def eventually(page, check, timeout=4000):
    waited = 0
    while not check():
        assert waited < timeout, "never came true"
        page.wait_for_timeout(50)
        waited += 50


def pill(page):
    """The one line that says what just happened, with its Undo."""
    return page.locator("#pill")


def test_filing_a_transaction_can_be_undone(page, watch, engine):
    row = posted(page).first
    tx_id, before = row.get_attribute("data-tx"), row.locator(".pick-chip").inner_text()
    was = tx(tx_id)["categories"]
    new = "Shopping" if "Shopping" not in before else "Groceries"
    row.locator(".pick-chip").click()
    page.locator(".menu.is-open").get_by_role("menuitemradio", name=new).click()
    expect(pill(page)).to_contain_text(f"under {new}")
    assert tx(tx_id)["categories"] != was
    pill(page).get_by_role("button", name="Undo").click()
    expect(pill(page)).to_contain_text("Back the way it was")
    assert tx(tx_id)["categories"] == was
    expect(page.locator(f'.tx[data-tx="{tx_id}"] .pick-chip')).to_have_text(before)
    watch.check()


def test_a_transaction_can_be_split_and_tagged(page, watch, engine):
    row = posted(page).first
    tx_id = row.get_attribute("data-tx")
    row = page.locator(f'.tx[data-tx="{tx_id}"]')
    row.locator(".tx-open").click()
    row.get_by_role("button", name=re.compile("Add a tag|New tag")).click()
    page.keyboard.type("Holiday")
    page.keyboard.press("Enter")
    expect(row.locator(".tag[aria-pressed=true]")).to_have_text("Holiday")
    assert [t["name"] for t in tx(tx_id)["tags"]] == ["Holiday"]

    row.get_by_role("button", name="Split").click()
    expect(row.locator(".share")).to_have_count(2)
    save = row.get_by_role("button", name="Save the split")
    expect(save).to_be_disabled()  # the second part has no category yet
    row.get_by_label("Category", exact=True).nth(1).select_option(label="Gifts")
    row.get_by_label("Percent").nth(1).fill("40")
    expect(row.get_by_label("Percent").first).to_have_value("60")  # what's left
    save.click()
    expect(pill(page)).to_contain_text("Split")
    assert len(tx(tx_id)["categories"]) == 2
    watch.check()


def budget(page, name):
    return page.locator(".budget", has=page.locator(".name", has_text=re.compile(f"^{name}$")))


def groceries():
    return next(c for c in ask("/api/categories") if c["name"] == "Groceries")


def test_a_budget_steps_saves_and_can_be_undone(page, watch, engine):
    was = groceries()["budget_cents"]
    page.goto("/#/categories")
    row = budget(page, "Groceries")
    row.locator("[data-fold]").first.click()
    up = row.get_by_role("button", name="Raise the budget for Groceries")
    up.click()
    up.click()  # two quick taps are one change
    expect(pill(page)).to_contain_text("Groceries")
    eventually(page, lambda: groceries()["budget_cents"] == was + 2000)
    pill(page).get_by_role("button", name="Undo").click()
    eventually(page, lambda: groceries()["budget_cents"] == was)
    expect(pill(page)).to_contain_text("Groceries is back to")
    page.wait_for_load_state("networkidle")
    watch.check()


def test_a_new_category_joins_the_list(page, watch, engine):
    page.goto("/#/categories")
    page.get_by_role("button", name="New category").click()
    sheet = page.get_by_role("dialog")
    sheet.locator("#category-name").fill("Pottery")
    sheet.get_by_role("button", name="Add it").click()
    expect(page.locator("#app-content")).to_contain_text("Pottery")
    assert "Pottery" in [c["name"] for c in ask("/api/categories")]
    watch.check()


def test_a_sheet_closes_with_escape_and_from_outside(page, watch, engine):
    page.goto("/#/savings")
    for close in (lambda: page.keyboard.press("Escape"), lambda: page.mouse.click(30, 30)):
        page.get_by_role("link", name="New goal").click()
        expect(page.locator("#goal-name")).to_be_focused()
        close()
        expect(page.locator("#goal-name")).to_be_hidden()
        expect(page).to_have_url(re.compile("#/savings$"))
    page.wait_for_load_state("networkidle")
    watch.check()


def test_a_goal_can_be_edited(page, watch, engine):
    home = next(a for a in ask("/api/goals")["accounts"] if len(a["goals"]) > 1)
    goal = next(g for g in home["goals"] if g["name"] == "Japan trip")
    page.goto(f"/#/savings/{goal['id']}")
    page.locator("#goal-amount").fill("9000")
    page.locator("#goal-save").click()
    expect(page.locator("#goal-name")).to_be_hidden()
    now = [g for a in ask("/api/goals")["accounts"] for g in a["goals"] if g["id"] == goal["id"]]
    assert now[0]["budget_cents"] == 900000
    page.wait_for_load_state("networkidle")
    watch.check()


def test_an_account_is_renamed_in_its_row(page, watch, engine):
    page.goto("/#/accounts")
    row = page.locator("[data-acct]").first
    account = row.get_attribute("data-acct")
    row.hover()
    row.get_by_role("button", name=re.compile("^More for")).click()
    page.get_by_role("menuitem", name="Rename").click()
    page.keyboard.type("Day to day")
    page.keyboard.press("Enter")
    expect(page.locator(f'[data-acct="{account}"] .name')).to_have_text("Day to day")
    assert next(a for a in ask("/api/accounts") if a["id"] == account)["name"] == "Day to day"
    page.wait_for_load_state("networkidle")
    watch.check()


# ---- Setup ----

def start_setup(page):
    page.goto("/#/home")
    page.get_by_role("button", name="connect your bank").click()
    page.get_by_role("button", name="Get started").click()
    expect(page.get_by_role("heading", name="Connect your bank")).to_be_focused()


def answers(page, path, body, status=200):
    """The engine's answer stood in for: nothing here can reach a bank."""
    page.route(f"**{path}", lambda route: route.fulfill(
        status=status, content_type="application/json", body=json.dumps(body),
    ) if route.request.method != "GET" else route.fallback())


def test_setup_links_to_where_the_token_comes_from(page, watch, engine):
    create = "https://bridge.simplefin.org/simplefin/create"
    page.context.route("https://bridge.simplefin.org/**", lambda route: route.fulfill(
        content_type="text/html", body="<title>SimpleFIN, stood in for</title>"))
    start_setup(page)
    page.locator("#setup-token").fill("half-typed")
    with page.expect_popup() as opened:
        page.get_by_role("link", name="Get a setup token from SimpleFIN").click()
    assert opened.value.url == create
    assert opened.value.evaluate("[window.opener, document.referrer]") == [None, ""]
    # Setup waits where it was, for the token they come back with.
    expect(page.get_by_role("heading", name="Connect your bank")).to_be_visible()
    expect(page.locator("#setup-token")).to_have_value("half-typed")
    watch.check()


def test_setup_asks_for_a_token_before_it_connects(page, watch, engine):
    start_setup(page)
    page.get_by_role("button", name="Connect", exact=True).click()
    expect(page.get_by_role("alert").filter(has_text="Paste your setup token to continue.")).to_be_visible()
    expect(page.locator("#setup-token")).to_be_focused()
    page.get_by_role("button", name="Back").click()
    page.get_by_role("button", name="Back to Demo").click()
    expect(page.locator("h1.home-headline")).to_be_visible()
    page.wait_for_load_state("networkidle")
    watch.check()


def test_setup_from_a_token_to_home(page, watch, engine):
    asked = []
    page.route("**/app/updates", lambda route: route.fulfill(
        status=200, content_type="application/json",
        body=json.dumps({"works": True, "automatic": True, "told": bool(asked), "news": False, "ready": None})))
    page.route("**/app/updates/*", lambda route: (
        asked.append(route.request.url.rsplit("/", 1)[1]),
        route.fulfill(status=200, content_type="application/json", body="{}")))
    answers(page, "/api/connect", {})
    answers(page, "/api/sync", {"accounts": 8, "transactions": 301, "last_synced_at": None})
    start_setup(page)
    page.locator("#setup-token").fill("a-made-up-token")
    page.get_by_role("button", name="Connect", exact=True).click()
    expect(page.get_by_role("heading", name="Everything's in")).to_be_visible()
    expect(page.locator('[data-page="3"]')).to_contain_text("8 accounts, 301 transactions.")
    assert page.locator("#setup-token").input_value() == ""  # not left lying in the page
    page.get_by_role("button", name="Continue").click()

    # A tap turns an account's type to the next one, and the engine keeps it.
    first = page.locator(".ob-row").first
    account = first.get_attribute("data-id")
    expect(first.locator("[data-type]")).to_have_text("Checking")
    first.locator("[data-type]").click()
    expect(first.locator("[data-type]")).to_have_text("Savings")
    eventually(page, lambda: next(a for a in ask("/api/accounts") if a["id"] == account)["asset_type"] == "savings")
    page.get_by_role("button", name="Continue").click()

    expect(page.get_by_role("heading", name="You're set")).to_be_visible()
    # Inside the app, the app keeps itself up to date: it isn't asked.
    expect(page.get_by_text("Check for updates?")).to_be_hidden()
    # It is told, though, before the app first looks (app/src/updates.rs).
    expect(page.get_by_text("BlitZave keeps itself up to date")).to_be_visible()
    eventually(page, lambda: asked == ["told"])
    page.get_by_role("button", name="Take me in").click()
    expect(page.locator("h1.home-headline")).to_be_visible()
    expect(page.locator(".side")).to_be_visible()
    expect(page.locator(".ob-flight")).to_have_count(0)
    page.wait_for_load_state("networkidle")
    watch.check()


def test_setup_says_so_calmly_when_the_first_sync_fails(page, watch, engine):
    answers(page, "/api/connect", {})
    answers(page, "/api/sync", {"detail": "could not reach SimpleFIN"}, status=502)
    watch.allow_api_errors()
    start_setup(page)
    page.locator("#setup-token").fill("a-made-up-token")
    page.get_by_role("button", name="Connect", exact=True).click()
    expect(page.get_by_role("heading", name="That didn't go through")).to_be_visible()
    expect(page.locator('[data-page="3"]')).to_contain_text("Could not reach SimpleFIN.")
    expect(page.get_by_role("button", name="Try again")).to_be_enabled()


# ---- Goals in line ----

def line(page):
    """The goals sharing an account, in the order they fill."""
    return [g["name"] for a in ask("/api/goals")["accounts"] if len(a["goals"]) > 1 for g in a["goals"]]


def test_goals_change_places_by_keyboard_and_by_dragging(page, watch, engine):
    was = line(page)
    assert was[1:3] == ["Japan trip", "New bike"]
    page.goto("/#/savings")
    grip = page.get_by_role("button", name="Move New bike")
    grip.focus()
    page.keyboard.press("ArrowUp")
    eventually(page, lambda: line(page)[1:3] == ["New bike", "Japan trip"])
    expect(grip).to_be_focused()  # so the next press moves it again

    grip.scroll_into_view_if_needed()
    page.wait_for_load_state("networkidle")
    box, other = grip.bounding_box(), page.get_by_role("button", name="Move Japan trip").bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x, (y + other["y"]) / 2, steps=4)
    page.mouse.move(x, other["y"] + other["height"], steps=6)
    page.mouse.up()
    eventually(page, lambda: line(page) == was)
    page.wait_for_load_state("networkidle")
    watch.check()


def test_a_goal_is_deleted_only_after_being_asked(page, watch, engine):
    goal = next(g for a in ask("/api/goals")["accounts"] for g in a["goals"] if g["name"] == "New bike")
    page.goto(f"/#/savings/{goal['id']}")
    page.locator("#goal-delete").click()
    sheet = page.get_by_role("dialog")
    expect(sheet).to_contain_text("Delete New bike? The money stays in its account; only the goal goes.")
    assert "New bike" in line(page)
    sheet.get_by_role("button", name="Delete").click()
    expect(page.locator("#goal-name")).to_be_hidden()
    assert "New bike" not in line(page)
    page.wait_for_load_state("networkidle")
    watch.check()


# ---- Linked pairs ----

def test_a_linked_pair_can_be_taken_apart_and_linked_again(page, watch, engine):
    page.goto("/#/transactions")
    row = page.locator(".tx", has_text="Card payment").first
    row.locator(".tx-open").click()
    pairs = len(ask("/api/transfers"))
    row.get_by_role("button", name="Unlink").click()
    page.get_by_role("button", name="Unlink").last.click()  # asked once, where the button was
    expect(pill(page)).to_contain_text("Unlinked. Both sides count again")
    assert len(ask("/api/transfers")) == pairs - 1

    # Both sides are rows of their own now, and either one can find the other.
    side = page.locator(".tx").filter(has=page.locator(".pick-chip.is-blank")).first
    side.locator(".tx-open").click()
    side.get_by_role("button", name="Find its other side").click()
    side.locator("[data-other]").first.click()
    expect(pill(page)).to_contain_text("Linked as a")
    assert len(ask("/api/transfers")) == pairs
    page.wait_for_load_state("networkidle")
    watch.check()


# ---- Deleting everything ----

def test_delete_everything_takes_two_steps_and_a_held_button(page, watch, engine):
    page.goto("/#/settings")
    page.get_by_role("button", name="Delete all my data").click()
    card = page.locator("[data-your-data]")
    expect(card).to_contain_text("It can't be undone.")
    expect(card.get_by_role("link", name="Export your data")).to_be_visible()  # offered first
    hold = card.get_by_role("button", name="Hold to delete everything")
    hold.click()  # a tap isn't enough
    page.wait_for_timeout(300)
    expect(hold).to_be_enabled()
    assert ask("/api/transactions?limit=1")["transactions"]
    card.get_by_role("button", name="Cancel").click()
    expect(hold).to_be_hidden()
    page.wait_for_load_state("networkidle")
    watch.check()


def test_the_tags_tab_shows_where_each_tag_was_filed(page, watch, engine):
    page.goto("/#/categories")
    page.get_by_role("radio", name="Tags").click()
    assert page.url.endswith("#/categories?view=tags")
    treats = page.locator(".total-row", has_text="Treats")
    fold = treats.locator("[data-fold]")
    expect(fold).to_have_attribute("aria-expanded", "false")
    fold.click()
    [api] = [t for t in ask("/api/tags/summary") if t["name"] == "Treats"]
    for part in api["categories"]:
        line = treats.locator("li", has_text=part["name"])
        expect(line).to_contain_text(part["total_display"])
    treats.get_by_role("link").first.click()
    expect(page.locator("#page-title")).to_have_text("Transactions")
    expect(page.locator(".tx").first).to_be_visible()
    page.wait_for_load_state("networkidle")
    watch.check()


def test_a_category_in_totals_lists_its_tags(page, watch, engine):
    page.goto("/#/categories?view=totals")
    dining = page.locator(".total-row", has_text="Dining out")
    dining.locator("[data-fold]").click()
    expect(dining).to_contain_text("Tags in here")
    expect(dining.locator("li", has_text="Treats")).to_be_visible()
    transport = page.locator(".total-row", has_text="Transport")
    transport.locator("[data-fold]").click()
    expect(transport.get_by_role("link").first).to_be_visible()
    expect(transport).not_to_contain_text("Tags in here")
    page.wait_for_load_state("networkidle")
    watch.check()


def test_with_no_tags_the_tab_says_what_they_are_for(page, watch, engine):
    for tag in ask("/api/tags"):
        status, _, _ = host.handle("DELETE", f"{ORIGIN}/api/tags/{tag['id']}", [("origin", ORIGIN)], b"")
        assert status == 204
    page.goto("/#/categories?view=tags")
    expect(page.locator(".empty-state")).to_contain_text("Tags group things your way")
    page.get_by_role("link", name="Open Transactions").click()
    expect(page.locator(".tx").first).to_be_visible()
    page.wait_for_load_state("networkidle")
    watch.check()


def open_row(page, view, name):
    page.goto(f"/#/categories?view={view}")
    row = page.locator(".total-row", has_text=name)
    row.locator("[data-fold]").click()
    expect(row.locator(".trend svg path").first).to_be_attached()
    return row


def test_a_category_draws_its_months_budget_and_usual_pace(page, watch, engine):
    row = open_row(page, "totals", "Dining out")
    [dining] = [c for c in ask("/api/categories") if c["name"] == "Dining out"]
    trend = ask(f"/api/categories/{dining['id']}/trend")
    read = row.locator(".trend-read")
    expect(read).to_contain_text(f"so far: {trend['months'][-1]['total_display']}")
    expect(row.locator(".trend path.budget")).to_have_count(1)
    expect(row.locator(".trend-budget")).to_contain_text(trend["budget"]["monthly_display"])

    three, five = (row.get_by_role("button", name=n, exact=True) for n in ("3 months", "5 years"))
    average = trend["paces"][0]["usual"][-1]["display"]
    expect(three).to_have_attribute("aria-pressed", "true")
    expect(read).to_contain_text(f"3-month average {average}")
    three.click()
    expect(row.locator(".trend path.pace")).to_have_count(0)
    expect(read).not_to_contain_text("average")
    three.click()
    expect(row.locator(".trend path.pace")).to_have_count(1)
    expect(five).to_be_disabled()  # the household has months of history, not years

    # The arrow keys walk the months, and the line above says each one.
    row.locator(".trend-col").last.focus()
    page.keyboard.press("ArrowLeft")
    expect(read).to_contain_text(trend["months"][-2]["total_display"])

    # A new period changes the row's figures; the chart keeps its own months.
    page.get_by_role("radio", name="This year").click()
    expect(row.locator(".trend svg path").first).to_be_attached()
    page.wait_for_load_state("networkidle")
    watch.check()


def test_a_tag_stacks_its_categories_or_shows_its_total(page, watch, engine):
    row = open_row(page, "tags", "Treats")
    [treats] = [t for t in ask("/api/tags/summary") if t["name"] == "Treats"]
    expect(row.locator(".trend path.band")).to_have_count(len(treats["categories"]))
    expect(row.locator(".total-in .key").first).to_be_visible()
    row.get_by_role("radio", name="Total").click()
    expect(row.locator(".trend path.band")).to_have_count(0)
    expect(row.locator(".trend path.line").first).to_be_attached()
    expect(row.get_by_role("button", name="3 months", exact=True)).to_be_visible()
    expect(row.locator(".total-in .key").first).to_be_hidden()
    page.wait_for_load_state("networkidle")
    watch.check()


# ---- Months that run on ----

def month_of(page):
    return page.locator(".months-name").inner_text()


def scroll_to(page, el):
    el.evaluate("""(el) => { const s = document.getElementById("scroller");
        s.scrollTop += el.getBoundingClientRect().top - s.getBoundingClientRect().top - 90; }""")


def test_transactions_scroll_on_into_the_month_before(page, watch, engine):
    posted(page)
    this_month = month_of(page)
    blocks = page.locator("[data-month]")
    page.locator("#scroller").evaluate("(s) => { s.scrollTop = s.scrollHeight; }")
    expect(blocks.nth(1).locator(".tx").first).to_be_attached()
    days = [d.get_attribute("data-day") for d in page.locator("[data-day]").all()]
    assert days == sorted(set(days), reverse=True)  # one run of days, none twice

    scroll_to(page, blocks.nth(1))
    eventually(page, lambda: month_of(page) != this_month)
    expect(page.locator(".months")).to_be_in_viewport(ratio=1)  # it stays in reach
    scroll_to(page, blocks.nth(0))
    eventually(page, lambda: month_of(page) == this_month)

    # An arrow opens the month at the top, and it runs on from there.
    page.get_by_role("button", name="Month before").click()
    eventually(page, lambda: month_of(page) != this_month)
    expect(blocks.first.locator(".tx").first).to_be_in_viewport()
    page.get_by_role("button", name="Month after").click()
    eventually(page, lambda: month_of(page) == this_month)
    page.wait_for_load_state("networkidle")
    watch.check()


def test_an_arrow_opens_a_month_beside_its_filters(page, watch, engine):
    posted(page)
    this_month = month_of(page)
    page.get_by_role("button", name="Month before").click()
    eventually(page, lambda: month_of(page) != this_month)
    reading = month_of(page)
    page.get_by_role("button", name="Filters").click()
    expect(page.locator("[data-ask-bank]")).to_contain_text(reading.split()[0])
    expect(page.locator("[data-month]").first).to_have_attribute("data-month", re.compile(r"^\d{4}-\d{2}$"))
    assert month_of(page) == reading
    # Another order is about one month, so the list stops at its end.
    page.locator('[data-filter="sort"]').select_option("amount")
    expect(page.locator("[data-month]")).to_have_count(1)
    page.wait_for_load_state("networkidle")
    watch.check()


def test_the_list_ends_once_and_every_row_came(page, watch, engine):
    posted(page)
    end = page.locator("[data-end]")
    for _ in range(40):
        page.locator("#scroller").evaluate("(s) => { s.scrollTop = s.scrollHeight; }")
        page.wait_for_timeout(100)
        if "as far back" in end.inner_text():
            break
    expect(end).to_have_text("That's as far back as your transactions go.")
    ids = page.locator("[data-tx]").evaluate_all("(all) => all.map((el) => el.dataset.tx)")
    assert len(ids) == len(set(ids)) == ask("/api/transactions?limit=1&group_pairs=true")["total"]
    # A row far down files like any other, and nothing jumps.
    old = page.locator(".tx").filter(has=page.locator(".pick-chip")).last
    old.locator(".pick-chip").click()
    old.get_by_role("menuitemradio", name="Shopping").click()
    expect(old.locator(".pick-chip")).to_contain_text("Shopping")
    watch.check()


def test_a_month_box_opens_its_transactions(page, watch, engine):
    row = open_row(page, "tags", "Treats")
    boxes = row.locator(".cal-month")
    [treats] = [t for t in ask("/api/tags/summary") if t["name"] == "Treats"]
    expect(boxes).to_have_count(len(treats["months"]))
    expect(boxes.first).to_contain_text(treats["months"][-1]["total_display"])  # oldest first
    boxes.nth(-2).click()
    expect(page.locator("#page-title")).to_have_text("Transactions")
    expect(page.locator("[data-chosen]")).to_contain_text("Treats")
    expect(page.locator(".tx").first).to_be_visible()
    page.wait_for_load_state("networkidle")
    watch.check()
