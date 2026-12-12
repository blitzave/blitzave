"""Does an account's balance add up? (TODOS.md P0.11.)

The bank's balance and its transactions come in the same SimpleFIN answer, so
a balance already holds every row BlitZave had when it came in. A check
starts at one recorded balance (store/ingest.start_reconciling, at the first
sync that brings one) and never moves. From then on:

    latest balance == starting balance + every row that arrived since

in integer cents, with no tolerance. A missing row, a row counted twice, or a
row with its sign flipped leaves a gap. A row that comes through late closes
its own gap at the sync that brings it, because the start never moves.

One exception: a row dated more than LATE_DAYS before the start that arrives
later is an old month filled in (POST /api/sync/month). That history was
already in the starting balance, so it doesn't count.

Not by date: a balance is a moment and a row is only a day, so "rows posted
since the last balance" can't tell whether a row posted later on the
balance's own day, or one the bank dated earlier and sent late, is in it.
"""

from datetime import date, timedelta

# Banks post up to about a week late: the same week every sync fetches again
# (jobs.WATERMARK_OVERLAP_DAYS).
LATE_DAYS = 7


def reconcile(start: dict, latest: dict, arrived: list[dict]) -> dict:
    """start and latest: {"as_of": ISO date, "balance_cents": int}, the
    balance the check started at and the latest recorded one. arrived: every
    row of the account that came in after the start, each {"bank_posted_on",
    "amount_cents"}. Facts only; words/reconcile.py says them."""
    filled_in = (date.fromisoformat(start["as_of"]) - timedelta(days=LATE_DAYS)).isoformat()
    moved = sum(row["amount_cents"] for row in arrived if row["bank_posted_on"] >= filled_in)
    expected = start["balance_cents"] + moved
    gap = abs(latest["balance_cents"] - expected)
    return {
        "status": "matches" if gap == 0 else "off",
        "since": start["as_of"],  # the day the check started
        "as_of": latest["as_of"],  # the bank's balance being checked
        "reported_cents": latest["balance_cents"],
        "expected_cents": expected,  # what BlitZave's rows add up to
        "gap_cents": gap,  # size of the difference, >= 0
    }
