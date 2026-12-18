"""Charges that repeat (refine/recurring.py), and GET /api/recurring."""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from blitzave.__main__ import URL
from blitzave.api.app import create_app
from blitzave.refine.categorize import match_key
from blitzave.refine.recurring import find_series, monthly_cents
from blitzave.sources.base import AccountRow, TxRow
from blitzave.store import db, ingest, users

TODAY = date(2026, 12, 18)


def _charges(name, start, every, amounts, prefix=None):
    """Debits of `name`, the first on `start`, then every `every` days.
    `every` may be a list of gaps; `amounts` are positive cents."""
    prefix = prefix or name
    day = date.fromisoformat(start)
    rows = []
    for i, cents in enumerate(amounts):
        if i:
            day += timedelta(days=every[i - 1] if isinstance(every, list) else every)
        rows.append({"external_id": f"{prefix}-{i}", "purchased_on": day.isoformat(),
                     "amount_cents": -cents, "description": name, "merchant_name": None})
    return rows


def _one(rows, today=TODAY):
    [series] = find_series(rows, today)
    return series


# --- which merchants count ----------------------------------------------------


def test_any_even_spacing_counts():
    coffee = _charges("Bean Box", "2026-09-01", 23, [1800] * 4)
    food = _charges("Meal Plan", "2026-11-01", 7, [3500] * 5)
    names = {s["merchant"]: s["every_days"] for s in find_series(coffee + food, TODAY)}
    assert names == {"Bean Box": 23, "Meal Plan": 7}


def test_monthly_bills_on_the_28th_to_31st_count():
    rent = _charges("Gym", "2026-08-31", [30, 31, 30], [4500] * 4)
    assert _one(rent)["every_days"] == 30
    wobbly = _charges("Phone Co", "2026-08-28", [31, 28, 31], [6000] * 4)
    assert _one(wobbly)["every_days"] == 31


def test_the_usual_gap_is_the_median_not_the_first_gap():
    # Gaps of 26, 30, 34 and 30 days: all within 4 days of 30, but not of 26.
    rows = _charges("Quarter Club", "2026-04-01", [26, 30, 34, 30], [2000] * 5)
    assert _one(rows)["every_days"] == 30


def test_weekly_groceries_with_swinging_amounts_do_not():
    groceries = _charges("Whole Market", "2026-10-01", 7, [8420, 12750, 6310, 15990, 9200])
    assert find_series(groceries, TODAY) == []


def test_a_daily_latte_is_not_a_subscription():
    latte = _charges("Corner Cafe", "2026-12-01", 1, [550] * 10)
    assert find_series(latte, TODAY) == []


def test_two_charges_are_not_enough():
    assert find_series(_charges("Streamly", "2026-11-01", 30, [999] * 2), TODAY) == []


def test_uneven_spacing_is_not_a_series():
    # Gaps of 30, 30 and 45 days: the last is more than 15% off.
    rows = _charges("Odd Co", "2026-06-01", [30, 30, 45], [1000] * 4)
    assert find_series(rows, TODAY) == []


def test_a_one_off_under_the_same_name_hides_the_series():
    rows = _charges("Streamly", "2026-08-01", 30, [999] * 4)
    rows.append({"external_id": "x", "purchased_on": "2026-09-10", "amount_cents": -999,
                 "description": "Streamly", "merchant_name": None})
    assert find_series(rows, TODAY) == []


def test_a_row_with_no_words_in_its_description_is_skipped():
    assert find_series(_charges("#1234 5678", "2026-09-01", 30, [999] * 4), TODAY) == []


# --- price changes ------------------------------------------------------------


def test_a_price_rise_keeps_the_series_and_says_when():
    rows = _charges("Netflix", "2026-06-15", 30, [1549, 1549, 1549, 1799])
    series = _one(rows)
    assert series["amount_cents"] == 1799
    assert series["price_change"] == {"from_cents": 1549, "to_cents": 1799, "on": "2026-09-13"}


def test_no_change_means_no_price_change():
    assert _one(_charges("Netflix", "2026-06-15", 30, [1549] * 4))["price_change"] is None


def test_a_price_that_changes_twice_is_not_a_series():
    rows = _charges("Netflix", "2026-05-01", 30, [1549, 1549, 1799, 1799, 2199])
    assert find_series(rows, TODAY) == []


def test_a_one_off_is_not_read_as_a_price_change():
    rows = _charges("Netflix", "2026-08-01", 30, [1549, 2200, 1549, 1549])
    assert find_series(rows, TODAY) == []


