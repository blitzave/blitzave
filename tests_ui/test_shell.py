"""The frame: the sidebar that folds to a rail, light and dark, and Goose, small in
the corner until it's asked. Goose never reaches a model here: the scripted one
the journeys use stands in."""

import re

import pytest
from playwright.sync_api import expect
from test_journeys import ScriptedModel, choose_a_model

from blitzave.sources import models

NAV = ["Home", "Savings", "Accounts", "Transactions", "Categories", "Recurring"]


def goose(page):
    """Goose in its corner, which is a button."""
    return page.get_by_role("button", name="Ask Goose about your money")


def nest(page):
    """The goose you see. It goes off with the bar; the button stays where it is."""
    return page.locator(".bird-nest")


def panel(page):
    return page.get_by_role("dialog", name="Goose")


def bar(page):
    """The input bar. It stands for "Goose is open": the dialog around it is
    only a frame with no box of its own."""
    return page.locator(".compose")


def eventually(page, check, timeout=3000):
    """Waits for check() to hold, for what a transition or a request settles."""
    waited = 0
    while not check():
        assert waited < timeout, "never came true"
        page.wait_for_timeout(50)
        waited += 50


def width_of(locator):
    return locator.evaluate("el => el.getBoundingClientRect().width")


def test_the_sidebar_folds_to_a_rail_and_keeps_its_names(page, watch):
    page.goto("/#/home")
    sidebar = page.locator(".side")
    expect(page.locator("h1.home-headline")).to_be_visible()
    open_width = width_of(sidebar)
    page.get_by_role("button", name="Collapse the sidebar").click()

    toggle = page.get_by_role("button", name="Expand the sidebar")
    expect(toggle).to_have_attribute("aria-expanded", "false")
    expect(page.locator("body")).to_have_class(re.compile("is-folded"))
    eventually(page, lambda: width_of(sidebar) < 100)  # past the width transition
    assert open_width > 200
    # The labels are gone from view, not from the page.
    for label in page.locator(".side .label").all():
        expect(label).to_have_css("opacity", "0")
    nav = page.get_by_role("navigation", name="Main")
    for name in NAV:
        link = nav.get_by_role("link", name=name)
        expect(link).to_have_attribute("title", name)
        eventually(page, lambda link=link: width_of(link) < 100)
    expect(nav.get_by_role("link", name="Home")).to_have_attribute("aria-current", "page")
    # And it opens again.
    toggle.click()
    expect(page.get_by_role("button", name="Collapse the sidebar")).to_have_attribute("aria-expanded", "true")
    expect(page.locator(".brand-name")).to_have_css("opacity", "1")
    watch.check()


def test_the_fold_is_remembered_across_a_reload(page, watch):
    page.goto("/#/home")
    page.get_by_role("button", name="Collapse the sidebar").click()
    assert page.evaluate("localStorage.getItem('bz.sidebar')") == "folded"
    page.wait_for_load_state("networkidle")
    page.reload()
    expect(page.get_by_role("button", name="Expand the sidebar")).to_be_visible()
    expect(page.locator(".brand-name")).to_have_css("opacity", "0")
    page.get_by_role("button", name="Expand the sidebar").click()
    assert page.evaluate("localStorage.getItem('bz.sidebar')") is None
    page.wait_for_load_state("networkidle")
    page.reload()
    expect(page.get_by_role("button", name="Collapse the sidebar")).to_be_visible()
    watch.check()


def test_the_fold_button_points_where_the_sidebar_will_go(page, watch):
    page.goto("/#/home")
    button = page.locator("#fold-side")
    expect(button.locator(".label")).to_have_text("Collapse")
    expect(button.locator(".ic")).to_have_css("rotate", "none")  # \u00ab
    button.click()
    expect(button).to_have_attribute("title", "Expand the sidebar")
    expect(button.locator(".ic")).to_have_css("rotate", "180deg")  # \u00bb
    watch.check()


def test_the_sidebar_meets_the_windows_edges_even_under_a_sheet(page, watch):
    page.goto("/#/home")
    expect(page.locator("h1.home-headline")).to_be_visible()
    size = page.viewport_size

    def meets_the_edges():
        box = page.locator(".side").bounding_box()
        return (box["x"], box["y"], box["height"]) == (0, 0, size["height"])

    assert meets_the_edges()
    page.goto("/#/savings/new")
    expect(page.get_by_role("dialog", name="Something you're saving toward")).to_be_visible()
    page.wait_for_timeout(800)  # past the sheet's spring
    assert meets_the_edges()
    watch.check()


