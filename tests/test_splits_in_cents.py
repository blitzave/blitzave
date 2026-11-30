"""Splits in cents (P0.12): migration 012 and its trigger, the store's plain
sums, and the API that files a split. Every row and name is made up."""

import json
import random
import sqlite3

import pytest
from fastapi.testclient import TestClient

from blitzave.__main__ import URL, create_app
from blitzave.sources.base import AccountRow, TxRow
from blitzave.store import categories, db, ingest, transactions, users

# --- the migration ------------------------------------------------------------


def _database_at_v11(path):
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")
    for migration in sorted(db.MIGRATIONS_DIR.glob("*.sql")):
        if int(migration.name.split("_", 1)[0]) <= 11:
            conn.executescript(migration.read_text())
    conn.execute("PRAGMA user_version = 11")
    conn.execute("INSERT INTO users (id, username, created_at) VALUES (1, 'demo', 0)")
    conn.execute(
        "INSERT INTO accounts (id, user_id, account_type, account_number, external_id) "
        "VALUES (1, 1, 'liability', '9001', 'card')"
    )
    conn.execute(
        "INSERT INTO accounts (id, user_id, account_type, account_number, external_id) "
        "VALUES (2, 1, 'asset', '4001', 'checking')"
    )
    for cid, name in ((3, "Splitwise"), (7, "Dining"), (9, "Travel"), (11, "Snacks")):
        conn.execute(
            "INSERT INTO categories (id, user_id, name, kind) VALUES (?, 1, ?, 'expense')",
            (cid, name),
        )
    conn.commit()
    return conn


def _old_row(conn, ext, cents, fractions, set_by="user", account=1):
    conn.execute(
        "INSERT INTO transactions (user_id, account_id, external_id, amount_cents, "
        "transaction_type, posted_on, description, categories, categories_set_by, created_at) "
        "VALUES (1, ?, ?, ?, ?, '2026-10-05', ?, ?, ?, 0)",
        (account, ext, cents, "debit" if cents < 0 else "credit", ext, json.dumps(fractions), set_by),
    )


def _maps(conn):
    return {
        ext: json.loads(text)
        for ext, text in conn.execute("SELECT external_id, categories FROM transactions")
    }


def test_migration_012_turns_each_old_split_into_cents_by_the_rule(tmp_path):
    conn = _database_at_v11(tmp_path / "old.db")
    try:
        _old_row(conn, "dinner", -1001, {"3": 0.5, "7": 0.5})
        _old_row(conn, "trip", -1001, {"3": 0.33, "7": 0.33, "9": 0.34})
        _old_row(conn, "refund", 5, {"3": 0.3, "7": 0.3, "9": 0.3, "11": 0.1})
        _old_row(conn, "coffee", -10000, {"7": 1.0}, set_by="rule")
        _old_row(conn, "paycheck", 250000, {}, set_by=None)
        _old_row(conn, "card-payment", -2000, {"7": 1.0}, account=2)
        _old_row(conn, "card-paid", 2000, {}, set_by=None)
        conn.execute(
            "INSERT INTO transfers (user_id, debit_transaction_id, credit_transaction_id, "
            "transfer_amount_cents, transfer_date, matched_by, created_at) "
            "SELECT 1, o.id, i.id, 2000, '2026-10-05', 'user', 0 FROM transactions o, "
            "transactions i WHERE o.external_id = 'card-payment' AND i.external_id = 'card-paid'"
        )
        conn.commit()
        set_by_before = dict(conn.execute("SELECT external_id, categories_set_by FROM transactions"))

        db.migrate(conn)

        maps = _maps(conn)
        assert maps["dinner"] == {"3": -501, "7": -500}
        assert maps["trip"] == {"9": -340, "3": -330, "7": -331}
        assert maps["refund"] == {"3": 1, "7": 1, "9": 1, "11": 2}
        assert maps["coffee"] == {"7": -10000}
        assert maps["paycheck"] == {}
        assert maps["card-payment"] == {"7": -2000}
        assert dict(conn.execute("SELECT external_id, categories_set_by FROM transactions")) == (
            set_by_before
        )
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 12
        triggers = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'trigger' AND name LIKE 'transactions_split_%'"
        )}
        assert triggers == {
            "transactions_split_adds_up_on_insert",
            "transactions_split_adds_up_on_update",
        }
    finally:
        conn.close()


