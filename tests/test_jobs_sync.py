import json
import sqlite3
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

import httpx
import pytest

from blitzave import jobs
from blitzave.sources import simplefin
from blitzave.sources.base import AccountRow, Fetched, TxRow
from blitzave.store import accounts, categories, db, transactions, transfers, users

FIXTURE = json.loads(
    (Path(__file__).parent / "fixtures" / "simplefin_accounts.json").read_text()
)


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    monkeypatch.setenv("BLITZAVE_HOME", str(tmp_path))
    return tmp_path


def test_sync_requires_connection():
    with pytest.raises(jobs.SyncError):
        jobs.sync()


def test_sync_ingests_accounts_transactions_and_balances(monkeypatch):
    simplefin.store_access_url("https://u:p@bridge.simplefin.org/simplefin")
    monkeypatch.setattr(httpx, "get", lambda *a, **k: httpx.Response(200, json=FIXTURE))

    result = jobs.sync()

    assert result["accounts"] == 4  # 5 in the fixture, minus the skipped 401k account
    assert result["transactions"] == 11  # 10 posted, 1 pending
    assert result["balances"] == 4


def test_sync_sets_the_watermark(monkeypatch, isolated_home):
    simplefin.store_access_url("https://u:p@bridge.simplefin.org/simplefin")
    monkeypatch.setattr(httpx, "get", lambda *a, **k: httpx.Response(200, json=FIXTURE))

    jobs.sync()

    conn = sqlite3.connect(isolated_home / "blitzave.db")
    watermark = conn.execute(
        "SELECT watermark FROM job_runs WHERE job = ?", (jobs.SYNC_JOB,)
    ).fetchone()[0]
    conn.close()
    assert watermark is not None


def test_sync_twice_creates_no_duplicates(monkeypatch, isolated_home):
    simplefin.store_access_url("https://u:p@bridge.simplefin.org/simplefin")
    monkeypatch.setattr(httpx, "get", lambda *a, **k: httpx.Response(200, json=FIXTURE))

    jobs.sync()
    jobs.sync()

    conn = sqlite3.connect(isolated_home / "blitzave.db")
    account_count = conn.execute("SELECT COUNT(*) FROM accounts").fetchone()[0]
    transaction_count = conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
    balance_count = conn.execute("SELECT COUNT(*) FROM balances").fetchone()[0]
    conn.close()

    assert account_count == 4
    assert transaction_count == 11
    assert balance_count == 4  # same (account_id, as_of) — overwritten, not duplicated


def test_sync_surfaces_revoked_access_as_sync_error(monkeypatch):
    simplefin.store_access_url("https://u:p@bridge.simplefin.org/simplefin")
    monkeypatch.setattr(httpx, "get", lambda *a, **k: httpx.Response(403, text="forbidden"))

    with pytest.raises(jobs.SyncError):
        jobs.sync()


def test_corrected_account_type_survives_the_next_sync(monkeypatch, isolated_home):
    # TODOS.md task 6's exact done-criteria.
    simplefin.store_access_url("https://u:p@bridge.simplefin.org/simplefin")
    monkeypatch.setattr(httpx, "get", lambda *a, **k: httpx.Response(200, json=FIXTURE))

    jobs.sync()  # first sync: Chase account guessed as asset/checking

    checking_external_id = "ACT-chase-0001"
    conn = db.connect()
    accounts.update_account_type(conn, checking_external_id, "asset", "savings", None)
    conn.close()

    jobs.sync()  # resync: upsert_account must not touch the existing row at all

    conn = db.connect()
    asset_type = conn.execute(
        "SELECT asset_type FROM assets a "
        "JOIN accounts acc ON acc.id = a.account_id "
        "WHERE acc.external_id = ?",
        (checking_external_id,),
    ).fetchone()[0]
    conn.close()
    assert asset_type == "savings"  # not reverted back to "checking"


