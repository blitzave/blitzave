"""What each goal, category and tag adds up to (refine/totals.py), and the two
endpoints the Totals view reads."""

import pytest
from fastapi.testclient import TestClient

from blitzave.__main__ import URL
from blitzave.api.app import create_app
from blitzave.refine.totals import (
    largest_first,
    set_aside_by_account,
    total_row,
    with_bars,
)
from blitzave.sources.base import AccountRow, TxRow
from blitzave.store import db, ingest, transfers, users


def test_bars_go_largest_first_and_stop_at_zero():
    rows = with_bars([
        total_row("Coffee", {"2026-11": 2500}, category_id=1),
        total_row("Rent", {"2026-10": 60000, "2026-11": 40000}, category_id=2),
        total_row("Shoes", {"2026-10": 8000, "2026-11": -9000}, category_id=3),  # returned, and more
        total_row("Quiet", {}, category_id=4),
    ])
    assert [(r["name"], r["total_cents"], r["bar"]) for r in rows] == [
        ("Rent", 100000, 1.0), ("Coffee", 2500, 0.025), ("Shoes", -1000, 0.0)]
    assert rows[0]["months"] == [  # newest first
        {"month": "2026-11", "total_cents": 40000}, {"month": "2026-10", "total_cents": 60000}]


def test_with_only_refunds_there_are_no_bars():
    assert [r["bar"] for r in with_bars([total_row("Shoes", {"2026-11": -900})])] == [0.0]
    assert with_bars([]) == []


def test_set_aside_counts_deposits_not_interest_or_withdrawals():
    def row(day, cents, description="Transfer in"):
        return {"account_id": "A", "purchased_on": day, "amount_cents": cents, "description": description}

    assert set_aside_by_account([
        row("2026-10-01", 5000), row("2026-10-20", 2500), row("2026-11-01", 4000),
        row("2026-10-31", 12, "Interest paid"), row("2026-10-15", -3000), row("2026-12-01", 9900),
    ], "2026-11-30") == {"A": {"2026-10": 7500, "2026-11": 4000}}


def test_parts_go_largest_first_without_the_ones_that_came_to_nothing():
    parts = [{"name": n, "total_cents": c} for n, c in [("b", 5), ("Returned", 0), ("a", 5), ("Big", 9), ("Back", -2)]]
    assert [p["name"] for p in largest_first(parts)] == ["Big", "a", "b", "Back"]


# --- through the API -----------------------------------------------------------------


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Checking, a goal account, a card. Every kind of row a total has to
    place, or leave out."""
    monkeypatch.setenv("BLITZAVE_HOME", str(tmp_path))
    with TestClient(create_app(), base_url=URL) as client:
        conn = db.connect()
        user = users.get_or_create_user(conn)
        ids = {
            "chk": ingest.upsert_account(conn, user, AccountRow(
                external_id="chk", account_type="asset", account_number="1001",
                bank_name="Harbor", asset_type="checking")),
            "sav": ingest.upsert_account(conn, user, AccountRow(
                external_id="sav", account_type="asset", account_number="4821",
                bank_name="Harbor", asset_type="targeted")),
        }
        for account, ext, cents, day, description in [
            ("chk", "food-oct", -6000, "2026-10-05", "Market"),
            ("chk", "food-nov", -4000, "2026-11-05", "Market"),
            ("chk", "food-back", 1000, "2026-11-06", "Market refund"),
            ("chk", "pay", 300000, "2026-11-01", "Payroll"),
            ("chk", "to-sav", -50000, "2026-11-02", "Transfer to savings"),
            ("sav", "from-chk", 50000, "2026-11-02", "Transfer from checking"),
            ("chk", "broker", -20000, "2026-11-03", "Brokerage"),
            ("chk", "mystery", -700, "2026-11-09", "Kiosk"),
            ("chk", "old", -9900, "2026-09-30", "Market"),
        ]:
            ingest.upsert_transaction(conn, user, ids[account], TxRow(
                account, ext, cents, "USD", "credit" if cents > 0 else "debit", day, description))
        ingest.upsert_transaction(conn, user, ids["chk"], TxRow(
            "chk", "hold", -8800, "USD", "debit", "2026-11-10", "Market", status="pending"))
        transfers.create_transfer(conn, user, "to-sav", "from-chk")
        conn.close()
        made = {c["name"]: c["id"] for c in client.get("/api/categories").json()}
        for name, kind in [("Food", "expense"), ("Pay", "income"), ("Roth", "savings")]:
            if name not in made:
                made[name] = client.post("/api/categories", json={"name": name, "kind": kind}).json()["id"]
        for ext, name in [("food-oct", "Food"), ("food-nov", "Food"), ("food-back", "Food"),
                          ("old", "Food"), ("pay", "Pay"), ("broker", "Roth"), ("hold", "Food")]:
            response = client.patch(f"/api/transactions/{ext}", json={"categories": {made[name]: 100}})
            assert response.status_code == 200, response.text
        yield client


def _lines(group):
    return [(r["name"], r["total_display"], r["bar"]) for r in group["rows"]]


def test_goals_then_spending_on_one_scale_then_what_came_in(client):
    """The transfer counts once, as money set aside. Money on its way to an
    account BlitZave can't see sits with the goals. A pending row isn't in
    any total, and neither is September."""
    totals = client.get("/api/categories/totals?start=2026-10-01&end=2026-11-30").json()
    [set_aside, roth] = totals["goals"]["rows"]
    assert (set_aside["account_id"], set_aside["total_display"], set_aside["bar"]) == ("sav", "$500.00", 1.0)
    assert (roth["name"], roth["total_display"], roth["bar"]) == ("Roth", "$200.00", 0.4)
    assert totals["goals"]["total_display"] == "$700.00"
    assert _lines(totals["spending"]) == [("Food", "$90.00", 0.18), ("Not sorted yet", "$7.00", 0.014)]
    assert totals["spending"]["total_display"] == "$97.00"
    assert _lines(totals["income"]) == [("Pay", "$3,000.00", 1.0)]
    food = totals["spending"]["rows"][0]
    assert [(m["month"], m["total_display"]) for m in food["months"]] == [
        ("2026-11", "$30.00"), ("2026-10", "$60.00")]


def test_a_months_total_is_the_figure_budgets_shows(client):
    span = "start=2026-11-01&end=2026-11-30"
    budgets = client.get(f"/api/categories/summary?{span}").json()["categories"]
    totals = client.get(f"/api/categories/totals?{span}").json()["spending"]["rows"]
    assert [r["total_display"] for r in totals if r["name"] == "Food"] == [
        c["spent_display"] for c in budgets if c["name"] == "Food"]


def test_totals_with_nothing_in_the_period_and_dates_the_wrong_way_round(client):
    empty = client.get("/api/categories/totals?start=2020-01-01&end=2020-01-31").json()
    assert [empty[g] for g in ("goals", "spending", "income")] == [{"total_display": "$0.00", "rows": []}] * 3
    assert client.get("/api/categories/totals?start=2026-11-30&end=2026-11-01").status_code == 422


def test_a_tag_adds_up_over_its_own_dates(client):
    """Months don't cut a tag short, money back makes it smaller, and a tag on
    nothing (or only on something pending) isn't listed."""
    tags = {n: client.post("/api/tags", json={"name": n}).json()["id"] for n in ("Trip", "Kiosk", "Unused", "Held")}
    for ext, name in [("old", "Trip"), ("food-oct", "Trip"), ("food-back", "Trip"),
                      ("mystery", "Kiosk"), ("hold", "Held")]:
        client.patch(f"/api/transactions/{ext}", json={"tags": [tags[name]]})
    trip, kiosk = client.get("/api/tags/summary").json()
    assert (trip["name"], trip["total_display"], trip["count"], trip["bar"]) == ("Trip", "$149.00", 3, 1.0)
    assert (trip["first_on"], trip["last_on"]) == ("2026-09-30", "2026-11-06")
    assert [m["month"] for m in trip["months"]] == ["2026-11", "2026-10", "2026-09"]
    assert (kiosk["total_display"], kiosk["count"], kiosk["bar"]) == ("$7.00", 1, 0.047)