def test_after_migration_012_every_split_adds_up_to_its_amount(tmp_path):
    conn = _database_at_v11(tmp_path / "old.db")
    try:
        rng = random.Random(12)
        ids = [3, 7, 9, 11]
        for n in range(200):
            cents = rng.choice([-1, 1]) * rng.randint(1, 99_999)
            parts = rng.randint(2, 4)
            cuts = sorted(rng.sample(range(1, 100), parts - 1))
            percents = [b - a for a, b in zip([0, *cuts], [*cuts, 100], strict=True)]
            fractions = {str(i): p / 100 for i, p in zip(ids, percents, strict=False)}
            _old_row(conn, f"row-{n}", cents, fractions)
        for n in range(20):
            _old_row(conn, f"one-{n}", -rng.randint(1, 99_999), {"3": 1.0})
        conn.commit()

        db.migrate(conn)

        assert conn.execute(
            "SELECT COUNT(*) FROM transactions t WHERE t.categories <> '{}' AND "
            "(SELECT SUM(value) FROM json_each(t.categories)) <> t.amount_cents"
        ).fetchone()[0] == 0
        assert conn.execute(
            "SELECT COUNT(*) FROM transactions t, json_each(t.categories) je "
            "WHERE je.type <> 'integer' OR je.value * t.amount_cents < 0"
        ).fetchone()[0] == 0
    finally:
        conn.close()


def test_migration_012_stops_on_a_map_that_isnt_a_split_and_changes_nothing(tmp_path):
    conn = _database_at_v11(tmp_path / "old.db")
    try:
        _old_row(conn, "dinner", -1001, {"3": 0.5, "7": 0.5})
        _old_row(conn, "odd", -500, {"3": 0})
        conn.commit()
        before = dict(conn.execute("SELECT external_id, categories FROM transactions"))

        with pytest.raises(sqlite3.OperationalError):
            db.migrate(conn)

        assert conn.execute("PRAGMA user_version").fetchone()[0] == 11
        assert dict(conn.execute("SELECT external_id, categories FROM transactions")) == before
        assert conn.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE name LIKE 'transactions_split_%'"
        ).fetchone()[0] == 0
    finally:
        conn.close()


# --- the trigger ----------------------------------------------------------------


@pytest.fixture
def conn(tmp_path):
    connection = sqlite3.connect(tmp_path / "new.db")
    connection.execute("PRAGMA foreign_keys = ON")
    db.migrate(connection)
    connection.execute("INSERT INTO users (id, username, created_at) VALUES (1, 'demo', 0)")
    connection.execute(
        "INSERT INTO accounts (id, user_id, account_type, account_number, external_id) "
        "VALUES (1, 1, 'liability', '9001', 'card')"
    )
    connection.commit()
    yield connection
    connection.close()


def _insert(conn, ext, cents, categories):
    conn.execute(
        "INSERT INTO transactions (user_id, account_id, external_id, amount_cents, "
        "transaction_type, posted_on, description, categories, created_at) "
        "VALUES (1, 1, ?, ?, 'debit', '2026-10-05', ?, ?, 0)",
        (ext, cents, ext, categories),
    )


@pytest.mark.parametrize(
    "bad",
    [
        '{"3": -500, "7": -500}',
        '{"3": -501, "7": -501}',
        '{"3": 0.5, "7": 0.5}',
        '{"3": -500.5, "7": -500.5}',
        '{"3": -2002, "7": 1001}',
        '{"3": "-1001"}',
        '{"abc": -1001}',
        "[-1001]",
        "{ }",
    ],
)
def test_the_database_refuses_a_split_that_doesnt_add_up(conn, bad):
    _insert(conn, "dinner", -1001, "{}")
    with pytest.raises(sqlite3.IntegrityError, match="a split must be whole cents"):
        conn.execute("UPDATE transactions SET categories = ?", (bad,))


