"""Does an account's balance add up? (TODOS.md P0.11.) All data is made up."""

import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from blitzave import assistant, demo, jobs
from blitzave.__main__ import URL
from blitzave.api.app import create_app
from blitzave.refine.reconcile import reconcile
from blitzave.sources.base import AccountRow, BalanceRow, Fetched, TxRow
from blitzave.store import accounts, db, export, ingest, users
from blitzave.words.reconcile import reconciliation_line

ACCOUNT = AccountRow(
    external_id="sav",
    account_type="asset",
    account_number="5150",
    bank_name="Made-up Bank",
    asset_type="savings",
    meta={"name": "Savings"},
)
CHECKING = AccountRow(
    "chk", "asset", "4821", bank_name="Made-up Bank", asset_type="checking",
    meta={"name": "Checking"},
)


def _tx(ext, cents, purchased_on, description="MADE-UP SHOP", account="sav"):
    kind = "debit" if cents < 0 else "credit"
    return TxRow(account, ext, cents, "USD", kind, purchased_on, description)


def _answer(balance_cents, as_of, *rows, accounts=(ACCOUNT,)):
    return Fetched(
        accounts=list(accounts),
        transactions=list(rows),
        balances=[BalanceRow(a.external_id, as_of, balance_cents) for a in accounts],
    )


class Bank:
    """Each sync gets whatever answer it holds now."""

    answer = None

    def is_connected(self):
        return True

    def fetch(self, since, until=None):
        return self.answer


@pytest.fixture
def bank(tmp_path, monkeypatch):
    monkeypatch.setenv("BLITZAVE_HOME", str(tmp_path))
    source = Bank()
    monkeypatch.setattr(jobs, "PROFILE", jobs.Profile("live", tmp_path, source))
    return source


def _sync(bank, answer):
    bank.answer = answer
    jobs.sync()


def _client():
    return TestClient(create_app(), base_url=URL)  # no `with`: no startup sync


def _check(account_id="sav"):
    rows = _client().get("/api/accounts").json()
    return next(a for a in rows if a["id"] == account_id)["reconciliation"]


T1 = _tx("t1", -12_00, "2026-11-18", "MADE-UP GROCER")
SYNC_A = _answer(1_000_00, "2026-11-20", T1)
T2 = _tx("t2", -45_00, "2026-11-21", "MADE-UP CAFE")
T3 = _tx("t3", 1_500_00, "2026-11-22", "MADE-UP PAYROLL")


# --- the pure rule -------------------------------------------------------------

START = {"as_of": "2026-11-20", "balance_cents": 100000}


def _latest(cents, as_of="2026-11-22"):
    return {"as_of": as_of, "balance_cents": cents}


def _row(bank_posted_on, cents):
    return {"bank_posted_on": bank_posted_on, "amount_cents": cents}


def test_rows_that_arrived_since_the_start_add_up_to_the_new_balance():
    arrived = [_row("2026-11-21", -4500), _row("2026-11-22", 150000)]
    result = reconcile(START, _latest(245500), arrived)
    assert result["status"] == "matches"
    assert result["expected_cents"] == 245500
    assert result["gap_cents"] == 0
    assert result["since"] == "2026-11-20"
    assert result["as_of"] == "2026-11-22"


def test_a_missing_row_leaves_a_gap():
    arrived = [_row("2026-11-21", -4500), _row("2026-11-22", 150000)]
    result = reconcile(START, _latest(241290), arrived)
    assert result["status"] == "off"
    assert result["expected_cents"] == 245500
    assert result["gap_cents"] == 4210


def test_a_row_counted_twice_leaves_a_gap():
    arrived = [_row("2026-11-21", -4500), _row("2026-11-21", -4500), _row("2026-11-22", 150000)]
    result = reconcile(START, _latest(245500), arrived)
    assert result["status"] == "off"
    assert result["expected_cents"] == 241000
    assert result["gap_cents"] == 4500


def test_a_row_with_its_sign_flipped_leaves_twice_its_amount():
    arrived = [_row("2026-11-21", 4500), _row("2026-11-22", 150000)]
    result = reconcile(START, _latest(245500), arrived)
    assert result["status"] == "off"
    assert result["expected_cents"] == 254500
    assert result["gap_cents"] == 9000


