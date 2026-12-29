import sqlite3


class TagNotFoundError(Exception):
    """No tag exists with the given id."""


class DuplicateTagError(Exception):
    """A tag with that name already exists for this user."""


def list_tags(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        "SELECT id, name FROM tags ORDER BY name COLLATE NOCASE"
    ).fetchall()
    return [{"id": r[0], "name": r[1]} for r in rows]


def create_tag(conn: sqlite3.Connection, user_id: int, name: str) -> dict:
    try:
        cursor = conn.execute(
            "INSERT INTO tags (user_id, name) VALUES (?, ?)", (user_id, name)
        )
    except sqlite3.IntegrityError as e:
        raise DuplicateTagError(f"a tag named {name!r} already exists") from e
    conn.commit()
    return {"id": cursor.lastrowid, "name": name}


def tag_transactions(
    conn: sqlite3.Connection, user_id: int, name: str, txn_ids: list[int]
) -> tuple[int, bool, list[int]]:
    """Puts one tag, found or made by name, on these rows (internal ids),
    keeping every tag they already have. One commit. Returns the tag's id,
    whether it was made just now, and the rows that gained it: all an undo
    needs."""
    row = conn.execute(
        "SELECT id FROM tags WHERE user_id = ? AND name = ?", (user_id, name)
    ).fetchone()
    created = row is None
    if created:
        tag_id = conn.execute(
            "INSERT INTO tags (user_id, name) VALUES (?, ?)", (user_id, name)
        ).lastrowid
    else:
        tag_id = row[0]
    added = [
        txn_id
        for txn_id in txn_ids
        if conn.execute(
            "INSERT OR IGNORE INTO transaction_tags (transaction_id, tag_id) VALUES (?, ?)",
            (txn_id, tag_id),
        ).rowcount
    ]
    conn.commit()
    return tag_id, created, added


def untag_transactions(
    conn: sqlite3.Connection, tag_id: int, txn_ids: list[int], drop_tag: bool
) -> None:
    """Undoes tag_transactions: takes the tag off exactly those rows, and
    with drop_tag, removes the tag itself if nothing else uses it."""
    conn.executemany(
        "DELETE FROM transaction_tags WHERE tag_id = ? AND transaction_id = ?",
        [(tag_id, txn_id) for txn_id in txn_ids],
    )
    if drop_tag:
        conn.execute(
            "DELETE FROM tags WHERE id = ? "
            "AND NOT EXISTS (SELECT 1 FROM transaction_tags WHERE tag_id = ?)",
            (tag_id, tag_id),
        )
    conn.commit()


def monthly_totals(conn: sqlite3.Connection, tag_id: int, start: str, end: str) -> dict[str, int]:
    """A tag's net amount_cents per calendar month ("YYYY-MM") over activity
    rows (never a transfer leg) in the date range."""
    rows = conn.execute(
        """
        SELECT substr(a.purchased_on, 1, 7), SUM(a.amount_cents)
        FROM activity a JOIN transaction_tags tt ON tt.transaction_id = a.id
        WHERE tt.tag_id = ? AND a.purchased_on >= ? AND a.purchased_on <= ?
        GROUP BY 1
        """,
        (tag_id, start, end),
    ).fetchall()
    return dict(rows)


def summary(conn: sqlite3.Connection) -> list[dict]:
    """Every tag that's on some activity, over its own dates rather than a
    month: how many transactions, the first and last of them, and what went
    out per month (money back makes it smaller). A trip doesn't end when the
    month does."""
    found: dict[int, dict] = {}
    for tag_id, name, month, count, first_on, last_on, cents in conn.execute(
        """
        SELECT g.id, g.name, substr(a.purchased_on, 1, 7), COUNT(*),
               MIN(a.purchased_on), MAX(a.purchased_on), -SUM(a.amount_cents)
        FROM activity a
        JOIN transaction_tags tt ON tt.transaction_id = a.id
        JOIN tags g ON g.id = tt.tag_id
        GROUP BY 1, 3
        ORDER BY 1, 3
        """
    ):
        tag = found.setdefault(
            tag_id, {"id": tag_id, "name": name, "count": 0, "first_on": first_on, "months": {}}
        )
        tag["count"] += count
        tag["last_on"] = last_on
        tag["months"][month] = cents
    return list(found.values())


