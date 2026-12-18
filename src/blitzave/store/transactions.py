import json
import sqlite3
from collections.abc import Sequence

from blitzave.refine.transfers import kind_of
from blitzave.store.categories import upsert_rule

# Whitelisted sort columns — the API's sort param maps here, so user input
# never reaches the ORDER BY clause as raw SQL.
_SORT_COLUMNS = {
    "date": "a.purchased_on",
    "amount": "a.amount_cents",
    "description": "a.description COLLATE NOCASE",
}


class TransactionNotFoundError(Exception):
    """No transaction exists with the given id."""


class AmbiguousTransactionError(Exception):
    """More than one transaction carries this external id (possible across accounts)."""


class UnknownCategoryError(Exception):
    """The split map references a category id that doesn't exist."""


class UnknownTagError(Exception):
    """The tag list references a tag id that doesn't exist."""


def _tags_for(
    conn: sqlite3.Connection, internal_ids: list[int]
) -> dict[int, list[dict]]:
    if not internal_ids:
        return {}
    placeholders = ",".join("?" * len(internal_ids))
    tags_by_txn: dict[int, list[dict]] = {}
    for txn_id, tag_id, tag_name in conn.execute(
        f"""
        SELECT tt.transaction_id, t.id, t.name
        FROM transaction_tags tt JOIN tags t ON t.id = tt.tag_id
        WHERE tt.transaction_id IN ({placeholders})
        ORDER BY t.name COLLATE NOCASE
        """,
        internal_ids,
    ):
        tags_by_txn.setdefault(txn_id, []).append({"id": tag_id, "name": tag_name})
    return tags_by_txn


def _row_to_dict(row: tuple, tags: list[dict]) -> dict:
    return {
        "id": row[1],  # SimpleFIN's own transaction id — never the internal one
        "account_id": row[2],
        "account_display_name": row[3],
        "purchased_on": row[4],
        "amount_cents": row[5],
        "currency": row[6],
        "transaction_type": row[7],
        "status": row[15],  # "pending" until the bank posts it, then "posted" for good
        "description": row[8],
        "merchant_name": row[9],
        "categories": json.loads(row[10]),
        "categories_set_by": row[11],
        "tags": tags,
        # Set when this row is one leg of a pair. The kind (transfer, refund,
        # credit) is worked out from the two legs, never stored.
        "transfer_id": row[12],
        "transfer_kind": None if row[12] is None else kind_of(bool(row[13]), row[8], row[14]),
    }


def _other_leg_sql(column: str) -> str:
    """`column` of the other leg of the pair row `a` is in (NULL when `a` is
    in no pair). Every pair is one `transfers` row (migration 007)."""
    return f"""(SELECT {column} FROM transfers tr
            JOIN transactions o ON o.id = CASE WHEN tr.debit_transaction_id = a.id
                THEN tr.credit_transaction_id ELSE tr.debit_transaction_id END
            WHERE tr.debit_transaction_id = a.id OR tr.credit_transaction_id = a.id)"""


# The id of the pair `a` is in: what group_pairs collapses into one item.
PAIR_ID_SQL = _other_leg_sql("tr.id")
# ...only when that pair's legs share an account. Used when the list is
# scoped to one account, where each account shows its own side of a transfer.
SAME_ACCOUNT_PAIR_ID_SQL = _other_leg_sql(
    "CASE WHEN o.account_id = a.account_id THEN tr.id END"
)

# What the pair `a` is in is called (transfer, refund, credit), via the
# pair_kind() SQL function, which is kind_of registered on the connection.
PAIR_KIND_SQL = _other_leg_sql(
    "pair_kind(o.account_id = a.account_id, a.description, o.description)"
)


def _pair_kind(same_account: int, description: str, other_description: str) -> str:
    return kind_of(bool(same_account), description, other_description)

