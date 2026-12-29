"""Reconnect: when the link to SimpleFIN is gone, each page that says so has the
way back on it. The engine is real and in Live; only SimpleFIN itself is made up."""

import base64
import json
import re
from pathlib import Path

import httpx
import keyring
import pytest
from conftest import ORIGIN, ask
from playwright.sync_api import expect

from blitzave import host, keychain
from blitzave.sources import simplefin

BANK = json.loads(
    (Path(__file__).parents[1] / "tests" / "fixtures" / "simplefin_accounts.json").read_text()
)
TOKEN = base64.b64encode(b"https://bridge.simplefin.org/claim/abc").decode()
LOST = "BlitZave isn't linked to SimpleFIN right now"
STILL_HERE = "Everything you had is still here."
PHONE = {"viewport": {"width": 390, "height": 844}}


class SimpleFin:
    """What SimpleFIN answers. `accounts` is the status of a sync, `claim` of a token."""

    def __init__(self):
        self.accounts = 200
        self.claim = 200
        self.claims = 0

    def get(self, url, *_, **__):
        if self.accounts == 0 or "simplefin" not in str(url):  # Settings looks for Ollama
            raise httpx.ConnectError("no network")
        return httpx.Response(self.accounts, json=BANK)

    def post(self, *_, **__):
        self.claims += 1
        return httpx.Response(self.claim, text="https://made:up@bridge.simplefin.org/simplefin")


@pytest.fixture
def bank(engine, context, monkeypatch):
    """Live, connected and synced once, in a browser that has been through setup."""
    bank = SimpleFin()
    monkeypatch.setattr(httpx, "get", bank.get)
    monkeypatch.setattr(httpx, "post", bank.post)
    for path, body in (("/api/connect", {"setup_token": TOKEN}), ("/api/sync", {})):
        status, _, answer = host.handle(
            "POST",
            ORIGIN + path,
            [("content-type", "application/json"), ("origin", ORIGIN)],
            json.dumps(body).encode(),
        )
        assert status == 200, answer
    context.add_init_script("localStorage.setItem('bz.onboarded', '1')")
    return bank


def home(page):
    page.goto("/#/home")
    expect(page.locator("h1.home-headline")).to_be_visible()


def pill(page):
    return page.locator("#pill")


def press_sync(page):
    page.get_by_role("button", name="Sync now").click()


def sheet(page):
    return page.get_by_role("dialog", name="Reconnect to SimpleFIN")


def drop_token():
    keyring.delete_password(keychain.SERVICE, simplefin.KEYRING_USERNAME)


def test_a_revoked_link_is_put_right_from_the_message(page, watch, bank):
    watch.allow_api_errors()
    home(page)
    expect(page.locator(".say-note")).to_have_count(0)
    bank.accounts = 403
    press_sync(page)
    expect(pill(page)).to_contain_text(LOST)
    expect(page.locator(".say-note")).to_contain_text(f"{LOST}. {STILL_HERE}")

    pill(page).get_by_role("button", name="Reconnect").click()
    expect(sheet(page)).to_be_visible()
    expect(page.locator("#new-token")).to_be_focused()
    bank.accounts = 200
    page.locator("#new-token").fill(TOKEN)
    sheet(page).get_by_role("button", name="Reconnect").click()
    # It syncs by itself, and Home stops saying it.
    expect(pill(page)).to_contain_text("Everything is up to date")
    expect(sheet(page)).to_be_hidden()
    expect(page.locator("h1.home-headline")).to_be_visible()
    expect(page.locator(".say-note")).to_have_count(0)
    assert page.locator("#new-token").input_value() == ""  # not left lying in the page
    assert ask("/api/connect")["problem"] is None
    watch.check()


def test_a_dropped_token_opens_on_home_and_not_on_setup(page, watch, bank):
    drop_token()
    watch.allow_api_errors()
    home(page)
    expect(page.locator(".side")).to_be_visible()
    press_sync(page)
    page.locator(".say-note").get_by_role("button", name="Reconnect").click()
    expect(sheet(page)).to_contain_text("The link stays in this device's keychain.")
    watch.check()


