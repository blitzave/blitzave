"""Pending transactions (TODOS.md P1.17): they come in marked, take a category
and tags, and never count. The same row is updated until the bank posts it,
then it's final. One the bank stops sending is deleted. All data is made up;
a pretend SimpleFIN answers each sync the way the real one does, a window
holding the rows bought inside it."""

import json
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from blitzave import jobs
from blitzave.__main__ import URL
from blitzave.api.app import create_app
from blitzave.refine.splits import resplit
from blitzave.sources import simplefin
from blitzave.store import categories, db, export, ingest, tags, transactions

TODAY = date.today()
CARD, CHECKING, GOALS = "ACT-card", "ACT-checking", "ACT-goals"


def ago(days):
    return (TODAY - timedelta(days=days)).isoformat()


def stamp(day):
    return int(datetime.fromisoformat(f"{day}T12:00:00+00:00").timestamp())


def tx(txn_id, bought, amount, description="CORNER CAFE", posted=None):
    """A SimpleFIN transaction: pending (posted 0) unless it has a posted day."""
    return {"id": txn_id, "posted": stamp(posted) if posted else 0, "amount": amount,
            "description": description, "transacted_at": stamp(bought), "pending": posted is None}


class Bank:
    """What SimpleFIN would send. Tests change `rows`, `balances` and `errors`."""

    def __init__(self):
        self.rows = {CARD: [], CHECKING: []}
        self.balances = {}
        self.errors = []
        self.asked = []

    def get(self, *args, params=None, **kwargs):
        self.asked.append(params)
        until = params.get("end-date", float("inf"))
        names = {CARD: ("Amex", "Gold Card ...1001"), CHECKING: ("Chase", "Checking ...2002"),
                 GOALS: ("Ally", "Savings ...3003")}
        accounts = [
            {"id": account, "name": names[account][1], "currency": "USD",
             "org": {"name": names[account][0]},
             "balance": self.balances.get(account, "0.00"), "balance-date": stamp(ago(0)),
             "transactions": [t for t in rows if params["start-date"] <= t["transacted_at"] < until]}
            for account, rows in self.rows.items()
        ]
        return httpx.Response(200, json={"errors": self.errors, "accounts": accounts})


@pytest.fixture
def bank(monkeypatch):
    bank = Bank()
    monkeypatch.setattr(httpx, "get", bank.get)
    return bank


@pytest.fixture
def client(tmp_path, monkeypatch, bank):
    monkeypatch.setenv("BLITZAVE_HOME", str(tmp_path))
    with TestClient(create_app(), base_url=URL) as c:
        simplefin.store_access_url("https://u:p@bridge.simplefin.org/simplefin")
        yield c


@pytest.fixture
def conn(client):
    connection = db.connect()
    yield connection
    connection.close()


def listed(client, **params):
    return {t["id"]: t for t in client.get("/api/transactions", params=params).json()["transactions"]}


def category(client, name, kind="expense"):
    return client.post("/api/categories", json={"name": name, "kind": kind}).json()["id"]


def totals(client):
    body = client.get("/api/categories/summary", params={"start": ago(60), "end": ago(0)}).json()
    return {c["name"]: c["total_cents"] for c in body["categories"]}, body["uncategorized_cents"]


# --- reading SimpleFIN -------------------------------------------------------


def _parse(*rows):
    return simplefin.parse_fetched({"accounts": [
        {"id": CARD, "name": "Gold Card ...1001", "transactions": list(rows)}]}).transactions


def test_a_pending_row_is_dated_by_the_purchase_and_has_no_posted_day():
    (row,) = _parse(tx("p", "2026-12-08", "-18.40"))
    assert (row.status, row.purchased_on, row.bank_posted_on) == ("pending", "2026-12-08", None)
    (row,) = _parse(tx("p", "2026-12-08", "-18.40", posted="2026-12-10"))
    assert (row.status, row.purchased_on, row.bank_posted_on) == ("posted", "2026-12-08", "2026-12-10")