_SELECT = f"""
    SELECT a.id, a.external_id, acc.external_id, acc.display_name, a.purchased_on,
           a.amount_cents, a.currency, a.transaction_type, a.description,
           a.merchant_name, a.categories, a.categories_set_by,
           {_other_leg_sql("tr.id")},
           {_other_leg_sql("o.account_id = a.account_id")},
           {_other_leg_sql("o.description")},
           a.status
"""


def _marks(values: Sequence) -> str:
    return ",".join("?" * len(values))


def _filed_under_sql(category_ids: Sequence[int]) -> str:
    """True when any part of row `a`'s split is in one of the categories."""
    return (
        "EXISTS (SELECT 1 FROM json_each(a.categories) je"
        f" WHERE CAST(je.key AS INTEGER) IN ({_marks(category_ids)}))"
    )


def list_transactions(
    conn: sqlite3.Connection,
    *,
    account_external_ids: Sequence[str] = (),
    start: str | None = None,
    end: str | None = None,
    q: str | None = None,
    category_ids: Sequence[int] = (),
    not_category_ids: Sequence[int] = (),
    tag_id: int | None = None,
    min_cents: int | None = None,
    max_cents: int | None = None,
    direction: str | None = None,
    sort: str = "date",
    order: str = "desc",
    limit: int = 100,
    offset: int = 0,
    kind: str | None = None,
    group_pairs: bool = False,
    ids: Sequence[int] | None = None,
) -> tuple[int, list[dict]]:
    """Reads transactions, not the activity view, so each account shows its
    real debits and credits — a card payment still appears in checking.
    Transfer legs are labelled with transfer_id and pending rows with status;
    totals and analysis still read activity, so neither counts as spending.

    Accounts and categories match any of the ones given; not_category_ids
    leaves out a row with any part in one of them. min_cents and max_cents
    are how big the transaction is, whichever way the money went; direction
    is which way ("in" or "out").

    kind narrows to one sort of row: "transaction" (not in any pair), or
    "transfer" / "refund" / "credit" (a leg of that kind of pair).

    ids narrows to those internal row ids. The route uses it for "everything
    from one merchant": the merchant key is computed in Python (like rule
    matching, see unpaired_descriptions), so the route works out the ids and
    hands them here. None means no filter; an empty list means nothing matches.

    With group_pairs, each pair comes back as one "pair" item (see
    _list_grouped)."""
    if ids is not None and not ids:
        return 0, []  # no ids can match; skip an empty IN ()
    where = []
    params: list = []
    if ids is not None:
        where.append(f"a.id IN ({_marks(ids)})")
        params.extend(ids)
    if account_external_ids:
        where.append(f"acc.external_id IN ({_marks(account_external_ids)})")
        params.extend(account_external_ids)
    if start:
        where.append("a.purchased_on >= ?")
        params.append(start)
    if end:
        where.append("a.purchased_on <= ?")
        params.append(end)
    if q:
        where.append("(a.description LIKE ? OR COALESCE(a.merchant_name, '') LIKE ?)")
        like = f"%{q}%"
        params.extend([like, like])
    if min_cents is not None:
        where.append("ABS(a.amount_cents) >= ?")
        params.append(min_cents)
    if max_cents is not None:
        where.append("ABS(a.amount_cents) <= ?")
        params.append(max_cents)
    if direction is not None:
        where.append("a.amount_cents > 0" if direction == "in" else "a.amount_cents < 0")
    if not_category_ids:
        where.append(f"NOT {_filed_under_sql(not_category_ids)}")
        params.extend(not_category_ids)
    if category_ids:
        where.append(_filed_under_sql(category_ids))
        params.extend(category_ids)
        # A transfer or refund leg doesn't count toward its category's total,
        # so it mustn't be listed under that category either. A pending row is
        # listed, marked as pending: it will count once it posts.
        where.append("a.id IN (SELECT id FROM unpaired)")
    if tag_id is not None:
        where.append(
            "EXISTS (SELECT 1 FROM transaction_tags tt WHERE tt.transaction_id = a.id AND tt.tag_id = ?)"
        )
        params.append(tag_id)
    if kind == "transaction":
        where.append("a.id IN (SELECT id FROM unpaired)")
    elif kind is not None:
        conn.create_function("pair_kind", 3, _pair_kind, deterministic=True)
        where.append(f"{PAIR_KIND_SQL} = ?")
        params.append(kind)

    where_sql = ("WHERE " + " AND ".join(where)) if where else ""
    base = f"FROM transactions a JOIN accounts acc ON acc.id = a.account_id {where_sql}"
    direction = "ASC" if order == "asc" else "DESC"

    if group_pairs:
        # Scoped to one account, only that account's side of a transfer is
        # listed, so only same-account pairs (refunds, credits) collapse.
        pair_id_sql = SAME_ACCOUNT_PAIR_ID_SQL if account_external_ids else PAIR_ID_SQL
        return _list_grouped(conn, base, params, pair_id_sql, sort, direction, limit, offset)

    total = conn.execute(f"SELECT COUNT(*) {base}", params).fetchone()[0]

    sort_column = _SORT_COLUMNS[sort]
    rows = conn.execute(
        f"{_SELECT} {base} ORDER BY {sort_column} {direction}, a.id {direction} LIMIT ? OFFSET ?",
        (*params, limit, offset),
    ).fetchall()

    tags_by_txn = _tags_for(conn, [r[0] for r in rows])
    return total, [_row_to_dict(r, tags_by_txn.get(r[0], [])) for r in rows]