@pytest.mark.parametrize(
    "good", ["{}", '{"3": -1001}', '{"3": -1000, "7": -1}', '{"3": -1001, "7": 0}']
)
def test_the_database_takes_an_empty_map_and_any_split_that_adds_up(conn, good):
    _insert(conn, "dinner", -1001, "{}")
    conn.execute("UPDATE transactions SET categories = ?", (good,))


def test_a_new_row_with_a_bad_split_is_refused_too(conn):
    with pytest.raises(sqlite3.IntegrityError, match="a split must be whole cents"):
        _insert(conn, "dinner", -1001, '{"3": 1.0}')
    _insert(conn, "dinner", -1001, '{"3": -1001}')


def test_changing_an_amount_under_a_split_is_refused(conn):
    _insert(conn, "dinner", -1001, '{"3": -1001}')
    with pytest.raises(sqlite3.IntegrityError, match="a split must be whole cents"):
        conn.execute("UPDATE transactions SET amount_cents = -1002")


# --- the store ------------------------------------------------------------------


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("BLITZAVE_HOME", str(tmp_path))
    connection = db.connect()
    user_id = users.get_or_create_user(connection)
    account = ingest.upsert_account(connection, user_id, AccountRow(
        external_id="ACT-card", account_type="liability", account_number="9001",
        issuer_name="Made-up Bank", liability_type="credit_card"))
    yield connection, user_id, account
    connection.close()


def _txn(conn, user_id, account, ext, cents, posted="2026-10-05", description=None):
    ingest.upsert_transaction(conn, user_id, account, TxRow(
        "ACT-card", ext, cents, "USD", "debit" if cents < 0 else "credit", posted,
        description or ext))
    conn.commit()


def test_totals_are_plain_sums_of_each_rows_cents(store):
    conn, user_id, account = store
    s = categories.create_category(conn, user_id, "Splitwise", "expense")["id"]
    d = categories.create_category(conn, user_id, "Dining", "expense")["id"]
    t = categories.create_category(conn, user_id, "Travel", "expense")["id"]
    _txn(conn, user_id, account, "A", -1001, "2026-10-05")
    _txn(conn, user_id, account, "B", -1001, "2026-11-05")
    transactions.update_metadata(conn, "A", categories={s: -501, d: -500})
    transactions.update_metadata(conn, "B", categories={t: -340, s: -330, d: -331})

    def totals(start, end):
        rows, _ = categories.summary(conn, start, end)
        return {c["id"]: c["total_cents"] for c in rows}

    assert {k: v for k, v in totals("2026-10-01", "2026-10-31").items() if v} == {s: -501, d: -500}
    both = totals("2026-10-01", "2026-11-30")
    assert {k: v for k, v in both.items() if v} == {s: -831, d: -831, t: -340}
    assert sum(both.values()) == -2002
    assert categories.monthly_totals(conn, "2026-10-01", "2026-11-30") == {
        s: {"2026-10": -501, "2026-11": -330},
        d: {"2026-10": -500, "2026-11": -331},
        t: {"2026-11": -340},
    }


def test_a_rule_files_a_new_row_under_its_whole_amount(store):
    conn, user_id, account = store
    coffee = categories.create_category(conn, user_id, "Coffee", "expense")["id"]
    _txn(conn, user_id, account, "BB", -777, description="BLUE BOTTLE #77")
    internal_id = conn.execute("SELECT id FROM transactions").fetchone()[0]

    assert categories.apply_rules(conn, {internal_id: coffee}) == 1
    row = conn.execute("SELECT categories, categories_set_by FROM transactions").fetchone()
    assert json.loads(row[0]) == {str(coffee): -777}
    assert row[1] == "rule"
    assert categories.apply_rules(conn, {internal_id: coffee}) == 0