def test_the_mark_leads_back_to_today(page, watch):
    mark = page.get_by_role("link", name="BlitZave, back to today")
    page.goto("/#/home")
    page.get_by_role("button", name="Show the details").click()
    expect(page.locator(".strip")).to_be_visible()
    # On Home, it puts the details away.
    mark.click()
    expect(page.locator(".strip")).to_be_hidden()
    # From another page, Home opens on the ring, even if its details were left open.
    page.get_by_role("button", name="Show the details").click()
    expect(page.locator(".strip")).to_be_visible()
    page.goto("/#/accounts")
    expect(page.locator(".group-head h2").first).to_be_visible()
    mark.click()
    expect(page.locator("h1.home-headline")).to_be_visible()
    expect(page.locator(".strip")).to_be_hidden()
    # Already there: the month plays once round the ring, then rests.
    mark.click()
    expect(page.locator(".ring.is-playing")).to_have_count(1)
    expect(page.locator(".ring.is-playing")).to_have_count(0)
    assert page.locator(".tick").evaluate_all("all => all.every((t) => !t.style.getPropertyValue('--s'))")
    watch.check()


def test_going_back_takes_the_sheet_with_its_page(page, watch):
    page.goto("/#/home")
    expect(page.locator("h1.home-headline")).to_be_visible()
    page.goto("/#/savings/new")
    sheet = page.get_by_role("dialog", name="Something you're saving toward")
    expect(sheet).to_be_visible()
    page.go_back()
    expect(page.locator("h1.home-headline")).to_be_visible()
    expect(sheet).to_be_hidden()
    assert page.evaluate("location.hash") == "#/home"
    watch.check()


def script_goose(monkeypatch, plan):
    model = ScriptedModel(plan)
    monkeypatch.setattr(models, "make_model", lambda *args: model)
    choose_a_model()
    return model


def middle(locator):
    box = locator.bounding_box()
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def drawn(page):
    """The goose, line for line, as it stands right now."""
    return nest(page).inner_html()


def settled(page):
    """Waits until the goose has stopped, and says how it's drawn then.

    It slows to a stop, so two looks alike aren't enough: the last steps are too
    small to see, and then it takes its exact place. Six alike, over 250 ms, are.
    """
    looks = []

    def still():
        looks.append(drawn(page))
        return len(looks) >= 6 and len(set(looks[-6:])) == 1

    page.wait_for_timeout(100)
    eventually(page, still)
    return looks[-1]


def beak_from(page, x, y):
    """How far the goose's beak is from a point in the window."""
    return page.locator("[data-beak]").evaluate(
        """(beak, [x, y]) => {
          const box = beak.getBoundingClientRect();
          return Math.hypot(Math.max(box.left - x, 0, x - box.right), Math.max(box.top - y, 0, y - box.bottom));
        }""",
        [x, y],
    )


def test_goose_is_small_in_the_corner_and_opens_into_a_bar(page, watch):
    page.goto("/#/home")
    expect(goose(page)).to_be_visible()
    window, home = page.viewport_size, goose(page).bounding_box()
    assert home["width"] == home["height"] < 60
    assert 0 < window["width"] - home["x"] - home["width"] <= 24
    assert 0 < window["height"] - home["y"] - home["height"] <= 24
    surface = page.locator(".goose-bar")
    expect(surface).to_be_hidden()

    # Across the middle of the page, with the goose at its left end.
    goose(page).click()
    column = middle(page.locator("#main"))[0]
    expect(surface).to_be_visible()
    eventually(page, lambda: width_of(surface) == 680 and abs(middle(surface)[0] - column) < 1)
    eventually(page, lambda: abs(nest(page).bounding_box()["x"] - surface.bounding_box()["x"] - 10) < 0.5)

    # And home again.
    page.keyboard.press("Escape")
    expect(surface).to_be_hidden()
    eventually(page, lambda: nest(page).bounding_box() == pytest.approx(home, abs=0.1))
    watch.check()


def test_goose_never_stands_on_an_amount(page, watch):
    page.goto("/#/transactions")
    expect(page.locator(".tx").first).to_be_visible()
    for width in (800, 1024, 1280, 1440, 1700):
        page.set_viewport_size({"width": width, "height": 800})
        page.wait_for_timeout(100)  # the corner is measured from the column's new width
        ends = page.locator("#app-content .num").evaluate_all(
            """all => Math.max(...all.map((el) => {
              const words = document.createRange();
              words.selectNodeContents(el);
              return words.getBoundingClientRect().right;
            }))"""
        )
        assert ends < goose(page).bounding_box()["x"], width
    watch.check()