_GROUP_SORT_COLUMNS = {
    "date": "s_date",
    "amount": "s_amount",
    "description": "s_description COLLATE NOCASE",
}


def _list_grouped(
    conn: sqlite3.Connection,
    base: str,
    params: list,
    pair_id_sql: str,
    sort: str,
    direction: str,
    limit: int,
    offset: int,
) -> tuple[int, list[dict]]:
    """Collapse each pair (the ones pair_id_sql picks) into one item BEFORE
    sorting and paging. Grouping on the client can't work: sorted by amount,
    -$14.02 and +$14.02 land far apart and can fall on different pages. A
    pair is listed when either half matches the filters, and sorts by its
    later date, its net amount, and its combined description. Read-only:
    nothing is written."""
    items_sql = f"""
        WITH matched AS (
            SELECT a.id AS txn_id, {pair_id_sql} AS pair_id
            {base}
        ),
        items AS (
            SELECT DISTINCT
                   CASE WHEN pair_id IS NULL THEN txn_id END AS txn_id,
                   pair_id
            FROM matched
        ),
        sortable AS (
            SELECT i.txn_id, i.pair_id,
                   COALESCE(t.purchased_on, MAX(d.purchased_on, c.purchased_on)) AS s_date,
                   COALESCE(t.amount_cents, d.amount_cents + c.amount_cents) AS s_amount,
                   COALESCE(t.description, d.description || ' + ' || c.description)
                       AS s_description,
                   COALESCE(t.id, d.id) AS s_tiebreak
            FROM items i
            LEFT JOIN transactions t ON t.id = i.txn_id
            LEFT JOIN transfers r ON r.id = i.pair_id
            LEFT JOIN transactions d ON d.id = r.debit_transaction_id
            LEFT JOIN transactions c ON c.id = r.credit_transaction_id
        )
    """
    total = conn.execute(f"{items_sql} SELECT COUNT(*) FROM items", params).fetchone()[0]
    sort_column = _GROUP_SORT_COLUMNS[sort]
    page = conn.execute(
        f"""{items_sql}
        SELECT txn_id, pair_id FROM sortable
        ORDER BY {sort_column} {direction}, s_tiebreak {direction}
        LIMIT ? OFFSET ?""",
        (*params, limit, offset),
    ).fetchall()

    pair_ids = [pair_id for _, pair_id in page if pair_id is not None]
    legs_by_pair = {}
    if pair_ids:
        placeholders = ",".join("?" * len(pair_ids))
        legs_by_pair = {
            row[0]: (row[1], row[2])
            for row in conn.execute(
                "SELECT id, debit_transaction_id, credit_transaction_id "
                f"FROM transfers WHERE id IN ({placeholders})",
                pair_ids,
            )
        }

    internal_ids = [txn_id for txn_id, _ in page if txn_id is not None]
    for debit_id, credit_id in legs_by_pair.values():
        internal_ids.extend((debit_id, credit_id))
    rows_by_id = {}
    if internal_ids:
        placeholders = ",".join("?" * len(internal_ids))
        raw = conn.execute(
            f"{_SELECT} FROM transactions a JOIN accounts acc ON acc.id = a.account_id "
            f"WHERE a.id IN ({placeholders})",
            internal_ids,
        ).fetchall()
        tags_by_txn = _tags_for(conn, [r[0] for r in raw])
        rows_by_id = {r[0]: _row_to_dict(r, tags_by_txn.get(r[0], [])) for r in raw}

    items = []
    for txn_id, pair_id in page:
        if pair_id is None:
            items.append({"kind": "transaction", **rows_by_id[txn_id]})
        else:
            debit_id, credit_id = legs_by_pair[pair_id]
            items.append(_pair_group(pair_id, rows_by_id[debit_id], rows_by_id[credit_id]))
    return total, items


