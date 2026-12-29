"""Check 6: clicking through BlitZave as a person would, in both engines.

Journey 7 (Goose) never reaches a model: a scripted one stands in for it, so the
engine's own deterministic part runs for real. Journey 8 (restore) runs in the app's
engine, which is the only place Settings has "Your data".

A made-up household (Demo) starts over every time it opens, so what a person
changes in it is gone after a quit. Journey 6 therefore works in a folder that
has been brought in from an export, which opens as Live and keeps its changes."""

import json

import pytest
from conftest import ORIGIN, ask
from playwright.sync_api import expect

from blitzave import host
from blitzave.sources import models


def reload(page):
    """Reload, after what's loading has loaded: a reload
    cuts the page's own requests short, and the browser then logs each as an
    error that isn't one."""
    page.wait_for_load_state("networkidle")
    page.reload()


def first_transaction(page):
    """Open Transactions and give back the first posted (not pending) row."""
    page.goto("/#/transactions")
    expect(page.locator(".tx").first).to_be_visible()
    return page.locator(".tx").filter(has_not_text="Pending").filter(has=page.locator(".pick-chip")).first


def category_of(page, tx_id):
    return page.locator(f'.tx[data-tx="{tx_id}"] .pick-chip')


def recategorize(page, row):
    """Pick a category the row doesn't have from its menu, and wait for the row
    to say so. Gives back (id, the new category)."""
    tx_id = row.get_attribute("data-tx")
    new = "Shopping" if "Shopping" not in row.inner_text() else "Groceries"
    row.locator(".pick-chip").click()
    page.locator(".menu.is-open").get_by_role("menuitemradio", name=new).click()
    expect(category_of(page, tx_id)).to_contain_text(new)
    return tx_id, new


def export_link(page):
    """In the menu behind "This device", at the foot of the sidebar."""
    return page.locator(".side").get_by_text("Export your data")


def export_to_file(page, folder):
    """What the "Export your data" link brings, saved as a file. It is asked
    for the way the link asks (see test_4 for why not by a download)."""
    link = export_link(page)
    saved = folder / "export.json"
    saved.write_text(
        page.evaluate("href => fetch(href).then(r => r.text())", link.get_attribute("href"))
    )
    return saved


def bring_in(page, export):
    """From the first screen: "connect your bank" in Demo, then "Bring in your export"."""
    page.goto("/")
    page.get_by_role("button", name="connect your bank").click()
    with page.expect_file_chooser() as chooser:
        page.get_by_role("button", name="Bring in your export").click()
    chooser.value.set_files(export)
    expect(page.locator("[data-import-line]")).to_contain_text("Everything's in")


def test_1_a_first_run_opens_on_demo_and_home_draws(page, watch, engine):
    page.goto("/")
    expect(page.locator("h1.home-headline")).to_be_visible()
    expect(page.locator("#me-sub")).to_have_text("Demo")
    expect(page.locator("#demo-note")).to_contain_text("Made-up data")
    watch.check()


def test_2_recategorize_a_transaction_and_see_it_change(page, watch, engine):
    tx_id, new = recategorize(page, first_transaction(page))
    # And it was saved, not just redrawn.
    reload(page)
    expect(page.locator(".tx").first).to_be_visible()
    expect(category_of(page, tx_id)).to_contain_text(new)
    watch.check()


def test_3_set_a_savings_goal_and_see_it_on_savings(page, watch, engine):
    page.goto("/#/savings/new")
    page.locator("#goal-name").fill("New kayak")
    page.locator("#goal-amount").fill("450")
    page.get_by_role("radio", name="Nice to have").click()
    page.locator("#goal-save").click()
    expect(page).to_have_url("http://blitzave.localhost/#/savings")
    expect(page.locator("#app-content")).to_contain_text("New kayak")
    watch.check()


