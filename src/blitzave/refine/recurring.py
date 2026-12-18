"""Charges that repeat: subscriptions, delivery plans, fixed bills. Card
payments repeat too, but their amounts swing, so they aren't found here (later).

Pure: the store hands over debits as plain rows and `today` comes in as an
argument, so nothing here reads a database or the clock. Every number is
computed from the user's own charges (CLAUDE.md: no invented numbers).

A merchant is a series when all its charges are evenly spaced and about the
same amount. Weekly groceries don't count, because the amount swings.

Limit: the WHOLE group under one merchant key has to fit. A subscription
merchant that also has an odd one-off purchase under the same key is not
flagged, since the one-off breaks the spacing or the amount.
"""

from calendar import monthrange
from datetime import date, timedelta
from itertools import pairwise

from blitzave.refine.categorize import match_key

# Maintainer's rules, decided 2026-12-18 (TODOS.md P1.3).
MIN_CHARGES = 3  # fewer than this is not a pattern
MIN_EVERY_DAYS = 7  # a daily latte is not a subscription
GAP_SLACK_DAYS = 2  # a gap may be off the usual by this many days...
GAP_SLACK_PERCENT = 15  # ...or this percent of the usual gap, whichever is more
AMOUNT_SLACK_PERCENT = 5  # a charge may be off its usual amount by this percent
MONTHLY_DAYS = range(28, 32)  # a monthly bill's gap drifts with the month's length


def is_monthly(every_days: int) -> bool:
    """A gap of 28 to 31 days is a bill charged once a month."""
    return every_days in MONTHLY_DAYS


def next_on(last: date, every_days: int) -> date:
    """When the next charge is expected. A monthly bill comes on the same day
    next month (the 31st becomes a shorter month's last day); any other rhythm
    comes its usual gap after the last charge."""
    if not is_monthly(every_days):
        return last + timedelta(days=every_days)
    year, month = (last.year + 1, 1) if last.month == 12 else (last.year, last.month + 1)
    return date(year, month, min(last.day, monthrange(year, month)[1]))


def _median(values: list[int]) -> int:
    """The middle value (the upper one when there are two). Always one of the
    values, so it stays whole days or whole cents."""
    return sorted(values)[len(values) // 2]


def _gap_slack(every_days: int) -> int:
    """Whole days a gap may be off the usual: 2, or 15% of it when that's more."""
    return max(GAP_SLACK_DAYS, every_days * GAP_SLACK_PERCENT // 100)


def _steady(amounts: list[int]) -> bool:
    """Every amount within 5% of the middle one. Integers only: no floats for
    money."""
    middle = _median(amounts)
    return all(abs(a - middle) * 100 <= AMOUNT_SLACK_PERCENT * middle for a in amounts)


def _evenly_spaced(dates: list[date]) -> int | None:
    """The usual gap in days if every gap is close to it and it's long enough
    to count, else None."""
    gaps = [(later - earlier).days for earlier, later in pairwise(dates)]
    usual = _median(gaps)
    if usual < MIN_EVERY_DAYS:
        return None
    if any(abs(gap - usual) > _gap_slack(usual) for gap in gaps):
        return None
    return usual


def _price_change(amounts: list[int]) -> tuple | None:
    """How the amounts fit a series:
      (None, None)      one steady price
      (i, (old, new))   an older run [:i] and a newer run [i:], each steady, the
                        older at least 2 charges, the two prices more than 5% apart
      None              not a series (a one-off, or more than one change).
    """
    if _steady(amounts):
        return None, None
    for i in range(2, len(amounts)):
        older, newer = amounts[:i], amounts[i:]
        if not (_steady(older) and _steady(newer)):
            continue
        old, new = _median(older), _median(newer)
        if abs(new - old) * 100 > AMOUNT_SLACK_PERCENT * old:
            return i, (old, new)
    return None


def _series_of(group: list[dict], today: date) -> dict | None:
    """One merchant's charges (oldest first) as a series, or None. The series
    lists them again as `charges`, newest first."""
    if len(group) < MIN_CHARGES:
        return None
    dates = [date.fromisoformat(r["purchased_on"]) for r in group]
    every_days = _evenly_spaced(dates)
    if every_days is None:
        return None
    amounts = [-r["amount_cents"] for r in group]
    fit = _price_change(amounts)
    if fit is None:
        return None
    start, prices = fit
    change = None
    if start is None:
        amount = _median(amounts)
    else:
        old, amount = prices
        change = {"from_cents": old, "to_cents": amount, "on": dates[start].isoformat()}
    last = group[-1]
    # Active until the next charge is later than the usual gap plus its slack.
    active = today <= dates[-1] + timedelta(days=every_days + _gap_slack(every_days))
    return {
        # The latest charge's wording: banks tidy names over time.
        "merchant": last.get("merchant_name") or last["description"],
        "every_days": every_days,
        "amount_cents": amount,
        "price_change": change,
        "first_on": dates[0].isoformat(),
        "last_on": dates[-1].isoformat(),
        "active": active,
        # None once lapsed. While a charge is late but within its slack, this
        # date has passed: it says when the charge was due.
        "next_on": next_on(dates[-1], every_days).isoformat() if active else None,
        # Every charge in the series, newest first, as positive cents.
        "charges": [
            {
                "id": r["external_id"],
                "purchased_on": r["purchased_on"],
                "amount_cents": -r["amount_cents"],
            }
            for r in reversed(group)
        ],
    }


def find_series(rows: list[dict], today: date) -> list[dict]:
    """Every series among the debits. rows: purchased_on (ISO date),
    amount_cents (negative), description, external_id, optionally
    merchant_name. Active first, then the largest amount first. Each series
    carries its `charges` (id, purchased_on, amount_cents), newest first."""
    groups: dict[str, list[dict]] = {}
    for row in rows:
        key = match_key(row["description"])
        if key:
            groups.setdefault(key, []).append(row)
    found = []
    for group in groups.values():
        group.sort(key=lambda r: (r["purchased_on"], r["external_id"]))
        series = _series_of(group, today)
        if series is not None:
            found.append(series)
    found.sort(key=lambda s: (not s["active"], -s["amount_cents"], s["merchant"].lower()))
    return found


def monthly_cents(series: list[dict]) -> int:
    """About what the active series cost in a month. A monthly bill counts
    once. Any other rhythm is amount * 365.25 / 12 / every_days a month,
    rounded half up to whole cents with integer arithmetic. Then added."""
    total = 0
    for s in series:
        if not s["active"]:
            continue
        if is_monthly(s["every_days"]):
            # Dividing by its usual 30 or 31 days would count it a little
            # under or over once a month.
            total += s["amount_cents"]
        else:
            # amount * (365.25 / 12) / every_days, kept in whole numbers:
            numerator = s["amount_cents"] * 36525  # 365.25 days, times 100
            denominator = 1200 * s["every_days"]  # 12 months, times 100
            # Adding half the denominator before dividing rounds half up.
            total += (2 * numerator + denominator) // (2 * denominator)
    return total