def _pair_group(transfer_id: int, debit: dict, credit: dict) -> dict:
    """One list item for a pair: a transfer between two accounts, or a charge
    and the refund/credit linked to it. Both bank records stay intact inside
    `legs`; the group only nets them for display (zero, since a pair cancels
    exactly). account_* is the debit leg's: where the money left from."""
    return {
        "kind": "pair",
        "id": f"pair-{transfer_id}",
        "transfer_id": transfer_id,
        "transfer_kind": debit["transfer_kind"],
        "account_id": debit["account_id"],
        "account_display_name": debit["account_display_name"],
        "purchased_on": max(debit["purchased_on"], credit["purchased_on"]),
        "amount_cents": debit["amount_cents"] + credit["amount_cents"],
        "currency": debit["currency"],
        "description": f"{debit['description']} + {credit['description']}",
        "legs": [debit, credit],
    }


def get_transaction(conn: sqlite3.Connection, external_id: str) -> dict:
    rows = conn.execute(
        f"{_SELECT} FROM transactions a JOIN accounts acc ON acc.id = a.account_id "
        "WHERE a.external_id = ?",
        (external_id,),
    ).fetchall()
    if not rows:
        raise TransactionNotFoundError(f"no transaction with id {external_id}")
    if len(rows) > 1:
        raise AmbiguousTransactionError(
            f"transaction id {external_id} exists in more than one account"
        )
    row = rows[0]
    tags_by_txn = _tags_for(conn, [row[0]])
    return _row_to_dict(row, tags_by_txn.get(row[0], []))


def unpaired_descriptions(conn: sqlite3.Connection) -> list[dict]:
    """Every unpaired row's internal id, description and who set its
    categories — what rule matching needs. Matching itself happens outside
    store/, because the key is computed in Python (refine/categorize.py).
    Pending rows too; transfer legs never get a category."""
    rows = conn.execute(
        "SELECT id, description, categories_set_by FROM unpaired"
    ).fetchall()
    return [{"id": r[0], "description": r[1], "categories_set_by": r[2]} for r in rows]


def _check_ids_exist(conn: sqlite3.Connection, table: str, ids: list[int]) -> list[int]:
    placeholders = ",".join("?" * len(ids))
    known = {
        r[0]
        for r in conn.execute(
            f"SELECT id FROM {table} WHERE id IN ({placeholders})", ids
        )
    }
    return [i for i in ids if i not in known]


