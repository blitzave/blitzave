import json
import logging
import sqlite3
import time

from blitzave.sources.base import AccountRow, BalanceRow, TxRow

logger = logging.getLogger(__name__)


def upsert_account(conn: sqlite3.Connection, user_id: int, row: AccountRow) -> int:
    """Insert the account if it's new. For an existing one, only the
    institution name is refreshed — account_type and asset_type/
    liability_type are the user's to correct (PATCH /api/accounts/{id}), so a
    resync never touches them."""
    existing = conn.execute(
        "SELECT id FROM accounts WHERE source = 'simplefin' AND external_id = ?",
        (row.external_id,),
    ).fetchone()
    if existing is not None:
        _refresh_institution(conn, existing[0], row.bank_name or row.issuer_name)
        return existing[0]

    cursor = conn.execute(
        """
        INSERT INTO accounts (user_id, account_type, account_number, source, external_id, meta)
        VALUES (?, ?, ?, 'simplefin', ?, ?)
        """,
        (user_id, row.account_type, row.account_number, row.external_id, json.dumps(row.meta)),
    )
    account_id = cursor.lastrowid

    if row.account_type == "asset":
        conn.execute(
            "INSERT INTO assets (account_id, bank_name, asset_type) VALUES (?, ?, ?)",
            (account_id, row.bank_name, row.asset_type),
        )
    else:
        conn.execute(
            "INSERT INTO liabilities (account_id, issuer_name, liability_type) VALUES (?, ?, ?)",
            (account_id, row.issuer_name, row.liability_type),
        )
    conn.commit()
    return account_id


def _refresh_institution(conn: sqlite3.Connection, account_id: int, institution: str | None) -> None:
    """The institution is the bank's data, not a user correction, so every
    sync may refresh it. This also repairs rows an early parser stored with
    the account's own name as the issuer. "Unknown" is the parser's
    placeholder for a missing org, never better than what's stored."""
    if not institution or institution == "Unknown":
        return
    conn.execute(
        "UPDATE assets SET bank_name = ? WHERE account_id = ?", (institution, account_id)
    )
    conn.execute(
        "UPDATE liabilities SET issuer_name = ? WHERE account_id = ?", (institution, account_id)
    )
    conn.commit()


def simplefin_accounts(conn: sqlite3.Connection) -> dict[str, int]:
    """Every stored SimpleFIN account: external_id → accounts.id."""
    rows = conn.execute("SELECT external_id, id FROM accounts WHERE source = 'simplefin'")
    return dict(rows.fetchall())


def holds_goals(conn: sqlite3.Connection, account_id: int) -> bool:
    """Whether any goal, active or completed, names this account as its home."""
    row = conn.execute("SELECT 1 FROM categories WHERE account_id = ? LIMIT 1", (account_id,))
    return row.fetchone() is not None