def test_sync_month_fetches_exactly_that_month(monkeypatch):
    simplefin.store_access_url("https://u:p@bridge.simplefin.org/simplefin")
    captured = []
    monkeypatch.setattr(
        httpx, "get", lambda *a, params=None, **k: captured.append(params) or httpx.Response(200, json=FIXTURE)
    )

    result = jobs.sync_month(2025, 12)

    assert captured[0]["start-date"] == int(datetime(2025, 12, 1, tzinfo=UTC).timestamp())
    assert captured[0]["end-date"] == int(datetime(2026, 1, 1, tzinfo=UTC).timestamp())  # December rolls into the next year
    assert result["month"] == "2025-12"
    assert result["transactions"] == 11


def test_sync_month_leaves_the_watermark_alone(monkeypatch, isolated_home):
    # The watermark marks how far the recent sync reached; syncing an old
    # month must not move it, or the next startup sync would skip a gap.
    simplefin.store_access_url("https://u:p@bridge.simplefin.org/simplefin")
    monkeypatch.setattr(httpx, "get", lambda *a, **k: httpx.Response(200, json=FIXTURE))

    jobs.sync_month(2025, 5)

    conn = sqlite3.connect(isolated_home / "blitzave.db")
    row = conn.execute("SELECT watermark FROM job_runs WHERE job = ?", (jobs.SYNC_JOB,)).fetchone()
    conn.close()
    assert row is None


def test_sync_month_twice_creates_no_duplicates(monkeypatch, isolated_home):
    simplefin.store_access_url("https://u:p@bridge.simplefin.org/simplefin")
    monkeypatch.setattr(httpx, "get", lambda *a, **k: httpx.Response(200, json=FIXTURE))

    jobs.sync()
    jobs.sync_month(2026, 10)

    conn = sqlite3.connect(isolated_home / "blitzave.db")
    transaction_count = conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
    conn.close()
    assert transaction_count == 11


def test_sync_month_requires_connection():
    with pytest.raises(jobs.SyncError):
        jobs.sync_month(2026, 10)


# --- automatic transfer and refund matching (TODOS.md P0.2) -----------------


def _card_and_checking(transactions):
    """A Fetched with one checking account and one card, and the given
    (account, id, cents, posted, description) rows."""
    return Fetched(
        accounts=[
            AccountRow(external_id="checking", account_type="asset", account_number="3333",
                       bank_name="Demo bank", asset_type="checking"),
            AccountRow(external_id="card", account_type="liability", account_number="1111",
                       issuer_name="Demo card", liability_type="credit_card"),
        ],
        transactions=[
            TxRow(account_external_id=account, external_id=ext, amount_cents=cents,
                  currency="USD", transaction_type="debit" if cents < 0 else "credit",
                  purchased_on=posted, description=description)
            for account, ext, cents, posted, description in transactions
        ],
        balances=[],
    )


def _serve(monkeypatch, fetched):
    monkeypatch.setattr(simplefin, "is_connected", lambda: True)
    monkeypatch.setattr(simplefin, "fetch", lambda since, until=None: fetched)


def test_sync_links_the_fixture_card_credit_as_a_refund(monkeypatch):
    # "Platinum Walmart+ Credit" cancels "Walmart+ Member" exactly; the
    # partial Costco credit stays activity.
    simplefin.store_access_url("https://u:p@bridge.simplefin.org/simplefin")
    monkeypatch.setattr(httpx, "get", lambda *a, **k: httpx.Response(200, json=FIXTURE))

    result = jobs.sync()

    assert result["transfers_matched"] == 0
    assert result["refunds_matched"] == 1
    conn = db.connect()
    [pair] = transfers.list_transfers(conn)
    conn.close()
    assert pair["same_account"]
    assert pair["debit"]["description"] == "Walmart+ Member 10/28009666546 AR"
    assert pair["credit"]["description"] == "Platinum Walmart+ Credit"
    assert pair["matched_by"] == "rule"


