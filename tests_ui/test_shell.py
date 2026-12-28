"""The frame: the sidebar that folds to a rail, light and dark, and Goose as a bar
at the foot of the page. Goose never reaches a model here: the scripted one
the journeys use stands in."""

import re

import pytest
from playwright.sync_api import expect
from test_journeys import ScriptedModel, choose_a_model

from blitzave.sources import models

NAV = ["Home", "Savings", "Accounts", "Transactions", "Categories", "Recurring"]


def pill(page):
    return page.get_by_role("button", name="Ask Goose about your money")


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


def test_the_pill_is_on_every_page_but_not_during_setup(page, watch):
    page.goto("/#/home")
    expect(pill(page)).to_be_visible()
    page.goto("/#/accounts")
    expect(page.locator(".group-head h2").first).to_be_visible()
    expect(pill(page)).to_be_visible()
    expect(pill(page)).to_contain_text("K")
    # Setup: the shell has no sidebar and no Goose, and the shortcut does nothing.
    page.goto("/#/onboarding")
    page.evaluate("window.__bz.startOnboarding()")
    expect(page.get_by_role("heading", name="BlitZave")).to_be_visible()
    expect(pill(page)).to_be_hidden()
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
    # Goose keeps its name for a screen reader, and drops the words and the key.
    box = pill(page).bounding_box()
    assert abs(box["width"] - box["height"]) < 2
    expect(pill(page).locator("kbd")).to_be_hidden()
    # The rest is behind the device button.
    page.get_by_role("button", name="This device").click()
    page.get_by_role("menuitem", name="Recurring charges").click()
    expect(page.locator("#page-title")).to_have_text("Recurring")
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
    expect(pill(page)).to_be_visible()
    page.keyboard.press(keys)
    expect(bar(page)).to_be_visible()
    expect(panel(page).locator(".goose-input")).to_be_focused()
    expect(pill(page)).to_be_hidden()
    # Three starters above the bar, and no answer layer yet.
    expect(panel(page).locator(".asks button")).to_have_count(3)
    expect(panel(page).locator(".goose-layer")).to_be_hidden()
    watch.check()


def test_escape_and_a_click_outside_close_it_and_focus_returns(page, watch):
    page.goto("/#/home")
    pill(page).click()
    expect(bar(page)).to_be_visible()
    page.keyboard.press("Escape")
    expect(bar(page)).to_be_hidden()
    expect(pill(page)).to_be_focused()

    page.keyboard.press("Control+K")
    expect(bar(page)).to_be_visible()
    page.mouse.click(40, 300)  # on the page, outside the bar
    expect(bar(page)).to_be_hidden()
    expect(pill(page)).to_be_focused()
    watch.check()


def test_tab_stays_inside_the_open_bar(page, watch):
    page.goto("/#/home")
    pill(page).click()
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
    pill(page).click()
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
    pill(page).click()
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
    pill(page).click()
    layer = panel(page).locator(".goose-layer")
    expect(layer).to_contain_text("Goose needs a model first")
    expect(layer.get_by_role("link", name="Choose one in Settings")).to_be_visible()
    layer.get_by_role("button", name="Model").click()
    expect(bar(page)).to_be_hidden()
    expect(page).to_have_url(re.compile("#/settings"))
    watch.check()
