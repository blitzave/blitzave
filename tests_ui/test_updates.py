"""The app keeping itself up to date, as its pages show it. The shell does the
work (app/src/updates.rs); here its answers are stood in for."""

import json

import pytest
from playwright.sync_api import expect


class Shell:
    """updates.rs's answers, and what the page asked of it."""

    def __init__(self, page):
        self.state = {"works": True, "automatic": True, "told": True, "news": False, "ready": None}
        self.asked = []
        page.route("**/app/updates", self.answer)
        page.route("**/app/updates/*", self.answer)

    def answer(self, route):
        if route.request.method == "POST":
            choice = route.request.url.rsplit("/", 1)[1]
            self.asked.append(choice)
            self.state |= {
                "on": {"automatic": True, "told": True},
                "off": {"automatic": False, "told": True, "ready": None},
                "told": {"told": True},
                "seen": {"news": False},
                "restart": {},
            }[choice]
        route.fulfill(status=200, content_type="application/json", body=json.dumps(self.state))


@pytest.fixture
def shell(page):
    return Shell(page)


def home(page):
    page.add_init_script("if (location.protocol === 'http:') localStorage.setItem('bz.onboarded', '1')")
    page.goto("about:blank")  # so this is a new opening, not a move within the page
    page.goto("/#/home")
    expect(page.locator("h1.home-headline")).to_be_visible()


def test_home_says_once_that_the_app_updates_itself(page, watch, shell):
    shell.state["told"] = False
    home(page)
    note = page.locator("#app-update-note")
    expect(note).to_contain_text("BlitZave now keeps itself up to date.")
    expect(note).to_contain_text("sends nothing about you")
    page.wait_for_load_state("networkidle")
    assert shell.asked == ["told"]
    note.get_by_role("button", name="Dismiss").click()
    expect(note).to_be_hidden()
    home(page)
    page.wait_for_load_state("networkidle")
    expect(note).to_be_hidden()
    assert shell.asked == ["told"]
    watch.check()


def test_home_says_once_which_version_an_update_brought(page, watch, shell):
    shell.state["news"] = True
    home(page)
    note = page.locator("#app-update-note")
    expect(note).to_contain_text("BlitZave is now ")
    link = note.get_by_role("link", name="See what's new")
    assert "/releases/tag/v" in link.get_attribute("href")
    page.wait_for_load_state("networkidle")
    assert shell.asked == ["seen"]
    watch.check()


def test_settings_turns_updates_off_and_on(page, watch, shell):
    home(page)
    page.goto("/#/settings")
    switch = page.get_by_role("switch", name="Keep BlitZave up to date")
    expect(switch).to_have_attribute("aria-checked", "true")
    switch.click()
    expect(switch).to_have_attribute("aria-checked", "false")
    expect(switch).to_be_focused()
    switch.click()
    expect(switch).to_have_attribute("aria-checked", "true")
    assert shell.asked == ["off", "on"]
    watch.check()


def test_settings_offers_a_restart_once_a_version_is_ready(page, watch, shell):
    shell.state["ready"] = "9.9.9"
    home(page)
    page.goto("/#/settings")
    expect(page.locator("[data-updates]")).to_contain_text("9.9.9 is ready, and goes in when you quit.")
    page.get_by_role("button", name="Restart now").click()
    page.wait_for_load_state("networkidle")
    assert shell.asked == ["restart"]
    watch.check()


def test_a_copy_that_cant_update_itself_says_what_to_do(page, watch, engine):
    home(page)
    expect(page.locator("#app-update-note")).to_be_hidden()
    page.goto("/#/settings")
    row = page.locator("[data-updates]")
    expect(row).to_contain_text("Move it to your Applications folder")
    expect(row.get_by_role("switch")).to_have_count(0)
    watch.check()