def _parts(row, key):
    return [(p["name"], p["total_display"]) for p in row[key]]


@pytest.fixture
def trip(client):
    """A trip filed three ways: a purchase split between two categories, one
    in Food alone, and one filed nowhere. One row carries a second tag."""
    travel = client.post("/api/categories", json={"name": "Travel", "kind": "expense"}).json()["id"]
    food = next(c["id"] for c in client.get("/api/categories").json() if c["name"] == "Food")
    trip, friends = (client.post("/api/tags", json={"name": n}).json()["id"] for n in ("Portland", "Friends"))
    for ext, patch in [
        ("food-oct", {"categories": {travel: 67, food: 33}, "tags": [trip]}),
        ("food-nov", {"tags": [trip, friends]}),
        ("food-back", {"tags": [trip]}),
        ("mystery", {"tags": [trip]}),
        ("to-sav", {"tags": [trip]}),  # a transfer: never spending, tagged or not
        ("hold", {"tags": [trip]}),  # pending: in no total yet
    ]:
        response = client.patch(f"/api/transactions/{ext}", json=patch)
        assert response.status_code == 200, response.text


def test_a_tag_shows_where_it_was_filed_and_the_parts_add_up(client, trip):
    portland, friends = client.get("/api/tags/summary").json()
    assert (portland["name"], portland["total_display"]) == ("Portland", "$97.00")
    assert _parts(portland, "categories") == [
        ("Food", "$49.80"), ("Travel", "$40.20"), ("Not sorted yet", "$7.00")]
    assert sum(p["total_cents"] for p in portland["categories"]) == portland["total_cents"]
    assert _parts(friends, "categories") == [("Food", "$40.00")]


def test_a_category_shows_the_tags_inside_it_for_the_period_only(client, trip):
    """Only what's filed there counts: Portland is $97.00 in all, and $40.20
    of it is in Travel. A row with two tags is in both."""
    def spending(span):
        rows = client.get(f"/api/categories/totals?{span}").json()["spending"]["rows"]
        return {r["name"]: r for r in rows}

    both = spending("start=2026-10-01&end=2026-11-30")
    assert _parts(both["Travel"], "tags") == [("Portland", "$40.20")]
    assert _parts(both["Food"], "tags") == [("Portland", "$49.80"), ("Friends", "$40.00")]
    assert "tags" not in both["Not sorted yet"]
    november = spending("start=2026-11-01&end=2026-11-30")
    assert _parts(november["Food"], "tags") == [("Friends", "$40.00"), ("Portland", "$30.00")]


def test_a_tag_on_money_that_came_in(client):
    """In a category of income it's what came in; on its own, the tag's total
    is money out, so the same money is below zero."""
    bonus = client.post("/api/tags", json={"name": "Bonus"}).json()["id"]
    client.patch("/api/transactions/pay", json={"tags": [bonus]})
    pay = client.get("/api/categories/totals?start=2026-11-01&end=2026-11-30").json()["income"]["rows"][0]
    assert _parts(pay, "tags") == [("Bonus", "$3,000.00")]
    [row] = client.get("/api/tags/summary").json()
    assert (row["total_display"], _parts(row, "categories")) == ("-$3,000.00", [("Pay", "-$3,000.00")])
