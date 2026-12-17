"""Check 6: clicking through BlitZave as a person would, in both engines.

Left out, on purpose: "ask Goose" needs a language model, and "restore" is not
built yet. Add them here when they are.

A made-up household (Demo) starts over every time it opens, so what a person
changes in it is gone after a quit. Journey 6 therefore works in a folder that
has been brought in from an export, which opens as Live and keeps its changes."""

import json

import pytest
from conftest import ask
from playwright.sync_api import expect


def reload(page):
    """Reload, after what's loading has loaded: a reload
    cuts the page's own requests short, and the browser then logs each as an
    error that isn't one."""
    page.wait_for_load_state("networkidle")
    page.reload()


def first_transaction(page):
    """Open Transactions and give back the first posted (not pending) row."""
    page.goto("/#/transactions")
    expect(page.locator(".txn-row").first).to_be_visible()
    return page.locator(".txn-row:not(:has(.txn-pending))").first


def category_of(page, tx_id):
    return page.locator(f'.txn-row[data-id="{tx_id}"] .txn-cat-cell')


def recategorize(page, row):
    """Open the row, give it a category it doesn't have, for just this one,
    save, and wait for the row to say so. Gives back (id, the new category)."""
    tx_id = row.get_attribute("data-id")
    new = "Shopping" if "Shopping" not in row.inner_text() else "Groceries"
    row.click()
    editor = page.locator(".txn-editor-row")
    editor.locator(".txn-split-category").select_option(label=new)
    editor.locator(".txn-save-categories").click()
    expect(category_of(page, tx_id)).to_have_text(new)
    return tx_id, new


def export_to_file(page, folder):
    """What the "Export your data" link brings, saved as a file. It is asked
    for the way the link asks (see test_4 for why not by a download)."""
    link = page.get_by_role("link", name="Export your data")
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
    expect(page.locator(".onboarding-import-status")).to_contain_text("Everything's in")


def test_1_a_first_run_opens_on_demo_and_home_draws(page, watch, engine):
    page.goto("/")
    expect(page.locator("h1.home-headline")).to_be_visible()
    expect(page.locator(".sidebar-profile-sub")).to_have_text("Demo")
    expect(page.locator(".demo-note")).to_contain_text("Made-up data")
    watch.check()


def test_2_recategorize_a_transaction_and_see_it_change(page, watch, engine):
    tx_id, new = recategorize(page, first_transaction(page))
    # And it was saved, not just redrawn.
    reload(page)
    expect(page.locator(".txn-row").first).to_be_visible()
    expect(category_of(page, tx_id)).to_have_text(new)
    watch.check()


def test_3_set_a_savings_goal_and_see_it_on_savings(page, watch, engine):
    page.goto("/#/savings/new")
    page.locator("#goal-name").fill("New kayak")
    page.locator("#goal-amount").fill("450")
    page.locator(".goal-choice", has_text="Regular").click()
    page.locator(".goal-home:not(.is-closed)").first.click()
    page.locator("#goal-save").click()
    expect(page).to_have_url("http://blitzave.localhost/#/savings")
    expect(page.locator(".savings-page")).to_contain_text("New kayak")
    watch.check()


def test_4_export_is_a_json_file_the_browser_saves(page, watch, engine, tmp_path):
    page.goto("/")
    expect(page.locator("h1.home-headline")).to_be_visible()
    link = page.get_by_role("link", name="Export your data")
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
        page.get_by_role("link", name="Export your data").click()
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
    expect(page.locator(".sidebar-profile-sub")).to_have_text("Live")
    assert ask("/api/profile")["name"] == "live"
    first_transaction(page)
    expect(category_of(page, tx_id)).to_have_text(new)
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
    # A Live folder with no bank connected opens on setup, so the page is one hash away.
    first_transaction(page)
    expect(category_of(page, tx_id)).to_have_text(new)
    watch.check()