def test_sync_turns_a_card_payment_into_one_transfer_and_zero_spending(monkeypatch):
    # TODOS.md task 7: a card payment becomes one transfer and zero spending,
    # and the purchase on the card is counted once, at the charge.
    _serve(monkeypatch, _card_and_checking([
        ("card", "dinner", -6400, "2026-10-01", "LA LA LAND KIND CAFE"),
        ("checking", "pay", -6400, "2026-10-09", "CHASE CARD AUTOPAY"),
        ("card", "paid", 6400, "2026-10-11", "AUTOMATIC PAYMENT - THANK YOU"),
    ]))

    result = jobs.sync()

    assert result["transfers_matched"] == 1
    conn = db.connect()
    [transfer] = transfers.list_transfers(conn)
    _, uncategorized = categories.summary(conn, "2026-10-01", "2026-10-31")
    conn.close()
    assert (transfer["debit"]["id"], transfer["credit"]["id"]) == ("pay", "paid")
    assert transfer["matched_by"] == "rule"
    assert transfer["transfer_date"] == "2026-10-11"
    assert uncategorized == -6400  # only the dinner


def test_sync_never_turns_a_card_refund_into_a_transfer(monkeypatch):
    # TODOS.md task 7: a $50 card refund beside an unrelated $50 checking debit.
    _serve(monkeypatch, _card_and_checking([
        ("checking", "venmo", -5000, "2026-10-03", "VENMO SARAH"),
        ("card", "refund", 5000, "2026-10-04", "AMAZON MKTPL REFUND"),
    ]))

    result = jobs.sync()

    assert (result["transfers_matched"], result["refunds_matched"]) == (0, 0)


def test_sync_leaves_cash_out_and_a_same_size_deposit_in_checking_alone(monkeypatch):
    # The same amount match links a card credit, but never two checking rows.
    _serve(monkeypatch, _card_and_checking([
        ("checking", "atm", -10000, "2026-10-01", "ATM WITHDRAWAL 123 MAIN ST"),
        ("checking", "deposit", 10000, "2026-10-03", "MOBILE DEPOSIT"),
        ("card", "charge", -1402, "2026-10-20", "WALMART+ MEMBER"),
        ("card", "credit", 1402, "2026-10-21", "PLATINUM WALMART+ CREDIT"),
    ]))

    result = jobs.sync()

    assert result["refunds_matched"] == 1  # only the card pair
    conn = db.connect()
    [pair] = transfers.list_transfers(conn)
    conn.close()
    assert pair["debit"]["id"] == "charge"


def test_sync_never_relinks_a_pair_the_user_unlinked(monkeypatch):
    # TODOS.md task 7: unlinking sticks.
    _serve(monkeypatch, _card_and_checking([
        ("checking", "pay", -6400, "2026-10-09", "CHASE CARD AUTOPAY"),
        ("card", "paid", 6400, "2026-10-10", "PAYMENT THANK YOU"),
    ]))
    jobs.sync()
    conn = db.connect()
    [transfer] = transfers.list_transfers(conn)
    transfers.delete_transfer(conn, transfer["id"])
    conn.close()

    result = jobs.sync()

    assert result["transfers_matched"] == 0
    conn = db.connect()
    assert transfers.list_transfers(conn) == []
    conn.close()


def test_first_match_looks_at_all_history_then_only_the_fetched_range(monkeypatch):
    old = [
        ("checking", "old-pay", -6400, "2026-01-09", "CHASE CARD AUTOPAY"),
        ("card", "old-paid", 6400, "2026-01-10", "PAYMENT THANK YOU"),
    ]
    new = [
        ("checking", "pay", -7100, "2026-10-09", "CHASE CARD AUTOPAY"),
        ("card", "paid", 7100, "2026-10-10", "PAYMENT THANK YOU"),
    ]
    seen = []
    real_unlinked_legs = transfers.unlinked_legs

    def spy(conn, start):
        seen.append(start)
        return real_unlinked_legs(conn, start)

    monkeypatch.setattr(transfers, "unlinked_legs", spy)

    _serve(monkeypatch, _card_and_checking(old + new))
    assert jobs.sync()["transfers_matched"] == 2
    _serve(monkeypatch, _card_and_checking(new))
    jobs.sync()

    assert seen == [None, "2026-10-05"]  # 2026-10-09 minus two 2-day windows



# --- Accounts SimpleFIN no longer returns (maintainer call, 2026-11-30) ---


def _payload(*, drop=(), rename=None, errors=()):
    """FIXTURE with some accounts left out, one account's id changed (a
    reconnect), and SimpleFIN's errors list set."""
    payload = json.loads(json.dumps(FIXTURE))
    payload["accounts"] = [a for a in payload["accounts"] if a["id"] not in drop]
    for account in payload["accounts"]:
        if rename and account["id"] == rename[0]:
            account["id"] = rename[1]
    payload["errors"] = list(errors)
    return payload