def test_the_old_price_must_have_held_twice():
    # Only one charge at the old price: not enough to call it a price.
    rows = _charges("Netflix", "2026-08-01", 30, [1549, 1799, 1799])
    assert find_series(rows, TODAY) == []


# --- steady means within 5% ---------------------------------------------------


def test_five_percent_is_steady_and_six_is_not():
    assert len(find_series(_charges("Wobble", "2026-09-01", 30, [1000, 1040, 1000]), TODAY)) == 1
    assert find_series(_charges("Wobble", "2026-09-01", 30, [1000, 1060, 1000]), TODAY) == []


# --- active or lapsed ---------------------------------------------------------


def test_active_until_the_usual_gap_plus_its_slack_has_passed():
    # Monthly (30 days, slack 4): last charge 2026-11-01, so active through 12-05.
    rows = _charges("Streamly", "2026-09-02", 30, [999] * 3)  # last: 2026-11-01
    assert _one(rows, date(2026, 12, 5))["active"] is True
    assert _one(rows, date(2026, 12, 6))["active"] is False


def test_a_short_gap_gets_the_two_day_slack():
    rows = _charges("Meal Plan", "2026-11-20", 7, [3500] * 3)  # last: 2026-12-04
    assert _one(rows, date(2026, 12, 13))["active"] is True
    assert _one(rows, date(2026, 12, 14))["active"] is False


def test_active_comes_first_then_the_larger_amount():
    lapsed = _charges("Old Gym", "2026-01-01", 30, [9900] * 3)
    small = _charges("Small", "2026-10-20", 30, [500] * 3)
    big = _charges("Big", "2026-10-20", 30, [5000] * 3)
    assert [s["merchant"] for s in find_series(lapsed + small + big, TODAY)] == [
        "Big", "Small", "Old Gym"]


def test_the_merchant_shown_is_the_latest_charge():
    rows = _charges("Netflix", "2026-08-01", 30, [1549] * 3)
    rows[-1]["merchant_name"] = "Netflix.com"
    assert _one(rows)["merchant"] == "Netflix.com"


# --- the monthly figure -------------------------------------------------------


def test_the_monthly_figure_for_a_weekly_and_a_monthly_series():
    weekly = _one(_charges("Meal Plan", "2026-11-20", 7, [3500] * 4))
    monthly = _one(_charges("Streamly", "2026-10-18", 30, [1000] * 3))
    # 3500 * 365.25 / 12 / 7 = 15218.75 -> 15219. A monthly bill counts once.
    assert monthly_cents([weekly]) == 15219
    assert monthly_cents([monthly]) == 1000
    assert monthly_cents([weekly, monthly]) == 15219 + 1000


def test_a_monthly_bill_counts_once_a_month_whatever_its_usual_gap():
    # Charged on the 31st, 30th and 31st: the usual gap is 30 or 31 days, and
    # dividing by it would count the bill a little under or over once a month.
    rent = _one(_charges("Maple Court Apts Rent", "2026-10-01", 31, [165000] * 3))
    phone = _one(_charges("Skyline Mobile", "2026-10-03", 28, [6400] * 3))
    assert monthly_cents([rent]) == 165000
    assert monthly_cents([phone]) == 6400


def test_a_four_week_rhythm_is_not_monthly():
    # 27 days is not a month: it counts by the days formula, and says its days.
    box = _one(_charges("Fresh Box", "2026-10-20", 27, [5000] * 3))
    assert monthly_cents([box]) == 5637  # 5000 * 365.25 / 12 / 27 = 5636.57
    assert box["every_days"] == 27


def test_a_lapsed_series_adds_nothing_to_the_monthly_figure():
    lapsed = _one(_charges("Old Gym", "2026-01-01", 30, [9900] * 3))
    assert lapsed["active"] is False
    assert monthly_cents([lapsed]) == 0


# --- through the API ----------------------------------------------------------


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("BLITZAVE_HOME", str(tmp_path))
    with TestClient(create_app(), base_url=URL) as client:
        yield client


def _put(rows, account="ACT-1"):
    """rows: (external_id, amount_cents, days_ago, description)."""
    conn = db.connect()
    try:
        user_id = users.get_or_create_user(conn)
        row_id = ingest.upsert_account(conn, user_id, AccountRow(
            external_id=account, account_type="asset", asset_type="checking",
            account_number=account[-1] * 4, bank_name="Bank", meta={"name": account}))
        for tx_id, cents, days_ago, description in rows:
            ingest.upsert_transaction(conn, user_id, row_id, TxRow(
                account_external_id=account, external_id=tx_id, amount_cents=cents,
                currency="USD", transaction_type="debit" if cents < 0 else "credit",
                purchased_on=(date.today() - timedelta(days=days_ago)).isoformat(),
                description=description))
    finally:
        conn.close()


