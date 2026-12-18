import json
import sqlite3


class AccountNotFoundError(Exception):
    """No account exists with the given id."""


class AccountConflictError(Exception):
    """The correction would collide with another account's display_name."""


class AccountStillTrackedError(Exception):
    """SimpleFIN still returns the account, so it can't be removed here."""


class AccountHoldsGoalsError(Exception):
    """The account is home to active goals, so it stays a targeted savings
    account until they move or complete (migration 009)."""


def list_accounts(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        """
        SELECT a.external_id, a.account_type, a.account_number, a.display_name,
               assets.bank_name, assets.asset_type,
               liabilities.issuer_name, liabilities.liability_type,
               b.balance_cents, b.as_of,
               json_extract(a.meta, '$.name'), json_extract(a.meta, '$.nickname'),
               json_extract(a.meta, '$.job_guessed')
        FROM accounts a
        LEFT JOIN assets ON assets.account_id = a.id
        LEFT JOIN liabilities ON liabilities.account_id = a.id
        LEFT JOIN balances b ON b.account_id = a.id
            AND b.as_of = (SELECT MAX(as_of) FROM balances b2 WHERE b2.account_id = a.id)
        ORDER BY a.id
        """
    ).fetchall()
    return [
        {
            "id": row[0],  # SimpleFIN's own account id — never an internal sequential one
            "account_type": row[1],
            "account_number": row[2],
            # `name` is what everything shows: the user's own name for the account
            # (rename_account), or SimpleFIN's until they give it one. SimpleFIN's
            # ("Platinum Card® (1002)") is always there too, as it says which bank
            # and account this is. display_name is the schema's uniqueness key
            # ("liability-1002"), only a fallback for an account with no name.
            "name": row[11] or row[10] or row[3],
            "simplefin_name": row[10] or row[3],
            "display_name": row[3],
            "bank_name": row[4],
            "asset_type": row[5],
            "issuer_name": row[6],
            "liability_type": row[7],
            "balance_cents": row[8],
            "balance_as_of": row[9],
            # True until the user answers "Is that right?" (update_account_type).
            # Absent from meta means asked and answered, or older than the question.
            "job_guessed": bool(row[12]),
        }
        for row in rows
    ]


def reconciliation_facts(conn: sqlite3.Connection) -> dict[str, dict]:
    """What each account's balance check needs (TODOS.md P0.11), by public
    id, for accounts where a sync has started one: where it started, and
    every posted transaction that arrived after that (a higher id than the
    newest posted one then, or one that was still pending then), oldest
    first. Each is dated by the day the bank posted it,
    not the purchase (P1.17): the check is about when a row reached the
    balance, and a purchase can be days earlier. A row whose
    posted day isn't filled in yet goes by the date it has."""
    facts = {}
    for account_id, external_id, start_json in conn.execute(
        """
        SELECT id, external_id, json_extract(meta, '$.reconciliation_start')
        FROM accounts
        WHERE json_extract(meta, '$.reconciliation_start') IS NOT NULL
        ORDER BY id
        """
    ).fetchall():
        start = json.loads(start_json)
        arrived = conn.execute(
            """
            SELECT COALESCE(bank_posted_on, purchased_on) AS posted, amount_cents
            FROM transactions
            WHERE account_id = ? AND status = 'posted'
              AND (id > ? OR id IN (SELECT value FROM json_each(?)))
            ORDER BY posted, id
            """,
            (account_id, start["last_transaction_id"], json.dumps(start.get("pending_ids", []))),
        ).fetchall()
        facts[external_id] = {
            "start": {"as_of": start["as_of"], "balance_cents": start["balance_cents"]},
            "arrived": [{"bank_posted_on": p, "amount_cents": c} for p, c in arrived],
        }
    return facts