def test_a_row_dated_before_the_start_that_arrived_later_counts():
    result = reconcile(START, _latest(98000), [_row("2026-11-17", -2000)])
    assert result["status"] == "matches"


def test_an_old_month_filled_in_later_is_already_in_the_start():
    arrived = [
        _row("2026-09-14", -6000),
        _row("2026-11-12", -1000),  # 8 days before the start
        _row("2026-11-13", -500),  # exactly 7 days before
    ]
    assert reconcile(START, _latest(99500), arrived)["status"] == "matches"


def test_a_card_adds_up_with_the_same_signs():
    start = {"as_of": "2026-11-20", "balance_cents": -86723}
    arrived = [_row("2026-11-21", -1402), _row("2026-11-21", 20000)]
    assert reconcile(start, _latest(-68125), arrived)["status"] == "matches"


def test_nothing_arrived_and_nothing_moved_matches():
    result = reconcile(START, _latest(100000, "2026-11-20"), [])
    assert result["status"] == "matches"
    assert result["gap_cents"] == 0


def test_a_row_on_the_start_day_that_arrived_later_counts():
    result = reconcile(START, _latest(99550, "2026-11-20"), [_row("2026-11-20", -450)])
    assert result["status"] == "matches"


# --- the words -----------------------------------------------------------------


def test_both_lines_read_as_an_ally():
    arrived = [_row("2026-11-21", -4500), _row("2026-11-22", 150000)]
    matches = reconcile(START, _latest(245500), arrived)
    off = reconcile(START, _latest(241290), arrived)
    assert reconciliation_line("Savings", matches) == "Savings matches what the bank reports."
    assert reconciliation_line("Savings", off) == (
        "Savings is $42.10 off from what the bank reports; "
        "some transactions may not have come through yet."
    )
    results = [matches] + [
        {**off, "gap_cents": gap} for gap in (1, 4210, 1234567)
    ]
    for result in results:
        line = reconciliation_line("Savings", result)
        assert not assistant.NOT_ALLY.search(line)
        for word in ("error", "warning", "wrong", "fail", "!"):
            assert word not in line.lower()


# --- the store -----------------------------------------------------------------


@pytest.fixture
def conn(tmp_path):
    connection = sqlite3.connect(tmp_path / "test.db")
    connection.execute("PRAGMA foreign_keys = ON")
    db.migrate(connection)
    yield connection
    connection.close()


@pytest.fixture
def started(conn):
    """One account, one row (id 1), two balances, and the check started."""
    user_id = users.get_or_create_user(conn)
    account_id = ingest.upsert_account(conn, user_id, ACCOUNT)
    ingest.upsert_transaction(conn, user_id, account_id, T1)
    ingest.upsert_balance(conn, account_id, BalanceRow("sav", "2026-11-19", 101200))
    ingest.upsert_balance(conn, account_id, BalanceRow("sav", "2026-11-20", 100000))
    ingest.start_reconciling(conn, {account_id})
    return user_id, account_id


def _meta(conn, account_id):
    return json.loads(conn.execute("SELECT meta FROM accounts WHERE id = ?", (account_id,)).fetchone()[0])


def test_the_check_starts_once_at_the_balance_just_recorded(conn, started):
    user_id, account_id = started
    expected = {
        "as_of": "2026-11-20", "balance_cents": 100000, "last_transaction_id": 1, "pending_ids": []
    }
    assert _meta(conn, account_id)["reconciliation_start"] == expected

    ingest.upsert_transaction(conn, user_id, account_id, T2)
    ingest.upsert_balance(conn, account_id, BalanceRow("sav", "2026-11-21", 95500))
    ingest.start_reconciling(conn, {account_id})

    assert _meta(conn, account_id)["reconciliation_start"] == expected


def test_starting_the_check_keeps_the_rest_of_meta(conn, started):
    _, account_id = started
    assert _meta(conn, account_id)["name"] == "Savings"


def test_only_rows_that_arrived_after_the_start_are_listed(conn, started):
    user_id, account_id = started
    ingest.upsert_transaction(conn, user_id, account_id, T2)
    assert accounts.reconciliation_facts(conn) == {
        "sav": {
            "start": {"as_of": "2026-11-20", "balance_cents": 100000},
            "arrived": [{"bank_posted_on": "2026-11-21", "amount_cents": -4500}],
        }
    }


# --- a sync, then the API -----------------------------------------------------