def test_the_api_lists_series_with_display_strings(client):
    _put([(f"N{i}", -1549 if i < 3 else -1799, 100 - 30 * i, "Netflix") for i in range(4)]
         + [("W1", -1000, 5, "Corner Store")])
    body = client.get("/api/recurring").json()
    [series] = body["series"]
    assert (series["merchant"], series["every_display"], series["amount_display"]) == (
        "Netflix", "every month", "$17.99")
    assert series["price_change"]["from_display"] == "$15.49"
    assert series["price_change"]["to_display"] == "$17.99"
    # A monthly bill counts once a month.
    assert (body["monthly_cents"], body["monthly_display"]) == (1799, "$17.99")
    assert body["history_from"] == (date.today() - timedelta(days=100)).isoformat()


def test_an_empty_ledger_has_no_series_and_no_history(client):
    assert client.get("/api/recurring").json() == {
        "series": [], "monthly_cents": 0, "monthly_display": "$0.00", "history_from": None}


def test_credits_are_never_counted(client):
    _put([(f"P{i}", 250000, 90 - 30 * i, "Acme Payroll") for i in range(3)])
    assert client.get("/api/recurring").json()["series"] == []


def test_transfer_legs_are_never_counted(client):
    # A $500 move to savings each month: a series until its legs are paired.
    _put([(f"D{i}", -50000, 90 - 30 * i, "Move to savings") for i in range(3)])
    _put([(f"C{i}", 50000, 90 - 30 * i, "Move from checking") for i in range(3)], "ACT-2")
    assert [s["merchant"] for s in client.get("/api/recurring").json()["series"]] == [
        "Move to savings"]
    for i in range(3):
        paired = client.post("/api/transfers", json={"transaction_id": f"D{i}",
                                                     "counterpart_id": f"C{i}"})
        assert paired.status_code == 201
    assert client.get("/api/recurring").json()["series"] == []


# --- GET /api/transactions?merchant= -------------------------------------------


def _ids(client, **params):
    body = client.get("/api/transactions", params=params).json()
    return body["total"], sorted(t["id"] for t in body["transactions"])


def test_a_series_carries_the_key_it_was_grouped_under():
    [series] = find_series(_charges("STREAMLY MONTHLY", "2026-09-01", 30, [1549] * 3), TODAY)
    assert series["key"] == match_key("STREAMLY MONTHLY")


def test_merchant_returns_exactly_that_keys_rows_across_dates(client):
    _put([(f"S{i}", -1549, 400 - 30 * i, "STREAMLY MONTHLY") for i in range(14)]
         + [("G1", -2500, 10, "streamly monthly gift card"), ("W1", -900, 5, "Corner Store")])
    [series] = client.get("/api/recurring").json()["series"]
    total, ids = _ids(client, merchant=series["key"])
    assert total == 14
    assert ids == sorted(f"S{i}" for i in range(14))
    # Without the filter, nothing changes: every row is listed.
    assert _ids(client)[0] == 16


def test_merchant_is_an_exact_key_not_a_fuzzy_match(client):
    _put([("S1", -1549, 10, "STREAMLY MONTHLY"), ("G1", -2500, 5, "streamly monthly gift card")])
    assert _ids(client, merchant=match_key("STREAMLY MONTHLY"))[1] == ["S1"]
    assert _ids(client, merchant=match_key("streamly monthly gift card"))[1] == ["G1"]
    assert _ids(client, merchant="streamly")[0] == 0  # only part of a key


def test_an_unknown_merchant_has_no_rows(client):
    _put([("S1", -1549, 10, "STREAMLY MONTHLY")])
    assert client.get("/api/transactions", params={"merchant": "nobody"}).json() == {
        "total": 0, "limit": 100, "offset": 0, "transactions": []}


def test_merchant_shows_unpaired_credits_but_not_paired_legs(client):
    _put([("D1", -50000, 60, "Move to savings"), ("D2", -50000, 30, "Move to savings"),
          ("R1", 700, 20, "Move to savings")])
    _put([("C1", 50000, 60, "Move from checking")], "ACT-2")
    key = match_key("Move to savings")
    assert _ids(client, merchant=key)[0] == 3
    paired = client.post("/api/transfers", json={"transaction_id": "D1", "counterpart_id": "C1"})
    assert paired.status_code == 201
    total, _ = _ids(client, merchant=key)
    assert total == 2  # the paired leg is gone; the unpaired debit and credit stay