def test_a_row_with_no_posted_day_is_pending_whatever_its_flag_says():
    unflagged = {**tx("p", "2026-12-08", "-18.40"), "pending": False}
    assert _parse(unflagged)[0].status == "pending"


def test_a_pending_row_with_no_day_at_all_waits_until_it_posts():
    assert _parse({"id": "p", "posted": 0, "amount": "-1.00", "pending": True}) == []


def test_every_sync_asks_for_pending_rows(client, bank):
    jobs.sync()
    jobs.sync_month(TODAY.year, TODAY.month)
    assert [params["pending"] for params in bank.asked] == [1, 1]


# --- shown, never counted ----------------------------------------------------


def test_a_pending_row_is_listed_but_never_counted(client, conn, bank):
    bank.rows[CARD] = [tx("sure", ago(5), "-20.00", posted=ago(4)), tx("maybe", ago(1), "-7.50")]
    jobs.sync()
    rows = listed(client)
    assert (rows["sure"]["status"], rows["maybe"]["status"]) == ("posted", "pending")

    dining, trip = category(client, "Dining"), client.post("/api/tags", json={"name": "Trip"}).json()["id"]
    for txn_id in rows:
        assert client.patch(f"/api/transactions/{txn_id}",
                            json={"categories": {dining: 1}, "tags": [trip]}).status_code == 200

    assert totals(client) == ({"Dining": -2000}, 0)
    assert set(listed(client, category_id=dining)) == {"sure", "maybe"}  # there, marked
    assert set(listed(client, kind="transaction")) == {"sure", "maybe"}
    assert sum(tags.monthly_totals(conn, trip, ago(60), ago(0)).values()) == -2000
    assert [r["amount_cents"] for r in transactions.spending_rows(conn, ago(60))] == [2000]


def test_the_data_starts_at_the_first_posted_row(client, conn, bank):
    bank.rows[CARD] = [tx("maybe", ago(30), "-7.50"), tx("sure", ago(5), "-20.00", posted=ago(4))]
    jobs.sync()
    assert transactions.first_purchased_on(conn) == ago(5)


def test_a_goal_account_counts_and_asks_about_posted_money_only(client, conn, bank):
    bank.rows = {GOALS: [tx("in", ago(3), "100.00"), tx("out", ago(2), "-100.00")]}
    jobs.sync()
    client.patch(f"/api/accounts/{GOALS}", json={"account_type": "asset", "asset_type": "targeted"})
    assert transactions.goal_account_rows(conn, ago(60)) == []
    assert categories.goal_withdrawals(conn, ago(60)) == []
    with pytest.raises(categories.GoalQuestionError):
        categories.answer_goal_question(conn, "out", 1, bought=True)

    bank.rows = {GOALS: [tx("in", ago(3), "100.00", posted=ago(1)), tx("out", ago(2), "-100.00", posted=ago(1))]}
    jobs.sync()
    assert [r["amount_cents"] for r in transactions.goal_account_rows(conn, ago(60))] == [10000, -10000]
    assert [r["transaction_id"] for r in categories.goal_withdrawals(conn, ago(60))] == ["out"]


# --- posting -----------------------------------------------------------------