def test_a_sync_that_adds_up_matches(bank):
    _sync(bank, SYNC_A)
    first = _check()
    assert first["status"] == "matches"
    assert first["gap_cents"] == 0

    _sync(bank, _answer(2_455_00, "2026-11-22", T1, T2, T3))

    assert _check() == {
        "status": "matches",
        "gap_cents": 0,
        "gap_display": "$0.00",
        "sentence": "Savings matches what the bank reports.",
    }


def test_a_missing_row_is_shown_in_plain_words_never_on_home(bank):
    _sync(bank, SYNC_A)
    _sync(bank, _answer(2_412_90, "2026-11-22", T1, T2, T3))

    check = _check()
    assert check["status"] == "off"
    assert check["gap_cents"] == 4210
    assert check["sentence"] == (
        "Savings is $42.10 off from what the bank reports; "
        "some transactions may not have come through yet."
    )
    home = _client().get("/api/home").json()
    assert "bank reports" not in home["headline"] + home["support"]


def test_a_row_sent_twice_shows_as_off(bank):
    _sync(bank, SYNC_A)
    twin = _tx("t2b", -45_00, "2026-11-21", "MADE-UP CAFE")
    _sync(bank, _answer(2_455_00, "2026-11-22", T1, T2, twin, T3))

    check = _check()
    assert check["status"] == "off"
    assert check["gap_cents"] == 4500


def test_a_row_that_comes_through_late_closes_the_gap_by_itself(bank):
    _sync(bank, SYNC_A)
    _sync(bank, _answer(960_00, "2026-11-21", T1))
    check = _check()
    assert check["status"] == "off"
    assert check["gap_cents"] == 4000
    assert "$40.00 off" in check["sentence"]
    assert "may not have come through yet" in check["sentence"]

    late = _tx("t4", -40_00, "2026-11-21", "MADE-UP MARKET")
    _sync(bank, _answer(960_00, "2026-11-22", T1, late))

    assert _check()["status"] == "matches"


def test_two_syncs_on_one_day_still_add_up(bank):
    same_day = _tx("t1", -12_00, "2026-11-20")
    _sync(bank, _answer(1_000_00, "2026-11-20", same_day))
    _sync(bank, _answer(995_50, "2026-11-20", same_day, _tx("t5", -4_50, "2026-11-20", "MADE-UP COFFEE")))

    check = _check()
    assert check["status"] == "matches"
    assert check["gap_cents"] == 0


def test_a_row_the_bank_dates_before_the_last_balance_still_adds_up(bank):
    _sync(bank, SYNC_A)
    _sync(bank, _answer(980_00, "2026-11-22", T1, _tx("t6", -20_00, "2026-11-17", "MADE-UP PHARMACY")))
    assert _check()["status"] == "matches"


def test_a_purchase_long_before_the_start_that_posts_after_it_still_adds_up(bank):
    # Bought 11-10, more than LATE_DAYS before the 11-20 start, posted 11-21:
    # it reached the balance after the start, so it counts (P1.17).
    _sync(bank, SYNC_A)
    hotel = TxRow("sav", "t7", -200_00, "USD", "debit", "2026-11-10", "MADE-UP HOTEL",
                  bank_posted_on="2026-11-21")
    _sync(bank, _answer(800_00, "2026-11-22", T1, hotel))
    assert _check()["status"] == "matches"


def test_syncing_a_month_again_records_no_balance_and_keeps_the_check(bank, tmp_path):
    _sync(bank, SYNC_A)
    bank.answer = _answer(1_234_00, "2026-11-29", _tx("t7", -60_00, "2026-09-14", "MADE-UP HARDWARE"))

    result = jobs.sync_month(2026, 9)

    assert result["balances"] == 0
    conn = db.connect()
    assert conn.execute("SELECT COUNT(*) FROM balances").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 2
    conn.close()
    check = _check()
    assert check["status"] == "matches"
    assert check["gap_cents"] == 0