def test_goose_files_the_whole_amount_and_undo_puts_back_what_was_there(store):
    conn, user_id, account = store
    dining = categories.create_category(conn, user_id, "Dining", "expense")["id"]
    snacks = categories.create_category(conn, user_id, "Snacks", "expense")["id"]
    _txn(conn, user_id, account, "lunch", -3000)
    internal_id = conn.execute("SELECT id FROM transactions").fetchone()[0]

    def state():
        text, set_by = conn.execute(
            "SELECT categories, categories_set_by FROM transactions"
        ).fetchone()
        return json.loads(text), set_by

    before = transactions.set_category(conn, [internal_id], dining)
    assert state() == ({str(dining): -3000}, "user")
    transactions.restore_categories(conn, dining, before)
    assert state() == ({}, None)

    before = transactions.set_category(conn, [internal_id], dining)
    transactions.update_metadata(conn, "lunch", categories={snacks: -3000})
    transactions.restore_categories(conn, dining, before)
    assert state() == ({str(snacks): -3000}, "user")


# --- the API --------------------------------------------------------------------


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("BLITZAVE_HOME", str(tmp_path))
    with TestClient(create_app(), base_url=URL) as test_client:
        yield test_client


def _seed(rows):
    conn = db.connect()
    try:
        user_id = users.get_or_create_user(conn)
        account = ingest.upsert_account(conn, user_id, AccountRow(
            external_id="ACT-card", account_type="liability", account_number="9001",
            issuer_name="Made-up Bank", liability_type="credit_card"))
        for ext, cents, description in rows:
            ingest.upsert_transaction(conn, user_id, account, TxRow(
                "ACT-card", ext, cents, "USD", "debit" if cents < 0 else "credit",
                "2026-10-05", description))
        conn.commit()
    finally:
        conn.close()


def _category(client, name):
    return client.post("/api/categories", json={"name": name, "kind": "expense"}).json()["id"]


def _patch(client, ext, body):
    return client.patch(f"/api/transactions/{ext}", json=body)


def _totals(client):
    body = client.get(
        "/api/categories/summary", params={"start": "2020-01-01", "end": "2030-01-01"}
    ).json()
    return {c["name"]: c["total_cents"] for c in body["categories"]}


def test_ten_oh_one_split_in_half_files_five_oh_one_and_five(client):
    _seed([("dinner", -1001, "Dinner")])
    s, d = _category(client, "Splitwise"), _category(client, "Dining")

    body = _patch(client, "dinner", {"categories": {str(s): 0.5, str(d): 0.5}}).json()

    assert body["categories"] == {str(s): -501, str(d): -500}
    assert body["splits"] == [
        {"category_id": s, "amount_cents": -501, "amount_display": "-$5.01", "percent": 50},
        {"category_id": d, "amount_cents": -500, "amount_display": "-$5.00", "percent": 50},
    ]
    totals = _totals(client)
    assert (totals["Splitwise"], totals["Dining"]) == (-501, -500)


def test_a_hundred_dollars_at_one_to_two_files_33_33_and_66_67(client):
    _seed([("trip", -10000, "Trip")])
    g, t = _category(client, "Groceries"), _category(client, "Travel")

    body = _patch(client, "trip", {"categories": {str(g): 1, str(t): 2}}).json()

    assert body["categories"] == {str(t): -6667, str(g): -3333}
    assert body["splits"] == [
        {"category_id": t, "amount_cents": -6667, "amount_display": "-$66.67", "percent": 67},
        {"category_id": g, "amount_cents": -3333, "amount_display": "-$33.33", "percent": 33},
    ]


def test_five_cents_at_30_30_30_10_adds_up_with_no_negative_part(client):
    _seed([("tiny", -5, "Tiny")])
    ids = [_category(client, n) for n in ("A", "B", "C", "D")]
    shares = dict(zip(map(str, ids), (0.3, 0.3, 0.3, 0.1), strict=True))

    body = _patch(client, "tiny", {"categories": shares}).json()

    a, b, c, d = ids
    assert body["categories"] == {str(a): -1, str(b): -1, str(c): -1, str(d): -2}
    totals = _totals(client)
    assert sum(totals[n] for n in "ABCD") == -5
    assert all(totals[n] <= 0 for n in "ABCD")