def _serve_payload(monkeypatch, payload, captured=None):
    def get(*a, params=None, **k):
        if captured is not None:
            captured.append(params)
        return httpx.Response(200, json=payload)

    monkeypatch.setattr(httpx, "get", get)


def _external_ids():
    conn = db.connect()
    try:
        return {row[0] for row in conn.execute("SELECT external_id FROM accounts")}
    finally:
        conn.close()


def _chase_row_id(conn, external_id):
    return conn.execute("SELECT id FROM accounts WHERE external_id = ?", (external_id,)).fetchone()[
        0
    ]


def test_a_relinked_account_keeps_its_row_name_job_and_categories(monkeypatch):
    # Same name, same last four, new SimpleFIN id: the account carries on under
    # the new id (and the same display_name never collides with itself).
    simplefin.store_access_url("https://u:p@bridge.simplefin.org/simplefin")
    _serve_payload(monkeypatch, FIXTURE)
    jobs.sync()
    conn = db.connect()
    row_id = _chase_row_id(conn, "ACT-chase-0001")
    accounts.rename_account(conn, "ACT-chase-0001", "My checking")
    accounts.update_account_type(conn, "ACT-chase-0001", "asset", "savings", None)
    user_id = conn.execute("SELECT id FROM users").fetchone()[0]
    plan = {
        "budget_cents": 1000,
        "schedule": "recurring",
        "period_months": 1,
        "target_on": None,
        "ends_on": None,
    }
    coffee = categories.create_category(conn, user_id, "Coffee", "expense", plan)["id"]
    txn_id = conn.execute(
        "SELECT id FROM transactions WHERE external_id = 'TXN-chase-0001'"
    ).fetchone()[0]
    transactions.set_category(conn, [txn_id], coffee)
    conn.close()

    _serve_payload(monkeypatch, _payload(rename=("ACT-chase-0001", "ACT-chase-0002")))
    result = jobs.sync()

    assert result["accounts_joined"] == 1
    assert "ACT-chase-0002" in _external_ids() and "ACT-chase-0001" not in _external_ids()
    conn = db.connect()
    assert _chase_row_id(conn, "ACT-chase-0002") == row_id
    assert conn.execute("SELECT COUNT(*) FROM accounts").fetchone()[0] == 4
    meta = json.loads(
        conn.execute("SELECT meta FROM accounts WHERE id = ?", (row_id,)).fetchone()[0]
    )
    assert meta["nickname"] == "My checking"
    assert (
        conn.execute("SELECT asset_type FROM assets WHERE account_id = ?", (row_id,)).fetchone()[0]
        == "savings"
    )
    rows = conn.execute(
        "SELECT external_id, status, categories_set_by FROM transactions WHERE account_id = ?",
        (row_id,),
    ).fetchall()
    conn.close()
    assert len(rows) == 3  # no duplicates; one of them pending
    assert sum(r[1] == "pending" for r in rows) == 1
    assert [r[2] for r in rows if r[0] == "TXN-chase-0001"] == ["user"]  # its category stayed


def _history(days, *, same_day_pair=True):
    """One checking account (asset-1234) with a row per day for the last `days`
    days, plus two same-day, same-amount rows five days back."""
    today = date.today()
    rows = []
    for i in range(days):
        day = today - timedelta(days=i + 1)
        rows.append((day, f"-{10 + i}.00"))
    if same_day_pair:
        day = today - timedelta(days=5)
        rows += [(day, "-7.77"), (day, "-7.77")]
    return rows


def _chase_payload(account_id, rows, id_prefix):
    payload = _payload(drop={a["id"] for a in FIXTURE["accounts"] if a["id"] != "ACT-chase-0001"})
    chase = payload["accounts"][0]
    chase["id"] = account_id
    chase["transactions"] = [
        {
            "id": f"{id_prefix}-{n}",
            "posted": int(datetime.combine(day, time(12), UTC).timestamp()),
            "amount": amount,
            "description": f"ROW {n}",
            "payee": f"Row {n}",
            "pending": False,
        }
        for n, (day, amount) in enumerate(rows)
    ]
    return payload