def test_goose_moves_only_when_you_do(page, watch):
    page.goto("/#/home")
    expect(goose(page)).to_be_visible()
    page.mouse.move(400, 300)
    at_rest = drawn(page)
    page.wait_for_timeout(600)
    assert drawn(page) == at_rest

    # It looks up when the pointer comes near, holds that, and goes back.
    x, y = middle(goose(page))
    page.mouse.move(x - 80, y - 60)
    eventually(page, lambda: drawn(page) != at_rest)
    looking = settled(page)
    page.wait_for_timeout(300)
    assert drawn(page) == looking != at_rest
    page.mouse.move(400, 300)
    eventually(page, lambda: drawn(page) == at_rest)
    watch.check()


def test_goose_ruffles_takes_hold_of_the_pointer_and_lets_go(page, watch):
    page.goto("/#/home")
    x, y = middle(goose(page))
    page.mouse.move(x, y)
    feathers = page.locator(".bird-air path")
    expect(feathers).to_have_count(3)
    eventually(page, lambda: beak_from(page, x, y) < 3)

    # It stretches after you, out of its nest. What's under it is still the page's.
    pulled = (x - 28, y - 36)
    page.mouse.move(*pulled)
    eventually(page, lambda: beak_from(page, *pulled) < 3)
    assert not page.evaluate("([x, y]) => Boolean(document.elementFromPoint(x, y).closest('.goose'))", list(pulled))

    too_far = (x - 60, y - 60)
    page.mouse.move(*too_far)
    settled(page)
    assert beak_from(page, *too_far) > 20
    expect(feathers).to_have_count(0)  # none left lying about
    watch.check()


def test_with_reduced_motion_goose_is_simply_there(page, watch):
    page.emulate_media(reduced_motion="reduce")
    page.goto("/#/home")
    expect(goose(page)).to_be_visible()
    at_rest = drawn(page)
    page.mouse.move(*middle(goose(page)))
    page.wait_for_timeout(300)
    assert drawn(page) == at_rest
    expect(page.locator(".bird-air path")).to_have_count(0)
    # It still turns to the line you write on, all at once.
    goose(page).click()
    facing = drawn(page)
    page.wait_for_timeout(300)
    assert drawn(page) == facing != at_rest
    page.keyboard.press("Escape")
    assert drawn(page) == at_rest
    watch.check()


def test_goose_says_what_it_is_for_when_you_reach_for_it(page, watch):
    page.goto("/#/home")
    label = page.locator(".goose-tip")
    expect(label).to_be_hidden()
    goose(page).hover()
    expect(label).to_be_visible()
    expect(label).to_contain_text("Ask Goose about your money")
    expect(label).to_contain_text("K")
    label.click()  # it's part of the button
    expect(bar(page)).to_be_visible()

    # The focus coming home isn't reaching for it. Coming to it by keyboard is.
    page.mouse.move(400, 300)
    page.keyboard.press("Escape")
    expect(goose(page)).to_be_focused()
    expect(nest(page)).to_have_css("outline-style", "solid")
    page.wait_for_timeout(400)
    expect(label).to_be_hidden()
    goose(page).evaluate("el => { el.blur(); el.focus(); }")  # Safari's Tab passes buttons by
    expect(label).to_be_visible()
    watch.check()


def test_a_double_click_leaves_goose_open(page, watch):
    page.goto("/#/home")
    page.mouse.click(*middle(goose(page)))
    page.wait_for_timeout(200)  # as long as a person takes: the bar has left the corner by now
    page.mouse.down(click_count=2)
    page.mouse.up(click_count=2)
    page.wait_for_timeout(300)
    expect(bar(page)).to_be_visible()
    # A click there afterwards is a click outside, and leaves no ring behind.
    panel(page).locator(".goose-input").press_sequentially("Rent")
    page.wait_for_timeout(600)  # past the time a double click is given
    page.mouse.click(40, 300)
    expect(bar(page)).to_be_hidden()
    expect(goose(page)).to_be_focused()
    expect(nest(page)).to_have_css("outline-style", "none")
    watch.check()


def test_goose_works_on_it_only_while_you_watch(page, engine, watch, monkeypatch):
    script_goose(monkeypatch, {"intents": [{"intent": "show_transactions", "filter": {}}]})
    held = []
    page.route("**/api/goose", held.append)
    page.goto("/#/home")
    expect(goose(page)).to_be_visible()
    page.mouse.move(400, 300)
    at_rest = drawn(page)

    page.keyboard.press("Control+K")
    panel(page).locator(".asks button").first.click()
    eventually(page, lambda: held)
    page.wait_for_timeout(1000)  # it has read the question by now
    working = drawn(page)
    page.wait_for_timeout(200)
    assert drawn(page) != working
    # Sent home, it's a picture again, though the answer isn't in yet.
    page.keyboard.press("Escape")
    eventually(page, lambda: drawn(page) == at_rest)
    held[0].fallback()
    expect(page.locator(".goose-row").first).to_be_attached()  # there, for when it's opened again
    page.wait_for_timeout(300)
    assert drawn(page) == at_rest
    watch.check()