def test_shares_percentages_and_fractions_are_the_same_split(client):
    _seed([("dinner", -1001, "Dinner")])
    s, d, t = (_category(client, n) for n in ("Splitwise", "Dining", "Travel"))
    fractions = _patch(client, "dinner", {"categories": {str(s): 0.33, str(d): 0.33, str(t): 0.34}})
    percents = _patch(client, "dinner", {"categories": {str(s): 33, str(d): 33, str(t): 34}})
    assert fractions.json()["categories"] == percents.json()["categories"]


def test_exact_amounts_are_filed_as_typed(client):
    _seed([("dinner", -1001, "Dinner")])
    s, d = _category(client, "Splitwise"), _category(client, "Dining")
    body = _patch(client, "dinner", {"category_amounts": {str(s): "6.01", str(d): "$4.00"}}).json()
    assert body["categories"] == {str(s): -601, str(d): -400}


def test_exact_amounts_that_dont_add_up_are_refused(client):
    _seed([("dinner", -1001, "Dinner")])
    s, d = _category(client, "Splitwise"), _category(client, "Dining")

    response = _patch(client, "dinner", {"category_amounts": {str(s): "5.00", str(d): "5.00"}})
    assert response.status_code == 422
    assert response.json()["detail"] == "those amounts add up to $10.00, and this transaction is $10.01"
    for body in (
        {"category_amounts": {str(s): "-10.01"}},
        {"category_amounts": {str(s): "10.005"}},
        {"categories": {str(s): 1}, "category_amounts": {str(s): "10.01"}},
        {"categories": {str(s): 0}},
    ):
        assert _patch(client, "dinner", body).status_code == 422
    row = client.get("/api/transactions").json()["transactions"][0]
    assert row["categories"] == {}


def test_apply_to_all_files_each_row_in_its_own_cents(client):
    _seed([
        ("b1", -1001, "BLUE BOTTLE #12"),
        ("b2", -4999, "BLUE BOTTLE #34"),
        ("b3", -250, "BLUE BOTTLE #56"),
        ("tm", -800, "TRAIL MIX CO"),
    ])
    coffee = _category(client, "Coffee")

    body = _patch(client, "b1", {"categories": {str(coffee): 1.0}, "apply_to_all": True}).json()

    assert body["applied_to_count"] == 2
    rows = {r["id"]: r for r in client.get("/api/transactions").json()["transactions"]}
    for ext, cents in (("b1", -1001), ("b2", -4999), ("b3", -250)):
        assert rows[ext]["categories"] == {str(coffee): cents}
    assert rows["tm"]["categories"] == {}


def test_the_transactions_list_carries_each_part_with_its_display_and_percent(client):
    _seed([("dinner", -1001, "Dinner"), ("plain", -300, "Plain"),
           ("charge", -2000, "Charge"), ("refund", 2000, "Refund")])
    s, d = _category(client, "Splitwise"), _category(client, "Dining")
    _patch(client, "dinner", {"categories": {str(s): 0.5, str(d): 0.5}})
    _patch(client, "charge", {"categories": {str(d): 1}})

    rows = {r["id"]: r for r in client.get("/api/transactions").json()["transactions"]}
    assert [p["amount_display"] for p in rows["dinner"]["splits"]] == ["-$5.01", "-$5.00"]
    assert rows["plain"]["splits"] == []

    assert client.post(
        "/api/transfers", json={"transaction_id": "charge", "counterpart_id": "refund"}
    ).status_code == 201
    items = client.get("/api/transactions", params={"group_pairs": True}).json()["transactions"]
    pair = next(item for item in items if "legs" in item)
    legs = {leg["id"]: leg for leg in pair["legs"]}
    assert legs["charge"]["splits"] == [
        {"category_id": d, "amount_cents": -2000, "amount_display": "-$20.00", "percent": 100}
    ]
    assert legs["refund"]["splits"] == []