def update_account_type(
    conn: sqlite3.Connection,
    external_id: str,
    account_type: str,
    asset_type: str | None,
    liability_type: str | None,
) -> None:
    """Correct a guessed account_type/asset_type/liability_type, addressed by
    SimpleFIN's own account id (the public identifier — see list_accounts).
    Moves the account between the assets/liabilities extension tables when
    account_type itself changes. bank_name and issuer_name are the same
    institution seen from two tables, so it travels with the account across
    the move; only an account with neither falls back to the name SimpleFIN
    gave it (stashed in accounts.meta at ingest)."""
    row = conn.execute(
        """
        SELECT a.id, a.meta, assets.bank_name, liabilities.issuer_name
        FROM accounts a
        LEFT JOIN assets ON assets.account_id = a.id
        LEFT JOIN liabilities ON liabilities.account_id = a.id
        WHERE a.source = 'simplefin' AND a.external_id = ?
        """,
        (external_id,),
    ).fetchone()
    if row is None:
        raise AccountNotFoundError(f"no account with id {external_id}")
    account_id, meta_json, bank_name, issuer_name = row
    institution = bank_name or issuer_name or json.loads(meta_json).get("name", "Unknown")

    try:
        conn.execute(
            "UPDATE accounts SET account_type = ? WHERE id = ?", (account_type, account_id)
        )

        if account_type == "asset":
            conn.execute(
                """
                INSERT INTO assets (account_id, bank_name, asset_type) VALUES (?, ?, ?)
                ON CONFLICT (account_id) DO UPDATE SET asset_type = excluded.asset_type
                """,
                (account_id, institution, asset_type),
            )
            conn.execute("DELETE FROM liabilities WHERE account_id = ?", (account_id,))
        else:
            issuer_name = institution
            conn.execute(
                """
                INSERT INTO liabilities (account_id, issuer_name, liability_type) VALUES (?, ?, ?)
                ON CONFLICT (account_id) DO UPDATE SET liability_type = excluded.liability_type
                """,
                (account_id, issuer_name, liability_type),
            )
            conn.execute("DELETE FROM assets WHERE account_id = ?", (account_id,))
        # Any answer, even the job it already had, settles the question.
        conn.execute(
            "UPDATE accounts SET meta = json_remove(meta, '$.job_guessed') WHERE id = ?",
            (account_id,),
        )
    except sqlite3.IntegrityError as e:
        conn.rollback()
        if "display_name" in str(e):
            raise AccountConflictError(
                f"another account already has the display_name this correction would produce: {e}"
            ) from e
        if "holds goals" in str(e):
            raise AccountHoldsGoalsError(str(e)) from e
        raise
    except Exception:
        conn.rollback()
        raise

    conn.commit()


def rename_account(conn: sqlite3.Connection, external_id: str, name: str | None) -> None:
    """Save the user's own name for an account, or with None go back to
    SimpleFIN's. It's kept in meta.nickname, beside SimpleFIN's meta.name,
    which is never changed. Two accounts may share a name: SimpleFIN's still
    tells them apart."""
    if name is None:
        cursor = conn.execute(
            "UPDATE accounts SET meta = json_remove(meta, '$.nickname') "
            "WHERE source = 'simplefin' AND external_id = ?",
            (external_id,),
        )
    else:
        cursor = conn.execute(
            "UPDATE accounts SET meta = json_set(meta, '$.nickname', ?) "
            "WHERE source = 'simplefin' AND external_id = ?",
            (name, external_id),
        )
    if cursor.rowcount == 0:
        raise AccountNotFoundError(f"no account with id {external_id}")
    conn.commit()


def goal_balance_history(conn: sqlite3.Connection, since: str) -> dict[str, list[tuple[str, int]]]:
    """Each goal account's recorded balances since `since`, oldest first, by
    public account id. A goal's funded day is read from these."""
    history: dict[str, list[tuple[str, int]]] = {}
    for external_id, as_of, cents in conn.execute(
        """
        SELECT a.external_id, b.as_of, b.balance_cents
        FROM balances b
        JOIN accounts a ON a.id = b.account_id
        JOIN assets s ON s.account_id = a.id AND s.asset_type = 'targeted'
        WHERE b.as_of >= ?
        ORDER BY b.as_of
        """,
        (since,),
    ):
        history.setdefault(external_id, []).append((as_of, cents))
    return history


def sync_states(conn: sqlite3.Connection) -> dict[str, dict]:
    """What the last sync recorded for each account (TODOS.md P0.10), by
    public id: {"ok_on", "problem"}. {} for an account no
    sync has recorded yet (one from before this was kept, or Demo's)."""
    return {
        external_id: json.loads(state) if state else {}
        for external_id, state in conn.execute(
            "SELECT external_id, json_extract(meta, '$.sync') FROM accounts ORDER BY id"
        )
    }


def set_sync_states(conn: sqlite3.Connection, states: dict[str, dict]) -> None:
    """Replace each account's meta.sync with what this sync found. Every
    other key in meta (the bank's name for the account, say) is left alone."""
    for external_id, state in states.items():
        conn.execute(
            "UPDATE accounts SET meta = json_set(meta, '$.sync', json(?)) "
            "WHERE source = 'simplefin' AND external_id = ?",
            (json.dumps(state), external_id),
        )
    conn.commit()