def test_goose_is_on_every_page_but_not_during_setup(page, watch):
    page.goto("/#/home")
    expect(goose(page)).to_be_visible()
    page.goto("/#/accounts")
    expect(page.locator(".group-head h2").first).to_be_visible()
    expect(goose(page)).to_be_visible()
    # Setup: the shell has no sidebar and no Goose, and the shortcut does nothing.
    page.goto("/#/onboarding")
    page.evaluate("window.__bz.startOnboarding()")
    expect(page.get_by_role("heading", name="BlitZave")).to_be_visible()
    expect(goose(page)).to_be_hidden()
    page.keyboard.press("Control+K")
    expect(bar(page)).to_be_hidden()
    watch.check()


def test_on_a_phone_the_places_are_tabs_and_goose_is_a_round_button(page, watch):
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto("/#/home")
    expect(page.locator("h1.home-headline")).to_be_visible()
    expect(page.locator(".side")).to_be_hidden()
    tabs = page.locator("#tabs a")
    expect(tabs).to_have_text(["Home", "Savings", "Accounts", "Transactions", "Categories"])
    # Goose keeps its name for a screen reader. There's no pointer to show a label to.
    box = goose(page).bounding_box()
    assert abs(box["width"] - box["height"]) < 2
    goose(page).hover()
    page.wait_for_timeout(400)
    expect(page.locator(".goose-tip")).to_be_hidden()
    # The rest is behind the device button.
    page.get_by_role("button", name="This device").click()
    page.get_by_role("menuitem", name="Recurring charges").click()
    expect(page.locator("#page-title")).to_have_text("Recurring")
    watch.check()


@pytest.mark.parametrize("browser_context_args", [{"color_scheme": "dark"}], ids=["dark-device"], indirect=True)
def test_it_opens_light_and_follows_the_device_only_when_asked(page, watch):
    html = page.locator("html")
    page.goto("/#/settings")
    expect(html).to_have_attribute("data-theme", "light")
    expect(page.get_by_role("radio", name="Light")).to_be_checked()
    page.get_by_role("radio", name="Like this device").click()
    expect(html).to_have_attribute("data-theme", "dark")
    page.wait_for_load_state("networkidle")
    page.reload()
    expect(html).to_have_attribute("data-theme", "dark")
    page.emulate_media(color_scheme="light")
    expect(html).to_have_attribute("data-theme", "light")
    watch.check()


def test_dark_is_one_choice_away_and_remembered(page, watch):
    page.goto("/#/home")
    page.locator(".side .me").click()
    page.get_by_role("menuitemcheckbox", name="Dark appearance").click()
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    page.wait_for_load_state("networkidle")
    page.reload()
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    page.goto("/#/settings")
    page.get_by_role("radio", name="Light").click()
    expect(page.locator("html")).to_have_attribute("data-theme", "light")
    watch.check()


@pytest.mark.parametrize("keys", ["Meta+K", "Control+K"])
def test_the_shortcut_opens_the_bar(page, engine, watch, monkeypatch, keys):
    script_goose(monkeypatch, {"intents": [{"intent": "show_transactions", "filter": {}}]})
    page.goto("/#/home")
    expect(goose(page)).to_be_visible()
    page.keyboard.press(keys)
    expect(bar(page)).to_be_visible()
    expect(panel(page).locator(".goose-input")).to_be_focused()
    expect(goose(page)).to_be_hidden()
    # Three starters above the bar, and no answer layer yet.
    expect(panel(page).locator(".asks button")).to_have_count(3)
    expect(panel(page).locator(".goose-layer")).to_be_hidden()
    watch.check()


def test_escape_and_a_click_outside_close_it_and_focus_returns(page, watch):
    page.goto("/#/home")
    goose(page).click()
    expect(bar(page)).to_be_visible()
    page.keyboard.press("Escape")
    expect(bar(page)).to_be_hidden()
    expect(goose(page)).to_be_focused()

    page.keyboard.press("Control+K")
    expect(bar(page)).to_be_visible()
    page.mouse.click(40, 300)  # on the page, outside the bar
    expect(bar(page)).to_be_hidden()
    expect(goose(page)).to_be_focused()
    watch.check()