def test_4_export_is_a_json_file_the_browser_saves(page, watch, engine, tmp_path):
    page.goto("/")
    expect(page.locator("h1.home-headline")).to_be_visible()
    link = export_link(page)
    expect(link).to_have_attribute("download", "")
    answer = page.evaluate(
        """href => fetch(href).then(async r => ({
            status: r.status,
            disposition: r.headers.get("content-disposition"),
            body: await r.text(),
        }))""",
        link.get_attribute("href"),
    )
    assert answer["status"] == 200
    assert answer["disposition"].startswith("attachment; filename=")
    assert answer["disposition"].endswith('.json"')
    document = json.loads(answer["body"])
    assert document["format"]
    assert document["tables"]["transactions"]["rows"]
    assert document["tables"]["accounts"]["rows"]
    watch.check()


@pytest.mark.xfail(
    reason="Playwright can't see a download that every request is routed for: "
    "Chromium cancels the click on a link with a download attribute, and WebKit "
    "never raises the event. Test 4 checks the same answer without it.",
    strict=False,
)
def test_4_export_arrives_as_a_download(page, watch, engine, tmp_path):
    page.goto("/")
    expect(page.locator("h1.home-headline")).to_be_visible()
    with page.expect_download(timeout=5000) as download:
        export_link(page).click()
    saved = tmp_path / "export.json"
    download.value.save_as(saved)
    assert json.loads(saved.read_text())["tables"]["transactions"]["rows"]
    watch.check()


def test_5_bring_in_an_export_from_the_first_screen(page, watch, engine, new_engine, tmp_path):
    page.goto("/")
    expect(page.locator("h1.home-headline")).to_be_visible()
    tx_id, new = recategorize(page, first_transaction(page))
    export = export_to_file(page, tmp_path)

    # A second, fresh folder: the page starts over, as a new install would.
    new_engine()
    page.evaluate("localStorage.clear()")
    bring_in(page, export)
    # The data is there: Live now, and the change made before the export came with it.
    expect(page.locator("#me-sub")).to_have_text("Live")
    assert ask("/api/profile")["name"] == "live"
    first_transaction(page)
    expect(category_of(page, tx_id)).to_contain_text(new)
    watch.check()


def test_6_quit_and_reopen_keeps_the_change(page, watch, engine, new_engine, tmp_path):
    page.goto("/")
    expect(page.locator("h1.home-headline")).to_be_visible()
    export = export_to_file(page, tmp_path)

    folder = new_engine()
    page.evaluate("localStorage.clear()")
    bring_in(page, export)
    tx_id, new = recategorize(page, first_transaction(page))

    folder.reopen()
    reload(page)
    # A Live folder with no bank connected opens on setup, so the page is one hash
    # away. Until setup shows, the app would take the page back there.
    expect(page.get_by_role("button", name="Get started")).to_be_visible()
    first_transaction(page)
    expect(category_of(page, tx_id)).to_contain_text(new)
    watch.check()


class ScriptedModel:
    """Stands in for the model Goose would call: gives back the plan it was
    handed, whatever the question. Nothing leaves this process."""

    def __init__(self, plan):
        self.plan = plan
        self.asked = 0

    def chat(self, system, messages, schema=None):
        self.asked += 1
        return models.Reply(json.dumps(self.plan))


def choose_a_model():
    """What Settings does when a person picks Ollama, sent straight to the engine."""
    status, _, _ = host.handle(
        "PUT",
        f"{ORIGIN}/api/goose/settings",
        [("content-type", "application/json")],
        json.dumps({"provider": "ollama", "model": "scripted"}).encode(),
    )
    assert status == 200


def tagged():
    """What the engine says is tagged: one id for each transaction."""
    rows = ask("/api/transactions?limit=500")["transactions"]
    return [t["id"] for t in rows if "Goose test" in [tag["name"] for tag in t["tags"]]]