def update_metadata(
    conn: sqlite3.Connection,
    external_id: str,
    *,
    categories: dict[int, int] | None = None,
    tags: list[int] | None = None,
    rule_key: str | None = None,
    matching_ids: list[int] | None = None,
) -> int:
    """The only mutable parts of a transaction are its metadata — categories
    (the split, in cents) and tags. Amount, date, description, and account
    are the bank's record and are never editable through any path.

    categories is the split in cents ({category_id: cents}, signed like the
    row, adding up to its amount): the API works it out with
    refine/splits.py, and the database refuses anything else.

    "Apply to all" passes rule_key (match_key of the description) and
    matching_ids (the unpaired rows the caller found with that key). The
    single category then becomes a rule under that key, and every OTHER
    matching row is recategorized now — even ones the user set by hand,
    because they just said "all". Everything lands in one commit. Returns how
    many other transactions were recategorized (0 without a rule_key)."""
    rows = conn.execute(
        "SELECT id, user_id, description FROM transactions WHERE external_id = ?",
        (external_id,),
    ).fetchall()
    if not rows:
        raise TransactionNotFoundError(f"no transaction with id {external_id}")
    if len(rows) > 1:
        raise AmbiguousTransactionError(
            f"transaction id {external_id} exists in more than one account"
        )
    txn_id, user_id, description = rows[0]

    if categories is not None:
        if categories:
            missing = _check_ids_exist(conn, "categories", list(categories))
            if missing:
                raise UnknownCategoryError(f"unknown category ids: {missing}")
        conn.execute(
            "UPDATE transactions SET categories = ?, categories_set_by = 'user' WHERE id = ?",
            (json.dumps({str(k): v for k, v in categories.items()}), txn_id),
        )

    applied_to_count = 0
    if rule_key is not None:
        # The API only allows apply to all with exactly one category.
        category_id = next(iter(categories))
        upsert_rule(conn, user_id, rule_key, description, category_id)
        # A rule files each row's whole amount.
        for other_id in matching_ids or []:
            cursor = conn.execute(
                """
                UPDATE transactions SET categories = json_object(?, amount_cents),
                                        categories_set_by = 'rule'
                WHERE id = ? AND id <> ? AND user_id = ?
                  AND id IN (SELECT id FROM unpaired)
                """,
                (str(category_id), other_id, txn_id, user_id),
            )
            applied_to_count += cursor.rowcount

    if tags is not None:
        unique_tags = sorted(set(tags))
        if unique_tags:
            missing = _check_ids_exist(conn, "tags", unique_tags)
            if missing:
                raise UnknownTagError(f"unknown tag ids: {missing}")
        conn.execute("DELETE FROM transaction_tags WHERE transaction_id = ?", (txn_id,))
        for tag_id in unique_tags:
            conn.execute(
                "INSERT INTO transaction_tags (transaction_id, tag_id) VALUES (?, ?)",
                (txn_id, tag_id),
            )

    conn.commit()
    return applied_to_count


def row_ids(conn: sqlite3.Connection, keys: list[tuple[str, str]]) -> list[int]:
    """Internal ids for (account id, transaction id) pairs, the public ids a
    listed row carries. A transaction id alone can repeat across accounts."""
    found = []
    for account_id, external_id in keys:
        row = conn.execute(
            "SELECT t.id FROM transactions t JOIN accounts a ON a.id = t.account_id "
            "WHERE a.external_id = ? AND t.external_id = ?",
            (account_id, external_id),
        ).fetchone()
        if row is not None:
            found.append(row[0])
    return found