def test_tab_stays_inside_the_open_bar(page, watch):
    page.goto("/#/home")
    goose(page).click()
    for _ in range(12):
        page.keyboard.press("Tab")
        assert page.evaluate("!!document.activeElement.closest('.goose-in')"), page.evaluate("document.activeElement.outerHTML.slice(0, 80)")
    for _ in range(12):
        page.keyboard.press("Shift+Tab")
        assert page.evaluate("!!document.activeElement.closest('.goose-in')"), page.evaluate("document.activeElement.outerHTML.slice(0, 80)")
    watch.check()


def test_asking_shows_the_answer_in_a_layer_above_the_bar(page, engine, watch, monkeypatch):
    model = script_goose(monkeypatch, {"intents": [{"intent": "show_transactions", "filter": {}}]})
    page.goto("/#/home")
    goose(page).click()
    panel(page).locator(".asks button").first.click()  # a starter asks it
    layer = panel(page).locator(".goose-layer")
    expect(layer).to_be_visible()
    expect(layer.locator(".goose-q")).to_have_text("How's my grocery spending?")
    expect(layer.locator(".goose-card").first).to_be_visible()
    assert model.asked == 1
    # The layer is above the bar, and the page behind it is dimmed.
    layer_box, bar_box = layer.bounding_box(), panel(page).locator(".compose").bounding_box()
    assert layer_box["y"] + layer_box["height"] <= bar_box["y"]
    expect(page.locator(".scrim")).to_be_visible()
    expect(layer.get_by_role("button", name="Model")).to_be_visible()
    # Typing a question works too.
    panel(page).locator(".goose-input").fill("Anything over $100?")
    panel(page).get_by_role("button", name="Send").click()
    expect(layer.locator(".goose-q")).to_have_text("Anything over $100?")
    eventually(page, lambda: model.asked > 1)
    page.keyboard.press("Escape")
    expect(bar(page)).to_be_hidden()
    watch.check()


def test_a_long_answer_scrolls_inside_the_layer(page, engine, watch, monkeypatch):
    script_goose(monkeypatch, {"intents": [{"intent": "show_transactions", "filter": {}}]})
    page.set_viewport_size({"width": 1280, "height": 700})
    page.goto("/#/home")
    goose(page).click()
    panel(page).locator(".goose-input").fill("Show me everything")
    panel(page).get_by_role("button", name="Send").click()
    layer = panel(page).locator(".goose-layer")
    expect(layer.locator(".goose-row").first).to_be_visible()
    box = layer.bounding_box()
    assert box["height"] <= 700 * 0.67
    page_scroll = page.evaluate("document.scrollingElement.scrollTop")
    body = layer.locator(".goose-body")
    assert body.evaluate("el => el.scrollHeight > el.clientHeight")
    body.evaluate("el => el.scrollTo(0, el.scrollHeight)")
    assert body.evaluate("el => el.scrollTop") > 0
    assert page.evaluate("document.scrollingElement.scrollTop") == page_scroll
    watch.check()


def test_without_a_model_the_layer_says_so(page, engine, watch):
    page.goto("/#/home")
    goose(page).click()
    layer = panel(page).locator(".goose-layer")
    expect(layer).to_contain_text("Goose needs a model first")
    expect(layer.get_by_role("link", name="Choose one in Settings")).to_be_visible()
    layer.get_by_role("button", name="Model").click()
    expect(bar(page)).to_be_hidden()
    expect(page).to_have_url(re.compile("#/settings"))
    watch.check()


FEEDBACK = "https://blitzave.github.io/blitzave/#feedback"


def opens_the_sites_form(link):
    """A link out, in the browser. The app has no form of its own to send from."""
    expect(link).to_be_visible()
    expect(link).to_have_attribute("href", FEEDBACK)
    expect(link).to_have_attribute("target", "_blank")
    expect(link).to_have_attribute("rel", "noopener noreferrer")


@pytest.mark.parametrize(
    "browser_context_args",
    [{"viewport": {"width": 1280, "height": 800}}, {"viewport": {"width": 390, "height": 844}}],
    ids=["laptop", "phone"],
    indirect=True,
)
def test_feedback_is_in_the_menu_and_in_settings(page, watch):
    page.goto("/#/settings")
    opens_the_sites_form(page.get_by_role("link", name="Contact the developer"))
    page.get_by_role("button", name="This device").click()
    opens_the_sites_form(page.get_by_role("menuitem", name="Send feedback"))
    watch.check()  # which also fails on any request that left the app