def _per_day(conn, row_id):
    return conn.execute(
        "SELECT purchased_on, COUNT(*), SUM(amount_cents) FROM transactions "
        "WHERE account_id = ? GROUP BY purchased_on ORDER BY purchased_on",
        (row_id,),
    ).fetchall()


def test_a_relinked_account_keeps_120_days_and_counts_the_overlap_once(monkeypatch):
    simplefin.store_access_url("https://u:p@bridge.simplefin.org/simplefin")
    old_rows = _history(120)
    _serve_payload(monkeypatch, _chase_payload("ACT-old", old_rows, "OLD"))
    jobs.sync()
    conn = db.connect()
    row_id = _chase_row_id(conn, "ACT-old")
    before = _per_day(conn, row_id)
    conn.close()
    assert sum(r[1] for r in before) == 122

    # Linked again: new ids, only the last 90 days of the same rows, two new days.
    today = date.today()
    recent = [r for r in old_rows if r[0] > today - timedelta(days=90)]
    new_days = [(today, "-3.33"), (today, "-4.44")]
    _serve_payload(monkeypatch, _chase_payload("ACT-new", recent + new_days, "NEW"))
    result = jobs.sync()

    assert result["accounts_joined"] == 1
    conn = db.connect()
    assert _chase_row_id(conn, "ACT-new") == row_id
    after = _per_day(conn, row_id)
    conn.close()
    assert after == sorted(
        before
        + [
            (today.isoformat(), 2, -333 - 444),
        ]
    )
    pair_day = (today - timedelta(days=5)).isoformat()
    assert next(r for r in after if r[0] == pair_day)[1] == 3  # one daily row + the pair, as before


def test_a_late_post_inside_the_overlap_is_inserted_not_dropped(monkeypatch):
    simplefin.store_access_url("https://u:p@bridge.simplefin.org/simplefin")
    old_rows = _history(10, same_day_pair=False)
    _serve_payload(monkeypatch, _chase_payload("ACT-old", old_rows, "OLD"))
    jobs.sync()
    late = (date.today() - timedelta(days=3), "-99.99")  # the old link never saw it

    _serve_payload(monkeypatch, _chase_payload("ACT-new", old_rows + [late], "NEW"))
    jobs.sync()

    conn = db.connect()
    row_id = _chase_row_id(conn, "ACT-new")
    count = conn.execute(
        "SELECT COUNT(*) FROM transactions WHERE account_id = ?", (row_id,)
    ).fetchone()[0]
    has_late = conn.execute(
        "SELECT COUNT(*) FROM transactions WHERE account_id = ? AND amount_cents = -9999", (row_id,)
    ).fetchone()[0]
    conn.close()
    assert count == 11 and has_late == 1


def test_a_pending_row_on_a_relinked_account_is_updated_not_doubled(monkeypatch):
    # The old link's pending row (same amount and day) is taken over by the new
    # link's row, so it updates as any pending row does; nothing counts twice.
    simplefin.store_access_url("https://u:p@bridge.simplefin.org/simplefin")
    _serve_payload(monkeypatch, FIXTURE)
    jobs.sync()
    payload = _payload(rename=("ACT-chase-0001", "ACT-chase-0002"))
    for tx in payload["accounts"][0]["transactions"]:
        tx["id"] = tx["id"].replace("TXN-chase", "NEWTXN-chase")
    _serve_payload(monkeypatch, payload)

    result = jobs.sync()

    assert result["pending_removed"] == 0
    conn = db.connect()
    rows = conn.execute(
        "SELECT t.external_id, t.status FROM transactions t JOIN accounts a ON a.id = t.account_id "
        "WHERE a.external_id = 'ACT-chase-0002' ORDER BY t.id"
    ).fetchall()
    conn.close()
    assert len(rows) == 3
    assert all(r[0].startswith("NEWTXN-") for r in rows)
    assert [r[1] for r in rows].count("pending") == 1