def test_the_same_row_posts_with_its_category_and_tags_and_is_then_final(client, conn, bank):
    bank.rows[CARD] = [tx("t", ago(3), "-20.00", "CAFE PENDING")]
    jobs.sync()
    dining, fun = category(client, "Dining"), category(client, "Fun")
    trip = client.post("/api/tags", json={"name": "Trip"}).json()["id"]
    client.patch("/api/transactions/t", json={"categories": {dining: 75, fun: 25}, "tags": [trip]})
    (row_id,) = conn.execute("SELECT id FROM transactions").fetchone()

    # A tip was added, and the bank words it differently once it posts.
    bank.rows[CARD] = [tx("t", ago(3), "-24.01", "CORNER CAFE 0412", posted=ago(0))]
    jobs.sync()
    row = listed(client)["t"]
    assert (row["status"], row["amount_cents"], row["description"]) == ("posted", -2401, "CORNER CAFE 0412")
    assert row["categories"] == {str(dining): -1801, str(fun): -600}
    assert (row["categories_set_by"], [t["name"] for t in row["tags"]]) == ("user", ["Trip"])
    assert conn.execute("SELECT id, bank_posted_on FROM transactions").fetchall() == [(row_id, ago(0))]
    assert totals(client) == ({"Dining": -1801, "Fun": -600}, 0)

    # Posted is final: not a new amount, a new day, or pending again.
    for later in (tx("t", ago(2), "-99.00", "CHANGED", posted=ago(0)), tx("t", ago(2), "-99.00", "CHANGED")):
        bank.rows[CARD] = [later]
        jobs.sync()
        assert listed(client)["t"] == row


def test_a_row_still_pending_takes_the_banks_latest(client, bank):
    bank.rows[CARD] = [tx("t", ago(3), "-1.00", "FUEL HOLD")]
    jobs.sync()
    bank.rows[CARD] = [tx("t", ago(2), "-48.10", "FUELWAY")]
    jobs.sync()
    row = listed(client)["t"]
    assert (row["status"], row["amount_cents"], row["purchased_on"], row["description"]) == (
        "pending", -4810, ago(2), "FUELWAY")


def test_rules_file_a_pending_row_and_run_again_when_its_words_change(client, bank):
    bank.rows[CARD] = [tx("old", ago(9), "-5.00", "MARKETPLACE", posted=ago(8)), tx("t", ago(3), "-20.00", "MARKETPLACE")]
    jobs.sync()
    shopping, books = category(client, "Shopping"), category(client, "Books")
    applied = client.patch("/api/transactions/old", json={"categories": {shopping: 1}, "apply_to_all": True}).json()
    assert applied["applied_to_count"] == 1  # apply to all reaches the pending one
    assert listed(client)["t"]["categories"] == {str(shopping): -2000}

    # New words, no rule for them: uncategorized, as if it had come in that way.
    bank.rows[CARD][1] = tx("t", ago(3), "-20.00", "PAGETURNER BOOKS")
    jobs.sync()
    assert listed(client)["t"]["categories"] == {}

    client.patch("/api/transactions/t", json={"categories": {books: 1}, "apply_to_all": True})
    bank.rows[CARD].append(tx("new", ago(1), "-8.00", "PAGETURNER BOOKS"))
    jobs.sync()
    assert listed(client)["new"]["categories"] == {str(books): -800}  # a rule files it as it comes in


def test_a_split_is_cut_again_in_the_same_shares():
    assert resplit({3: -1500, 7: -500}, -2401) == {3: -1801, 7: -600}
    assert resplit({3: -1500, 7: -500}, -2000) == {3: -1500, 7: -500}
    assert resplit({3: -1, 7: 0}, -500) == {3: -500, 7: 0}
    assert resplit({3: -2000}, 2000) == {3: 2000}
    assert resplit({}, -500) == {}


def test_undoing_a_category_leaves_a_pending_row_whose_amount_changed(client, conn, bank):
    bank.rows[CARD] = [tx("t", ago(3), "-20.00"), tx("u", ago(3), "-30.00")]
    jobs.sync()
    dining, fun = category(client, "Dining"), category(client, "Fun")
    for txn_id in ("t", "u"):
        client.patch(f"/api/transactions/{txn_id}", json={"categories": {fun: 1}})
    before = transactions.set_category(conn, [r[0] for r in conn.execute("SELECT id FROM transactions")], dining)
    bank.rows[CARD][0] = tx("t", ago(3), "-24.00", posted=ago(1))
    jobs.sync()
    transactions.restore_categories(conn, dining, before)
    rows = listed(client)
    assert rows["t"]["categories"] == {str(dining): -2400}
    assert rows["u"]["categories"] == {str(fun): -3000}