def set_category(
    conn: sqlite3.Connection, txn_ids: list[int], category_id: int
) -> list[tuple[int, str, str | None, int]]:
    """Files these rows (internal ids) under one category, as the user's own
    choice. One commit. A row that has become a pair's leg is skipped, since
    legs never take a category. Returns each changed row's id, categories and
    categories_set_by from before, and its amount: all an undo needs."""
    if not txn_ids:
        return []
    placeholders = ",".join("?" * len(txn_ids))
    before = conn.execute(
        "SELECT id, categories, categories_set_by, amount_cents FROM unpaired "
        f"WHERE id IN ({placeholders})",
        txn_ids,
    ).fetchall()
    conn.executemany(
        "UPDATE transactions SET categories = json_object(?, amount_cents), "
        "categories_set_by = 'user' WHERE id = ?",
        [(str(category_id), row[0]) for row in before],
    )
    conn.commit()
    return before


def restore_categories(
    conn: sqlite3.Connection, category_id: int, before: list[tuple[int, str, str | None, int]]
) -> None:
    """Undoes set_category, row by row, except on a row whose categories
    have changed since: that newer choice stands. So does a pending row whose
    amount has changed, since the old split no longer adds up to it."""
    conn.executemany(
        "UPDATE transactions SET categories = ?, categories_set_by = ? "
        "WHERE id = ? AND amount_cents = ? AND categories = json_object(?, amount_cents)",
        [
            (categories, set_by, txn_id, amount_cents, str(category_id))
            for txn_id, categories, set_by, amount_cents in before
        ],
    )
    conn.commit()


def goal_account_rows(conn: sqlite3.Connection, since: str) -> list[dict]:
    """Every posted transaction in a goal account (asset_type 'targeted')
    dated on or after `since`, transfer legs included: a transfer in is
    exactly how money gets set aside. account_id is the public id."""
    rows = conn.execute(
        """
        SELECT a.external_id, t.purchased_on, t.amount_cents, t.description
        FROM transactions t
        JOIN accounts a ON a.id = t.account_id
        JOIN assets s ON s.account_id = a.id AND s.asset_type = 'targeted'
        WHERE t.status = 'posted' AND t.purchased_on >= ?
        ORDER BY t.purchased_on, t.id
        """,
        (since,),
    ).fetchall()
    return [
        {"account_id": r[0], "purchased_on": r[1], "amount_cents": r[2], "description": r[3]}
        for r in rows
    ]


def spending_rows(conn: sqlite3.Connection, since: str) -> list[dict]:
    """Spending since `since`: debits in activity (never a transfer leg),
    outside goal accounts, and not filed under a savings category (money
    moved to an account BlitZave can't see). amount_cents is positive."""
    rows = conn.execute(
        """
        SELECT t.purchased_on, -t.amount_cents, t.description
        FROM activity t
        WHERE t.amount_cents < 0 AND t.purchased_on >= ?
          AND NOT EXISTS (
            SELECT 1 FROM assets s WHERE s.account_id = t.account_id AND s.asset_type = 'targeted'
          )
          AND NOT EXISTS (
            SELECT 1 FROM json_each(t.categories) je
            JOIN categories c ON c.id = CAST(je.key AS INTEGER)
            WHERE c.kind = 'savings'
          )
        ORDER BY t.purchased_on, t.id
        """,
        (since,),
    ).fetchall()
    return [{"purchased_on": r[0], "amount_cents": r[1], "description": r[2]} for r in rows]


def first_purchased_on(conn: sqlite3.Connection) -> str | None:
    """The date the data starts: the oldest posted transaction BlitZave has."""
    return conn.execute(
        "SELECT MIN(purchased_on) FROM transactions WHERE status = 'posted'"
    ).fetchone()[0]


def recurring_rows(conn: sqlite3.Connection) -> list[dict]:
    """Every debit in activity (posted, never a transfer leg), oldest first:
    what refine/recurring.find_series reads. amount_cents stays negative."""
    rows = conn.execute(
        """
        SELECT external_id, purchased_on, amount_cents, description, merchant_name
        FROM activity
        WHERE amount_cents < 0
        ORDER BY purchased_on, id
        """
    ).fetchall()
    return [
        {"external_id": r[0], "purchased_on": r[1], "amount_cents": r[2],
         "description": r[3], "merchant_name": r[4]}
        for r in rows
    ]