def test_an_account_that_holds_a_goal_keeps_it_when_relinked(monkeypatch):
    simplefin.store_access_url("https://u:p@bridge.simplefin.org/simplefin")
    _serve_payload(monkeypatch, FIXTURE)
    jobs.sync()
    conn = db.connect()
    accounts.update_account_type(conn, "ACT-chase-0001", "asset", "targeted", None)
    user_id = conn.execute("SELECT id FROM users").fetchone()[0]
    plan = {
        "budget_cents": 50000,
        "schedule": "once",
        "period_months": None,
        "target_on": "2027-05-06",
        "ends_on": None,
    }
    categories.create_category(
        conn,
        user_id,
        "Emergency fund",
        "savings",
        plan,
        {"goal_level": "critical", "account_id": "ACT-chase-0001"},
    )
    row_id = _chase_row_id(conn, "ACT-chase-0001")
    conn.close()

    _serve_payload(monkeypatch, _payload(rename=("ACT-chase-0001", "ACT-chase-0002")))
    jobs.sync()

    conn = db.connect()
    assert (
        conn.execute("SELECT account_id FROM categories WHERE name = 'Emergency fund'").fetchone()[
            0
        ]
        == row_id
    )
    assert _chase_row_id(conn, "ACT-chase-0002") == row_id
    conn.close()


def test_two_live_accounts_are_never_merged(monkeypatch):
    # A stored account that is still in the answer is not a relink: the new one
    # with the same last four is refused by the schema, and nothing is taken.
    simplefin.store_access_url("https://u:p@bridge.simplefin.org/simplefin")
    _serve_payload(monkeypatch, FIXTURE)
    jobs.sync()
    payload = json.loads(json.dumps(FIXTURE))
    twin = json.loads(json.dumps(payload["accounts"][0]))
    twin["id"] = "ACT-chase-twin"
    payload["accounts"].append(twin)
    _serve_payload(monkeypatch, payload)

    with pytest.raises(sqlite3.IntegrityError):
        jobs.sync()

    assert "ACT-chase-0001" in _external_ids() and "ACT-chase-twin" not in _external_ids()


def test_a_missing_account_is_kept_with_all_its_data(monkeypatch):
    simplefin.store_access_url("https://u:p@bridge.simplefin.org/simplefin")
    _serve_payload(monkeypatch, FIXTURE)
    jobs.sync()
    conn = db.connect()
    kept = conn.execute("SELECT id FROM accounts WHERE external_id = 'ACT-chase-0001'").fetchone()[
        0
    ]
    before = [
        conn.execute(f"SELECT COUNT(*) FROM {table} WHERE account_id = ?", (kept,)).fetchone()[0]
        for table in ("transactions", "balances", "assets", "liabilities")
    ]
    conn.close()

    _serve_payload(monkeypatch, _payload(drop={"ACT-chase-0001"}))
    result = jobs.sync()

    conn = db.connect()
    after = [
        conn.execute(f"SELECT COUNT(*) FROM {table} WHERE account_id = ?", (kept,)).fetchone()[0]
        for table in ("transactions", "balances", "assets", "liabilities")
    ]
    untracked = jobs.untracked_accounts(conn)
    conn.close()
    assert after == before and before[0] == 3
    assert "accounts_joined" in result and result["accounts_joined"] == 0
    assert "ACT-chase-0001" in _external_ids()
    assert untracked == {"ACT-chase-0001"}


def test_nothing_changes_when_simplefin_reports_an_error(monkeypatch):
    simplefin.store_access_url("https://u:p@bridge.simplefin.org/simplefin")
    _serve_payload(monkeypatch, FIXTURE)
    jobs.sync()

    _serve_payload(
        monkeypatch, _payload(drop={"ACT-chase-0001"}, errors=["Chase needs you to sign in again"])
    )
    result = jobs.sync()

    assert result["accounts_joined"] == 0
    assert "ACT-chase-0001" in _external_ids()


def test_nothing_changes_when_simplefin_returns_no_accounts(monkeypatch):
    simplefin.store_access_url("https://u:p@bridge.simplefin.org/simplefin")
    _serve_payload(monkeypatch, FIXTURE)
    jobs.sync()

    _serve_payload(monkeypatch, {"errors": [], "accounts": []})
    result = jobs.sync()

    assert result["accounts_joined"] == 0
    assert len(_external_ids()) == 4