def remove_account(conn: sqlite3.Connection, account_id: int) -> None:
    """Delete one account and everything that hangs off it, in one commit:
    its pairs (a transfer's other leg stays, unlinked, and can be matched
    again), tags, transactions, balances, and the account itself. The caller
    checks holds_goals first: a goal's home is never removed here."""
    tx_ids = "SELECT id FROM transactions WHERE account_id = ?"
    try:
        conn.execute(
            f"DELETE FROM transfers WHERE debit_transaction_id IN ({tx_ids}) "
            f"OR credit_transaction_id IN ({tx_ids})",
            (account_id, account_id),
        )
        conn.execute(f"DELETE FROM transaction_tags WHERE transaction_id IN ({tx_ids})", (account_id,))
        conn.execute("DELETE FROM transactions WHERE account_id = ?", (account_id,))
        conn.execute("DELETE FROM balances WHERE account_id = ?", (account_id,))
        conn.execute("DELETE FROM assets WHERE account_id = ?", (account_id,))
        conn.execute("DELETE FROM liabilities WHERE account_id = ?", (account_id,))
        conn.execute("DELETE FROM accounts WHERE id = ?", (account_id,))
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def upsert_transaction(conn: sqlite3.Connection, user_id: int, account_id: int, row: TxRow) -> None:
    """Insert the transaction if it's new. Never change an existing one's
    amount — if the bank now reports a different figure for a known id, log
    it loudly and leave the stored row alone (a silent change could unbalance
    a transfer).

    A row's date can change: posted_on is the day of the purchase, and the
    bank's posted day is kept in meta.bank_posted_on (TODOS.md P1.17). A row
    stored before that, or a bank that sends a better date later, is put
    right the next time a sync brings it."""
    existing = conn.execute(
        "SELECT amount_cents, posted_on, json_extract(meta, '$.bank_posted_on') "
        "FROM transactions WHERE account_id = ? AND external_id = ?",
        (account_id, row.external_id),
    ).fetchone()
    if existing is not None:
        amount_cents, posted_on, bank_posted_on = existing
        if amount_cents != row.amount_cents:
            logger.warning(
                "transaction external_id=%s on account_id=%s: bank now reports "
                "amount_cents=%s but the stored row has amount_cents=%s — leaving "
                "the stored row unchanged",
                row.external_id,
                account_id,
                row.amount_cents,
                amount_cents,
            )
        elif (posted_on, bank_posted_on) != (row.posted_on, row.bank_posted_on):
            conn.execute(
                "UPDATE transactions SET posted_on = ?, meta = json_set(meta, '$.bank_posted_on', ?) "
                "WHERE account_id = ? AND external_id = ?",
                (row.posted_on, row.bank_posted_on, account_id, row.external_id),
            )
            conn.commit()
            if posted_on != row.posted_on:
                logger.info(
                    "transaction external_id=%s on account_id=%s: date %s -> %s",
                    row.external_id, account_id, posted_on, row.posted_on,
                )
        return

    meta = {"bank_posted_on": row.bank_posted_on} if row.bank_posted_on else {}
    conn.execute(
        """
        INSERT INTO transactions
            (user_id, account_id, external_id, amount_cents, currency, transaction_type,
             posted_on, description, merchant_name, meta, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            user_id,
            account_id,
            row.external_id,
            row.amount_cents,
            row.currency,
            row.transaction_type,
            row.posted_on,
            row.description,
            row.merchant_name,
            json.dumps(meta),
            int(time.time()),
        ),
    )
    conn.commit()


def upsert_balance(conn: sqlite3.Connection, account_id: int, row: BalanceRow) -> None:
    """Balances are a daily snapshot, not an append-only ledger like
    transactions — the latest figure for a given day should win if synced
    more than once that day."""
    conn.execute(
        """
        INSERT INTO balances (account_id, as_of, balance_cents)
        VALUES (?, ?, ?)
        ON CONFLICT (account_id, as_of) DO UPDATE SET balance_cents = excluded.balance_cents
        """,
        (account_id, row.as_of, row.balance_cents),
    )
    conn.commit()


def start_reconciling(conn: sqlite3.Connection, account_ids: set[int]) -> None:
    """Start each account's balance check (TODOS.md P0.11) at its latest
    recorded balance, unless it has started already. The start keeps that
    balance, its day, and the newest transaction id: every row up to that id
    came in with or before the balance, so it's already in it. Set once and
    never moved, so a row that comes through late still counts."""
    newest = conn.execute("SELECT COALESCE(MAX(id), 0) FROM transactions").fetchone()[0]
    for account_id in account_ids:
        row = conn.execute(
            """
            SELECT b.as_of, b.balance_cents
            FROM accounts a
            JOIN balances b ON b.account_id = a.id
            WHERE a.id = ? AND json_extract(a.meta, '$.reconciliation_start') IS NULL
            ORDER BY b.as_of DESC
            LIMIT 1
            """,
            (account_id,),
        ).fetchone()
        if row is None:
            continue  # started already
        start = {"as_of": row[0], "balance_cents": row[1], "last_transaction_id": newest}
        conn.execute(
            "UPDATE accounts SET meta = json_set(meta, '$.reconciliation_start', json(?)) WHERE id = ?",
            (json.dumps(start), account_id),
        )
    conn.commit()


def get_watermark(conn: sqlite3.Connection, job: str) -> str | None:
    row = conn.execute("SELECT watermark FROM job_runs WHERE job = ?", (job,)).fetchone()
    return row[0] if row else None


def last_ok_at(conn: sqlite3.Connection, job: str) -> int | None:
    """When the job last finished (unix seconds): for `ingest`, "last synced"."""
    row = conn.execute("SELECT last_ok_at FROM job_runs WHERE job = ?", (job,)).fetchone()
    return row[0] if row else None


def set_watermark(conn: sqlite3.Connection, job: str, watermark: str) -> None:
    conn.execute(
        """
        INSERT INTO job_runs (job, last_ok_at, watermark)
        VALUES (?, ?, ?)
        ON CONFLICT (job) DO UPDATE SET last_ok_at = excluded.last_ok_at, watermark = excluded.watermark
        """,
        (job, int(time.time()), watermark),
    )
    conn.commit()
