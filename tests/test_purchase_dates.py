"""Migration 014: a transaction is dated by the purchase. Rows already there
keep the date they had until a sync sends them again (TODOS.md P1.17)."""

import sqlite3

import pytest

from blitzave.sources.base import TxRow
from blitzave.store import db, ingest, transfers


@pytest.fixture
def old(tmp_path):
    """A database at version 13 holding one linked card payment."""
    conn = sqlite3.connect(tmp_path / "v13.db")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.create_function("old_split_in_cents", 2, lambda cents, split: split)  # 012's; no rows yet
    for migration in sorted(db.MIGRATIONS_DIR.glob("*.sql")):
        if int(migration.name.split("_", 1)[0]) <= 13:
            conn.executescript(migration.read_text())
    conn.executescript("""
        PRAGMA user_version = 13;
        INSERT INTO users (id, username, created_at) VALUES (1, 'demo', 0);
        INSERT INTO accounts (id, user_id, account_type, account_number, external_id) VALUES
          (1, 1, 'asset', '1001', 'checking'), (2, 1, 'liability', '1002', 'card');
        INSERT INTO transactions (id, user_id, account_id, external_id, amount_cents,
                                  transaction_type, posted_on, description, meta, created_at) VALUES
          (1, 1, 1, 'out', -5000, 'debit', '2026-10-03', 'CARD PAYMENT', '{"note": 1}', 0),
          (2, 1, 2, 'in', 5000, 'credit', '2026-10-05', 'PAYMENT THANK YOU', '{}', 0);
        INSERT INTO transfers (user_id, debit_transaction_id, credit_transaction_id,
                               transfer_amount_cents, transfer_date, matched_by, created_at)
        VALUES (1, 1, 2, 5000, '2026-10-05', 'rule', 0);
    """)
    yield conn
    conn.close()


def test_the_migration_keeps_every_row_its_date_and_its_pair(old):
    db.migrate(old)
    assert old.execute(
        "SELECT external_id, amount_cents, purchased_on, bank_posted_on, meta FROM transactions ORDER BY id"
    ).fetchall() == [
        ("out", -5000, "2026-10-03", None, '{"note": 1}'),
        ("in", 5000, "2026-10-05", None, "{}"),
    ]
    (pair,) = transfers.list_transfers(old)
    assert pair["transfer_date"] == "2026-10-05"  # still the later leg's
    assert old.execute("SELECT COUNT(*) FROM activity").fetchone()[0] == 0


def test_a_linked_pair_follows_its_legs_when_a_sync_fills_in_their_dates(old):
    db.migrate(old)
    ingest.upsert_transaction(old, 1, 2, TxRow(
        "card", "in", 5000, "USD", "credit", "2026-10-04", "PAYMENT THANK YOU",
        bank_posted_on="2026-10-05"))
    (pair,) = transfers.list_transfers(old)
    assert pair["credit"]["purchased_on"] == "2026-10-04"
    assert pair["transfer_date"] == "2026-10-04"