def test_an_account_holding_a_goal_that_goes_missing_is_kept(monkeypatch):
    simplefin.store_access_url("https://u:p@bridge.simplefin.org/simplefin")
    _serve_payload(monkeypatch, FIXTURE)
    jobs.sync()
    conn = db.connect()
    accounts.update_account_type(conn, "ACT-chase-0001", "asset", "targeted", None)
    user_id = conn.execute("SELECT id FROM users").fetchone()[0]
    plan = {
        "budget_cents": 50000,
        "schedule": "once",
        "period_months": None,
        "target_on": "2027-05-06",
        "ends_on": None,
    }
    categories.create_category(
        conn,
        user_id,
        "Emergency fund",
        "savings",
        plan,
        {"goal_level": "critical", "account_id": "ACT-chase-0001"},
    )
    conn.close()

    _serve_payload(monkeypatch, _payload(drop={"ACT-chase-0001"}))
    jobs.sync()

    assert "ACT-chase-0001" in _external_ids()


def test_a_new_account_gets_the_first_sync_window(monkeypatch):
    simplefin.store_access_url("https://u:p@bridge.simplefin.org/simplefin")
    _serve_payload(monkeypatch, _payload(drop={"ACT-chase-0001"}))
    jobs.sync()

    captured = []
    _serve_payload(monkeypatch, FIXTURE, captured)  # Chase appears for the first time
    result = jobs.sync()

    first_window = date.today() - timedelta(days=jobs.INITIAL_LOOKBACK_DAYS)
    assert len(captured) == 2  # the usual fetch, then the wider one
    assert captured[1]["start-date"] == int(datetime.combine(first_window, time.min, UTC).timestamp())
    assert result["since"] == first_window.isoformat()


def test_the_first_sync_stays_inside_simplefins_90_days(monkeypatch):
    # SimpleFIN serves 90 days and notes "date range was capped" on a request
    # that reaches further, which Home would quote. The window starts at
    # midnight UTC, so even at the very end of the laptop's day it's inside.
    simplefin.store_access_url("https://u:p@bridge.simplefin.org/simplefin")
    captured = []
    _serve_payload(monkeypatch, FIXTURE, captured)
    jobs.sync()

    last_moment = datetime.combine(date.today(), time.max).timestamp()
    assert last_moment - captured[0]["start-date"] < 90 * 24 * 60 * 60


def test_no_new_account_means_one_fetch(monkeypatch):
    simplefin.store_access_url("https://u:p@bridge.simplefin.org/simplefin")
    _serve_payload(monkeypatch, FIXTURE)
    jobs.sync()

    captured = []
    _serve_payload(monkeypatch, FIXTURE, captured)
    jobs.sync()

    assert len(captured) == 1


# --- The Remove button (maintainer call, 2026-11-30): untracked accounts only ---


def _sync_with_chase_left_out(monkeypatch):
    """Chase synced once, then left out of a sync that reported an error, so
    the sync kept it: it's stored but SimpleFIN no longer returns it."""
    simplefin.store_access_url("https://u:p@bridge.simplefin.org/simplefin")
    _serve_payload(monkeypatch, FIXTURE)
    jobs.sync()
    _serve_payload(monkeypatch, _payload(drop={"ACT-chase-0001"}, errors=["Chase is down"]))
    jobs.sync()


def test_an_account_simplefin_no_longer_returns_can_be_removed(monkeypatch, isolated_home):
    _sync_with_chase_left_out(monkeypatch)

    jobs.remove_account("ACT-chase-0001")

    assert "ACT-chase-0001" not in _external_ids()
    assert list((isolated_home / "backups").glob("blitzave-removal-*.db"))
    conn = db.connect()
    assert jobs.untracked_accounts(conn) == set()
    conn.close()


def test_an_account_simplefin_still_returns_cannot_be_removed(monkeypatch):
    simplefin.store_access_url("https://u:p@bridge.simplefin.org/simplefin")
    _serve_payload(monkeypatch, FIXTURE)
    jobs.sync()

    with pytest.raises(accounts.AccountStillTrackedError):
        jobs.remove_account("ACT-chase-0001")
    assert "ACT-chase-0001" in _external_ids()