def by_category(conn: sqlite3.Connection) -> dict[int, list[dict]]:
    """Each tag's activity by where it's filed, over the tag's own dates: a
    split row's parts each under their own category, and rows filed nowhere
    under category_id None. Money out is positive. A tag's parts add up to
    its summary(), to the cent."""
    found: dict[int, list[dict]] = {}
    for tag_id, category_id, name, cents in conn.execute(
        """
        SELECT tt.tag_id, c.id, c.name, -SUM(je.value)
        FROM activity a
        JOIN transaction_tags tt ON tt.transaction_id = a.id
        JOIN json_each(a.categories) je
        JOIN categories c ON c.id = CAST(je.key AS INTEGER)
        GROUP BY 1, 2
        UNION ALL
        SELECT tt.tag_id, NULL, 'Not sorted yet', -SUM(a.amount_cents)
        FROM activity a
        JOIN transaction_tags tt ON tt.transaction_id = a.id
        WHERE a.categories = '{}'
        GROUP BY 1
        """
    ):
        found.setdefault(tag_id, []).append(
            {"category_id": category_id, "name": name, "total_cents": cents}
        )
    return found


def months_by_category(conn: sqlite3.Connection, tag_id: int) -> tuple[str, list[dict]]:
    """One tag's name, and its activity per month in each category it's filed
    under (rows filed nowhere under "Not sorted yet"): {name, amounts: {"YYYY-MM":
    cents}}, money out positive. Together they're the tag's months in summary()."""
    tag = conn.execute("SELECT name FROM tags WHERE id = ?", (tag_id,)).fetchone()
    if tag is None:
        raise TagNotFoundError(f"no tag with id {tag_id}")
    found: dict[int | None, dict] = {}
    for category_id, name, month, cents in conn.execute(
        """
        SELECT c.id, c.name, substr(a.purchased_on, 1, 7), -SUM(je.value)
        FROM activity a
        JOIN transaction_tags tt ON tt.transaction_id = a.id AND tt.tag_id = ?
        JOIN json_each(a.categories) je
        JOIN categories c ON c.id = CAST(je.key AS INTEGER)
        GROUP BY 1, 3
        UNION ALL
        SELECT NULL, 'Not sorted yet', substr(a.purchased_on, 1, 7), -SUM(a.amount_cents)
        FROM activity a
        JOIN transaction_tags tt ON tt.transaction_id = a.id AND tt.tag_id = ?
        WHERE a.categories = '{}'
        GROUP BY 3
        """,
        (tag_id, tag_id),
    ):
        part = found.setdefault(category_id, {"name": name, "amounts": {}})
        part["amounts"][month] = cents
    return tag[0], list(found.values())


def in_categories(conn: sqlite3.Connection, start: str, end: str) -> dict[int, list[dict]]:
    """The tags inside each category over the dates: only the part of each
    row filed there, signed like the bank's amounts. A row with two tags is
    in both, and one with none is in neither, so these needn't add up to the
    category."""
    found: dict[int, list[dict]] = {}
    for category_id, tag_id, name, cents in conn.execute(
        """
        SELECT CAST(je.key AS INTEGER), g.id, g.name, SUM(je.value)
        FROM activity a
        JOIN json_each(a.categories) je
        JOIN transaction_tags tt ON tt.transaction_id = a.id
        JOIN tags g ON g.id = tt.tag_id
        WHERE a.purchased_on >= ? AND a.purchased_on <= ?
        GROUP BY 1, 2
        """,
        (start, end),
    ):
        found.setdefault(category_id, []).append(
            {"tag_id": tag_id, "name": name, "total_cents": cents}
        )
    return found


def delete_tag(conn: sqlite3.Connection, tag_id: int) -> None:
    exists = conn.execute("SELECT 1 FROM tags WHERE id = ?", (tag_id,)).fetchone()
    if exists is None:
        raise TagNotFoundError(f"no tag with id {tag_id}")
    conn.execute("DELETE FROM transaction_tags WHERE tag_id = ?", (tag_id,))
    conn.execute("DELETE FROM tags WHERE id = ?", (tag_id,))
    conn.commit()