def test_7_ask_goose_and_apply_what_it_proposes(page, context, watch, engine, monkeypatch):
    # A posted purchase's description, so the plan's filter matches something. Late in the
    # month the newest posted rows are card payments, which Goose leaves out.
    rows = ask("/api/transactions?limit=20")["transactions"]
    described = next(t for t in rows if t["status"] != "pending" and t["transfer_id"] is None)
    plan = {
        "intents": [
            {
                "intent": "propose_tag",
                "tag_name": "Goose test",
                "filter": {"text": described["description"][:20]},
            }
        ]
    }
    model = ScriptedModel(plan)
    monkeypatch.setattr(models, "make_model", lambda *args: model)
    choose_a_model()

    page.goto("/")
    page.get_by_role("button", name="Ask Goose about your money").click()
    goose = page.get_by_role("dialog", name="Goose")
    goose.locator(".goose-input").fill("Tag these as Goose test")
    goose.get_by_role("button", name="Send").click()
    # The words and the rows come from the engine's code, not from the model.
    card = goose.locator(".goose-card")
    expect(card).to_contain_text("(a new tag)")
    expect(card.locator(".goose-row").first).to_be_visible()
    assert model.asked == 1

    assert tagged() == []  # a preview writes nothing

    # Too little room for every row: what Apply did still shows, with its Undo.
    page.set_viewport_size({"width": 1280, "height": 360})
    goose.get_by_role("button", name="Apply").click()
    expect(goose.locator(".goose-actions")).to_contain_text("Tagged")
    expect(goose.get_by_role("button", name="Undo")).to_be_in_viewport(ratio=1)
    # On a second page, beside the open answer, the row says so.
    other = context.new_page()
    other.goto("/#/transactions")
    row = other.locator(f'.tx[data-tx="{described["id"]}"]')
    row.locator(".tx-open").click()
    expect(row.locator(".tag[aria-pressed=true]", has_text="Goose test")).to_be_visible()

    goose.get_by_role("button", name="Undo").click()
    expect(goose.locator(".goose-actions")).to_contain_text("Undone")
    assert tagged() == []
    watch.check()


def account_name_on_its_page(page, account_id):
    page.goto(f"/#/accounts/{account_id}")
    return page.locator(".detail-name")


def test_8_restore_a_safety_copy_from_settings(page, watch, engine, new_engine, tmp_path):
    page.goto("/")
    expect(page.locator("h1.home-headline")).to_be_visible()
    export = export_to_file(page, tmp_path)

    folder = new_engine()
    page.evaluate("localStorage.clear()")
    bring_in(page, export)
    # Opening again is what makes the app's safety copy of this version's data.
    folder.reopen()
    reload(page)
    # The app opens on setup (see below). Until it has, it would take the page
    # back there from wherever this goes next.
    expect(page.get_by_role("button", name="Get started")).to_be_visible()
    account = ask("/api/accounts")[0]
    assert [c["kind"] for c in ask("/api/data/backups")] == ["version"]

    # Change something a person can see.
    heading = account_name_on_its_page(page, account["id"])
    expect(heading).to_be_visible()
    was = heading.inner_text()  # its name, without the number the bank line carries
    assert was and (account["name"] or account["display_name"]).startswith(was)
    page.get_by_role("button", name=f"Rename {was}").click()
    page.locator("#account-rename-input").fill("Renamed for the test")
    page.get_by_role("button", name="Save").click()
    expect(heading).to_have_text("Renamed for the test")

    # Settings (in the app) lists the copy; restoring asks first.
    page.goto("/#/settings")
    card = page.locator("[data-your-data]")
    expect(card).to_be_visible()
    expect(card.locator(".settings-copy")).to_have_count(1)
    card.get_by_role("button", name="Restore").click()
    expect(card).to_contain_text("What's here now is kept as a safety copy first.")
    card.get_by_role("button", name="Restore").click()
    # Restoring sets the hash and reloads at once, which cuts short the module
    # WebKit was fetching for Home: it logs that as an error that isn't one
    # (see reload() above). Only that one is let through.
    cut_short = "page failed to load TypeError: Importing a module script failed."

    # The page starts again at Home (a Live folder with no bank connected opens
    # on setup, as in journey 6), and the rename is undone.
    expect(page.get_by_role("button", name="Get started")).to_be_visible()
    page.wait_for_load_state("networkidle")  # not mid-reload when the next page opens
    expect(account_name_on_its_page(page, account["id"])).to_have_text(was)
    # What was here before the restore is kept, so a restore can itself be undone.
    assert sorted(c["kind"] for c in ask("/api/data/backups")) == ["restore", "version"]
    page.goto("/#/settings")
    expect(page.locator(".settings-copy-label", has_text="Before a restore")).to_be_visible()
    watch.problems = [p for p in watch.problems if not p.endswith(cut_short)]
    watch.check()