def test_an_account_that_comes_back_is_tracked_again(monkeypatch):
    _sync_with_chase_left_out(monkeypatch)
    _serve_payload(monkeypatch, FIXTURE)
    jobs.sync()

    with pytest.raises(accounts.AccountStillTrackedError):
        jobs.remove_account("ACT-chase-0001")


def test_removing_an_untracked_account_that_holds_a_goal_is_refused(monkeypatch):
    simplefin.store_access_url("https://u:p@bridge.simplefin.org/simplefin")
    _serve_payload(monkeypatch, FIXTURE)
    jobs.sync()
    conn = db.connect()
    accounts.update_account_type(conn, "ACT-chase-0001", "asset", "targeted", None)
    user_id = conn.execute("SELECT id FROM users").fetchone()[0]
    plan = {"budget_cents": 50000, "schedule": "once", "period_months": None,
            "target_on": "2027-05-06", "ends_on": None}
    categories.create_category(
        conn, user_id, "Emergency fund", "savings", plan,
        {"goal_level": "critical", "account_id": "ACT-chase-0001"},
    )
    conn.close()
    _serve_payload(monkeypatch, _payload(drop={"ACT-chase-0001"}))
    jobs.sync()  # clean; the account stays

    with pytest.raises(accounts.AccountHoldsGoalsError):
        jobs.remove_account("ACT-chase-0001")
    assert "ACT-chase-0001" in _external_ids()


def test_removing_an_unknown_account_is_not_found():
    with pytest.raises(accounts.AccountNotFoundError):
        jobs.remove_account("ACT-nope")


# --- Accounts left out are named (TODOS.md P1.13) ---


def _answer(monkeypatch, payload):
    monkeypatch.setattr(httpx, "get", lambda *a, **k: httpx.Response(200, json=payload))


def _stored_skipped():
    conn = db.connect()
    try:
        return jobs.skipped_accounts(conn)
    finally:
        conn.close()


def test_sync_keeps_the_skipped_list_and_each_sync_replaces_it(monkeypatch):
    simplefin.store_access_url("https://u:p@bridge.simplefin.org/simplefin")
    _answer(monkeypatch, FIXTURE)
    jobs.sync()
    assert _stored_skipped() == [{"name": "401k Rollover IRA", "bank_name": "Fidelity"}]

    other = json.loads(json.dumps(FIXTURE))
    for account in other["accounts"]:
        if account["id"] == "ACT-fidelity-401k":
            account["name"] = "Home Mortgage"
    _answer(monkeypatch, other)
    jobs.sync()
    assert _stored_skipped() == [{"name": "Home Mortgage", "bank_name": "Fidelity"}]

    kept = [a for a in FIXTURE["accounts"] if a["id"] != "ACT-fidelity-401k"]
    without = {**FIXTURE, "accounts": kept}
    _answer(monkeypatch, without)
    jobs.sync()
    assert _stored_skipped() == []
    conn = db.connect()
    try:
        meta = users.get_meta(conn, users.get_or_create_user(conn))
    finally:
        conn.close()
    assert "skipped_accounts" not in meta


def test_an_answer_of_only_skipped_accounts_still_names_them(monkeypatch):
    # Someone whose only connected account is an IRA sees it named, not nothing.
    simplefin.store_access_url("https://u:p@bridge.simplefin.org/simplefin")
    only = [a for a in FIXTURE["accounts"] if a["id"] == "ACT-fidelity-401k"]
    _answer(monkeypatch, {**FIXTURE, "accounts": only})
    jobs.sync()
    assert _stored_skipped() == [{"name": "401k Rollover IRA", "bank_name": "Fidelity"}]


def test_an_empty_answer_leaves_the_skipped_list_alone(monkeypatch):
    simplefin.store_access_url("https://u:p@bridge.simplefin.org/simplefin")
    _answer(monkeypatch, FIXTURE)
    jobs.sync()

    _answer(monkeypatch, {"errors": [], "accounts": []})
    jobs.sync()

    assert _stored_skipped() == [{"name": "401k Rollover IRA", "bank_name": "Fidelity"}]