# --- vanishing ---------------------------------------------------------------


def test_a_pending_row_the_bank_stops_sending_is_deleted_with_its_tags(client, conn, bank):
    bank.rows[CARD] = [tx("gone", ago(3), "-33.38"), tx("stays", ago(3), "-5.00"), tx("sure", ago(3), "-9.00", posted=ago(2))]
    jobs.sync()
    trip = client.post("/api/tags", json={"name": "Trip"}).json()["id"]
    client.patch("/api/transactions/gone", json={"categories": {category(client, "Dining"): 1}, "tags": [trip]})

    bank.rows[CARD] = [tx("stays", ago(3), "-5.00")]  # the posted one isn't sent either
    assert jobs.sync()["pending_removed"] == 1
    assert set(listed(client)) == {"stays", "sure"}
    assert conn.execute("SELECT COUNT(*) FROM transaction_tags").fetchone()[0] == 0


@pytest.mark.parametrize("error, gone", [
    ("Connection to Amex may need attention", {"other"}),  # only the other bank's row
    ("You must reauthenticate.", set()),  # doesn't say whose it is
])
def test_nothing_is_deleted_where_the_bank_may_have_failed(client, bank, error, gone):
    bank.rows = {CARD: [tx("card", ago(3), "-5.00")], CHECKING: [tx("other", ago(3), "-6.00")]}
    jobs.sync()
    bank.rows, bank.errors = {CARD: [], CHECKING: []}, [error]
    jobs.sync()
    assert set(listed(client)) == {"card", "other"} - gone


def test_an_account_left_out_of_the_answer_keeps_its_pending_rows(client, bank):
    bank.rows = {CARD: [tx("card", ago(3), "-5.00")], CHECKING: []}
    jobs.sync()
    # Kept, not removed, because SimpleFIN reports a problem with it.
    bank.rows, bank.errors = {CHECKING: []}, ["Connection to Amex may need attention"]
    jobs.sync()
    assert set(listed(client)) == {"card"}


def test_a_month_sync_deletes_only_inside_its_month(client, bank):
    this_month, last_month = TODAY.replace(day=1), (TODAY.replace(day=1) - timedelta(days=1))
    bank.rows[CARD] = [tx("now", this_month.isoformat(), "-5.00"), tx("then", last_month.isoformat(), "-6.00")]
    jobs.sync()
    bank.rows[CARD] = []
    assert jobs.sync_month(last_month.year, last_month.month)["pending_removed"] == 1
    assert set(listed(client)) == {"now"}


# --- how far back a sync reaches ---------------------------------------------


def _start(params):
    return datetime.fromtimestamp(params["start-date"], UTC).date().isoformat()


def test_a_sync_reaches_back_to_the_oldest_pending_row(client, bank):
    bank.rows[CARD] = [tx("slow", ago(20), "-5.00"), tx("stuck", ago(60), "0.02")]
    jobs.sync()
    jobs.sync()
    assert _start(bank.asked[-1]) == ago(20)  # not 7 days, and not the one from 60

    bank.rows[CARD] = [tx("slow", ago(20), "-5.00", posted=ago(0))]
    jobs.sync()
    assert listed(client)["slow"]["status"] == "posted"  # 20 days later, still seen posting
    jobs.sync()
    assert _start(bank.asked[-1]) == ago(jobs.WATERMARK_OVERLAP_DAYS)


# --- linking -----------------------------------------------------------------