def test_the_sheet_asks_for_a_token_and_says_when_one_was_used(page, watch, bank):
    watch.allow_api_errors()
    page.goto("/#/settings")
    page.get_by_role("button", name="Reconnect").click()
    submit = sheet(page).get_by_role("button", name="Reconnect")
    before = bank.claims
    submit.click()
    expect(page.locator(".token-says")).to_have_text("Paste your setup token to continue.")
    expect(page.locator("#new-token")).to_be_focused()
    assert bank.claims == before

    bank.claim = 403
    page.locator("#new-token").fill(TOKEN)
    submit.click()
    expect(page.locator(".token-says")).to_contain_text("already used or is invalid")
    expect(submit).to_be_enabled()
    expect(page.locator("#new-token")).to_have_value(TOKEN)
    page.locator("#new-token").press("End")
    page.keyboard.type("x")  # a new try: the reason goes
    expect(page.locator(".token.is-wrong")).to_have_count(0)
    assert ask("/api/connect") == {
        "connected": True, "problem": None, "demo": False, "can_connect": True
    }
    watch.check()


def test_putting_the_sheet_away_changes_nothing(page, watch, bank):
    page.goto("/#/settings")
    before = bank.claims
    opener = page.locator("[data-reconnect]")
    opener.press("Enter")  # WebKit gives a clicked button no focus to return
    page.locator("#new-token").fill("half-typed")
    page.keyboard.press("Escape")
    expect(sheet(page)).to_be_hidden()
    expect(opener).to_be_focused()
    opener.click()
    expect(page.locator("#new-token")).to_have_value("")
    assert bank.claims == before
    watch.check()


def test_settings_offers_a_new_link_and_leans_on_it_only_when_needed(page, watch, bank):
    watch.allow_api_errors()
    page.goto("/#/settings")
    row = page.locator(".set-row").filter(has_text="Bank connection")
    expect(row).to_contain_text("Linked through SimpleFIN.")
    expect(row.get_by_role("button", name="Reconnect")).to_have_class(re.compile("btn-well"))
    row.get_by_role("button", name="Reconnect").click()
    expect(sheet(page)).to_contain_text("The link you have keeps working until the new one is in.")
    page.keyboard.press("Escape")

    bank.accounts = 403
    press_sync(page)
    expect(row).to_contain_text("Not linked right now.")
    expect(row.get_by_role("button", name="Reconnect")).to_have_class(re.compile("btn-main"))
    bank.accounts = 200
    row.get_by_role("button", name="Reconnect").click()
    page.locator("#new-token").fill(TOKEN)
    sheet(page).get_by_role("button", name="Reconnect").click()
    expect(row).to_contain_text("Linked through SimpleFIN.")
    watch.check()


def test_a_payment_leads_to_simplefin_and_not_to_a_new_token(page, watch, bank):
    watch.allow_api_errors()
    bank.accounts = 402
    home(page)
    press_sync(page)
    expect(pill(page)).to_contain_text("SimpleFIN is waiting on a payment")
    expect(pill(page).get_by_role("button")).to_have_count(0)
    note = page.locator(".say-note")
    expect(note).to_contain_text(f"so nothing new is coming in. {STILL_HERE}")
    link = note.get_by_role("link", name="Open SimpleFIN")
    expect(link).to_have_attribute("href", "https://bridge.simplefin.org/")
    expect(link).to_have_attribute("rel", "noopener noreferrer")
    page.goto("/#/settings")
    row = page.locator(".set-row").filter(has_text="Bank connection")
    expect(row.get_by_role("link", name="Open SimpleFIN")).to_be_visible()
    expect(row.get_by_role("button")).to_have_count(0)
    watch.check()


def test_being_offline_is_not_a_lost_link(page, watch, bank):
    watch.allow_api_errors()
    bank.accounts = 0
    home(page)
    press_sync(page)
    expect(pill(page).locator(".is-problem")).to_be_visible()
    expect(pill(page).get_by_role("button")).to_have_count(0)
    expect(page.locator(".say-note")).to_have_count(0)


def test_demo_has_no_bank_connection_to_mend(page, watch, engine):
    page.goto("/#/settings")
    expect(page.get_by_text("Appearance", exact=True)).to_be_visible()
    expect(page.get_by_text("Delete everything", exact=True)).to_be_visible()  # the last card in
    expect(page.get_by_text("Bank connection", exact=True)).to_have_count(0)
    watch.check()


@pytest.mark.parametrize("browser_context_args", [PHONE], indirect=True)
def test_it_fits_a_phone(page, watch, bank):
    watch.allow_api_errors()
    bank.accounts = 403
    home(page)
    press_sync(page)
    page.locator(".say-note").get_by_role("button", name="Reconnect").click()
    expect(sheet(page)).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    # All of it, once it has slid up.
    submit = sheet(page).get_by_role("button", name="Reconnect")
    expect(submit).to_be_in_viewport(ratio=1)
    watch.check()