def test_an_account_missing_from_this_answer_keeps_its_check(bank):
    both = Fetched(
        accounts=[ACCOUNT, CHECKING],
        transactions=[T1, _tx("c1", -20_00, "2026-11-19", account="chk")],
        balances=[
            BalanceRow("sav", "2026-11-20", 1_000_00),
            BalanceRow("chk", "2026-11-20", 500_00),
        ],
    )
    _sync(bank, both)
    # With a problem reported, so the sync keeps the missing account (a clean
    # sync removes an account SimpleFIN no longer returns).
    only_savings = Fetched(
        accounts=[ACCOUNT],
        transactions=[T1, T2],
        balances=[BalanceRow("sav", "2026-11-21", 955_00)],
        errors=["You must reauthenticate."],
    )
    _sync(bank, only_savings)

    chk = _check("chk")
    assert chk["status"] == "matches"
    assert chk["gap_cents"] == 0
    assert _check("sav")["status"] == "matches"


def test_no_check_until_a_sync_starts_one(bank):
    conn = db.connect()
    user_id = users.get_or_create_user(conn)
    account_id = ingest.upsert_account(conn, user_id, ACCOUNT)
    ingest.upsert_balance(conn, account_id, BalanceRow("sav", "2026-11-20", 100000))
    conn.close()

    assert _check() is None


def test_a_correction_answers_with_the_check_too(bank):
    _sync(bank, SYNC_A)
    response = _client().patch(
        "/api/accounts/sav", json={"account_type": "asset", "asset_type": "checking"}
    )
    assert response.status_code == 200
    assert response.json()["reconciliation"]["status"] == "matches"


def test_the_check_calls_the_account_what_the_user_does(bank):
    _sync(bank, SYNC_A)
    renamed = _client().patch("/api/accounts/sav", json={"name": "Rainy day"}).json()
    assert renamed["reconciliation"]["sentence"] == "Rainy day matches what the bank reports."


def test_the_check_survives_export_and_import(bank, tmp_path, monkeypatch):
    _sync(bank, SYNC_A)
    _sync(bank, _answer(2_455_00, "2026-11-22", T1, T2, T3))
    before = _check()
    conn = db.connect()
    document = export.export_all(conn)
    conn.close()

    monkeypatch.setenv("BLITZAVE_HOME", str(tmp_path / "new"))
    conn = db.connect()
    export.import_all(conn, document)
    conn.close()

    assert _check() == before


def test_every_demo_account_adds_up(tmp_path, monkeypatch):
    monkeypatch.setenv("BLITZAVE_HOME", str(tmp_path / "BlitZave"))
    jobs.start()  # a fresh install opens Demo

    rows = _client().get("/api/accounts").json()

    assert len(rows) == len(demo.ACCOUNTS)
    for row in rows:
        assert row["reconciliation"]["status"] == "matches"
        assert not assistant.NOT_ALLY.search(row["reconciliation"]["sentence"])


def test_a_month_filled_in_on_a_new_install_starts_no_check(bank):
    bank.answer = _answer(1_000_00, "2026-11-20", T1)
    jobs.sync_month(2026, 11)

    conn = db.connect()
    assert conn.execute("SELECT COUNT(*) FROM balances").fetchone()[0] == 0
    conn.close()
    assert _check() is None


def test_a_month_fill_in_counts_exactly_a_week_before_the_start_and_not_before(bank):
    _sync(bank, SYNC_A)  # starts 2026-11-20
    bank.answer = _answer(
        1_000_00,
        "2026-11-29",
        _tx("old", -10_00, "2026-11-12", "MADE-UP OLD"),  # 8 days before: already in
        _tx("edge", -5_00, "2026-11-13", "MADE-UP EDGE"),  # exactly 7 days: counts
    )
    jobs.sync_month(2026, 11)

    check = _check()
    assert check["status"] == "off"
    assert check["gap_cents"] == 5_00


def test_starting_keeps_other_meta_keys(bank):
    # A month synced first stores the account but starts no check. Then a key
    # no sync step writes, so only start_reconciling could touch it, before
    # the regular sync that starts the check.
    bank.answer = SYNC_A
    jobs.sync_month(2026, 11)
    conn = db.connect()
    conn.execute(
        "UPDATE accounts SET meta = json_set(meta, '$.made_up', json('{\"ok\": true}'))"
    )
    conn.commit()
    _sync(bank, SYNC_A)
    meta = json.loads(conn.execute("SELECT meta FROM accounts").fetchone()[0])
    conn.close()
    assert meta["name"] == "Savings"
    assert meta["made_up"] == {"ok": True}
    assert meta["reconciliation_start"]["as_of"] == "2026-11-20"