def test_only_posted_rows_are_linked(client, conn, bank):
    out, into = ("CARD PAYMENT", "PAYMENT THANK YOU")
    bank.rows = {CHECKING: [tx("out", ago(3), "-50.00", out, posted=ago(2))], CARD: [tx("in", ago(3), "50.00", into)]}
    jobs.sync()
    assert client.get("/api/transfers").json() == []
    assert client.get("/api/transactions/out/transfer-candidates").json() == []
    assert client.get("/api/transactions/in/transfer-candidates").status_code == 409
    refused = client.post("/api/transfers", json={"transaction_id": "out", "counterpart_id": "in"})
    assert refused.status_code == 409 and "pending" in refused.json()["detail"]
    with pytest.raises(Exception, match="must be a posted"):  # the database refuses it too
        conn.execute("INSERT INTO transfers (user_id, debit_transaction_id, credit_transaction_id,"
                     " transfer_amount_cents, matched_by, created_at)"
                     " SELECT d.user_id, d.id, c.id, 5000, 'user', 0 FROM transactions d, transactions c"
                     " WHERE d.external_id = 'out' AND c.external_id = 'in'")
    conn.rollback()

    bank.rows[CARD] = [tx("in", ago(3), "50.00", into, posted=ago(1))]
    assert jobs.sync()["transfers_matched"] == 1


# --- the balance check -------------------------------------------------------


def _check(client, account):
    accounts = client.get("/api/accounts").json()
    return next(a for a in accounts if a["id"] == account)["reconciliation"]


def test_a_row_pending_when_the_check_starts_counts_once_it_posts(client, bank):
    bank.balances[CARD] = "-100.00"
    bank.rows[CARD] = [tx("first", ago(3), "-20.00"), tx("sure", ago(4), "-9.00", posted=ago(3))]
    jobs.sync()
    assert _check(client, CARD)["status"] == "matches"  # pending: not in either side

    bank.rows[CARD][0] = tx("first", ago(3), "-20.00", posted=ago(0))
    bank.balances[CARD] = "-120.00"
    jobs.sync()
    assert _check(client, CARD)["status"] == "matches"


def test_a_deleted_rows_id_used_again_still_counts(client, bank):
    # SQLite hands a deleted newest row's id to the next one inserted. Were
    # the check's start to hold the pending row's id, the next row would
    # look like one the balance already had.
    bank.balances = {CARD: "0.00", CHECKING: "0.00"}
    bank.rows = {CARD: [], CHECKING: [tx("gone", ago(3), "-5.00")]}
    jobs.sync()
    bank.rows = {CARD: [], CHECKING: []}
    jobs.sync()
    bank.rows[CARD] = [tx("new", ago(1), "-20.00", posted=ago(0))]
    bank.balances[CARD] = "-20.00"
    jobs.sync()
    assert _check(client, CARD)["status"] == "matches"


# --- moving to this version --------------------------------------------------


def test_an_export_carries_pending_rows_and_an_older_one_still_imports(client, bank, tmp_path, monkeypatch):
    bank.rows[CARD] = [tx("sure", ago(4), "-9.00", posted=ago(3)), tx("maybe", ago(1), "-5.00")]
    jobs.sync()
    document = client.get("/api/export").json()
    assert document["schema_version"] == 15

    # Version 14's: no status, and no pending rows.
    older = json.loads(json.dumps(document))
    older["schema_version"] = 14
    dump = older["tables"]["transactions"]
    status = dump["columns"].index("status")
    dump["rows"] = [r for r in dump["rows"] if r[status] == "posted"]
    for row in (dump["columns"], *dump["rows"]):
        del row[status]
    assert export.ALSO_IMPORTS[15] == (12, 13, 14)

    for name, sent, expected in (("a", document, {"sure": "posted", "maybe": "pending"}),
                                 ("b", older, {"sure": "posted"})):
        (tmp_path / name).mkdir()
        monkeypatch.setenv("BLITZAVE_HOME", str(tmp_path / name))
        assert client.post("/api/import", json=sent).status_code == 200
        assert {i: t["status"] for i, t in listed(client).items()} == expected


def test_removing_never_touches_a_posted_row(client, conn, bank):
    bank.rows[CARD] = [tx("sure", ago(4), "-9.00", posted=ago(3))]
    jobs.sync()
    assert ingest.remove_vanished_pending(conn, CARD, set(), ago(60), None) == 0
    assert set(listed(client)) == {"sure"}
