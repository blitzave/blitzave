"""What each goal, category and tag adds up to, and how long its bar is.

Pure: the store hands over each one's money per month ("YYYY-MM" to cents),
already signed so that money set aside, spent or received is positive. A
refund makes a month smaller, and can take it below zero.
"""

from blitzave.refine.savings import is_interest


def set_aside_by_account(rows: list[dict], end: str) -> dict[str, dict[str, int]]:
    """Money that went into each goal account, per month, up to `end`: the
    same deposits monthly_flows() counts, so a month here adds up to Home's
    "set aside". rows: store.transactions.goal_account_rows()."""
    accounts: dict[str, dict[str, int]] = {}
    for row in rows:
        if row["amount_cents"] <= 0 or row["purchased_on"] > end or is_interest(row["description"]):
            continue
        months = accounts.setdefault(row["account_id"], {})
        month = row["purchased_on"][:7]
        months[month] = months.get(month, 0) + row["amount_cents"]
    return accounts


def total_row(name: str, months: dict[str, int], **link) -> dict:
    """One row. link says which transactions are behind it: category_id,
    account_id or tag_id, or nothing for money filed nowhere yet."""
    return {
        "name": name,
        **link,
        "total_cents": sum(months.values()),
        "months": [{"month": m, "total_cents": months[m]} for m in sorted(months, reverse=True)],
    }


def largest_first(parts: list[dict]) -> list[dict]:
    """What a total is made of: a tag's categories, or a category's tags.
    One that came to nothing (bought and fully returned) isn't listed."""
    return sorted(
        (p for p in parts if p["total_cents"]),
        key=lambda p: (-p["total_cents"], p["name"].lower()),
    )


def with_bars(rows: list[dict]) -> list[dict]:
    """Largest first. bar (0 to 1) is each total beside the largest one in
    the list, so every bar in it can be compared. A row that came back as more
    refunds than spending has no bar, and one with no money at all isn't
    listed."""
    rows = sorted(
        (r for r in rows if any(m["total_cents"] for m in r["months"])),
        key=lambda r: (-r["total_cents"], r["name"].lower()),
    )
    longest = max((r["total_cents"] for r in rows), default=0)
    return [
        {**r, "bar": round(max(r["total_cents"], 0) / longest, 3) if longest > 0 else 0.0}
        for r in rows
    ]
