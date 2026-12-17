"""The Savings arc's facts (P0.4–P0.6): how much was set aside, whether it
went first, and when each goal gets there. Facts, never sentences; the
words live in words/.

Maintainer calls (2026-11-08):
- Set aside means money into goal accounts (asset_type 'targeted') minus money
  out. Savings accounts are a buffer for this month's bills, so they don't
  count. Interest doesn't either: it isn't something the user did.
- "Went first" stays flexible. Both facts are reported, and WENT_FIRST_RULE
  picks which one decides.
- A goal's arrival is a range: one end at the last 3 complete months' pace,
  the other at the last 6. A bad month moves one end a little, never the
  whole range.

Pure: rows in, facts out. Every amount is integer cents.
"""

from calendar import monthrange
from datetime import date
from math import ceil
from statistics import median

from blitzave.refine.goals import in_milestone

# Credits with these words in the description are interest, not saving.
INTEREST_WORDS = ("interest", "dividend")

# "before_half_spending": half of the month's set-aside money had moved
#     before half of the month's spending had happened.
# "by_day": something moved into a goal account by WENT_FIRST_BY_DAY.
WENT_FIRST_RULE = "before_half_spending"
WENT_FIRST_BY_DAY = 7

# A month's spending this far above the usual pace for the same day reads as
# a heavier start (Home rule 3).
HEAVIER_RATIO = 1.25


def month_key(day: date) -> str:
    return f"{day.year:04d}-{day.month:02d}"


def add_months(key: str, months: int) -> str:
    year, month = int(key[:4]), int(key[5:])
    index = year * 12 + month - 1 + months
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


def complete_months(today: date, first_day: date | None, count: int) -> list[str]:
    """The last `count` whole months before this one, oldest first, never
    reaching back before the data starts."""
    if first_day is None:
        return []
    keys = []
    key = add_months(month_key(today), -1)
    while len(keys) < count and key >= month_key(first_day):
        keys.append(key)
        key = add_months(key, -1)
    return list(reversed(keys))


def is_interest(description: str) -> bool:
    text = description.lower()
    return any(word in text for word in INTEREST_WORDS)


# --- P0.4 savings flow ---------------------------------------------------------


def monthly_flows(rows: list[dict]) -> dict[str, dict]:
    """Money in and out of goal accounts, per month.

    rows: transactions in goal accounts, each with account_id, purchased_on,
    amount_cents and description. Per "YYYY-MM": in_cents (credits that
    aren't interest), out_cents (debits, as a positive number), net_cents,
    by_account (each account's net) and deposits (date, cents) in order."""
    flows: dict[str, dict] = {}
    for row in sorted(rows, key=lambda r: r["purchased_on"]):
        month = flows.setdefault(
            row["purchased_on"][:7],
            {"in_cents": 0, "out_cents": 0, "net_cents": 0, "by_account": {}, "deposits": []},
        )
        amount = row["amount_cents"]
        if amount > 0 and is_interest(row["description"]):
            continue
        if amount > 0:
            month["in_cents"] += amount
            month["deposits"].append((row["purchased_on"], amount))
        else:
            month["out_cents"] -= amount
        month["net_cents"] += amount
        month["by_account"][row["account_id"]] = (
            month["by_account"].get(row["account_id"], 0) + amount
        )
    return flows


def _empty_month() -> dict:
    return {"in_cents": 0, "out_cents": 0, "net_cents": 0, "by_account": {}, "deposits": []}


# --- P0.5 pay yourself first ----------------------------------------------------


def _ordinal_day(iso: str) -> int:
    return int(iso[8:10])


def pay_yourself_first(
    flows: dict[str, dict],
    spending: list[dict],
    today: date,
    first_day: date | None,
    rule: str = WENT_FIRST_RULE,
) -> dict:
    """This month's facts, and what's usual.

    spending: debits that count as spending (purchased_on, amount_cents as a
    positive number), this month and the months before it."""
    key = month_key(today)
    month = flows.get(key, _empty_month())
    deposits = month["deposits"]
    in_cents = month["in_cents"]

    first_in_on = deposits[0][0] if deposits else None
    half_in_on = None
    running = 0
    for purchased_on, cents in deposits:
        running += cents
        if running * 2 >= in_cents:
            half_in_on = purchased_on
            break

    this_month = [s for s in spending if s["purchased_on"][:7] == key]
    spent = sum(s["amount_cents"] for s in this_month)
    spent_before = (
        sum(s["amount_cents"] for s in this_month if s["purchased_on"] < half_in_on)
        if half_in_on
        else spent
    )
    share_before = spent_before / spent if spent else 0.0

    if rule == "by_day":
        went_first = first_in_on is not None and _ordinal_day(first_in_on) <= WENT_FIRST_BY_DAY
    else:
        went_first = in_cents > 0 and share_before < 0.5

    past = complete_months(today, first_day, 3)
    past_in = [flows.get(k, _empty_month())["in_cents"] for k in past]
    first_days = [
        _ordinal_day(flows[k]["deposits"][0][0]) for k in past if flows.get(k, {}).get("deposits")
    ]
    return {
        "month": key,
        "in_cents": in_cents,
        "out_cents": month["out_cents"],
        "net_cents": month["net_cents"],
        "first_in_on": first_in_on,
        "half_in_on": half_in_on,
        "single_day": len({d for d, _ in deposits}) == 1,
        "spent_cents": spent,
        "spending_share_before_half": round(share_before, 3),
        "went_first": went_first,
        "rule": rule,
        "usual_in_cents": round(sum(past_in) / len(past_in)) if past_in else 0,
        "usual_day": round(median(first_days)) if first_days else None,
    }


def spending_pace(spending: list[dict], today: date, first_day: date | None) -> dict:
    """This month's spending so far against the usual for the same point in
    the month: the average of the last 3 whole months up to the same day."""
    key = month_key(today)
    this_month = [s for s in spending if s["purchased_on"][:7] == key]
    so_far = sum(s["amount_cents"] for s in this_month)
    past = complete_months(today, first_day, 3)
    usual_parts = []
    for k in past:
        year, month = int(k[:4]), int(k[5:])
        cutoff = f"{k}-{min(today.day, monthrange(year, month)[1]):02d}"
        usual_parts.append(
            sum(s["amount_cents"] for s in spending if s["purchased_on"][:7] == k
                and s["purchased_on"] <= cutoff)
        )
    usual = round(sum(usual_parts) / len(usual_parts)) if usual_parts else 0
    largest = max(this_month, key=lambda s: s["amount_cents"], default=None)
    return {
        "spent_cents": so_far,
        "usual_to_date_cents": usual,
        "heavier": usual > 0 and so_far > usual * HEAVIER_RATIO,
        "lighter": usual > 0 and so_far < usual * (2 - HEAVIER_RATIO),
        "largest": largest,
        # "Most of it is one charge": the biggest charge covers at least half
        # of what's above usual.
        "one_charge_explains_it": bool(
            largest and usual and largest["amount_cents"] * 2 >= so_far - usual
        ),
    }


def daily_spending(spending: list[dict], today: date, first_day: date | None) -> list[dict]:
    """What went out on each day of this month, up to today, for Home's ring.

    height (0 to 1) is how long the day's bar is drawn. It's full at twice an
    average day's spending over the last 3 whole months (or this month's, when
    there's no whole month yet) and stops there, so rent or one big purchase
    never towers over the rest. The square root keeps small days visible: a
    day with a quarter of the money gets half the bar."""
    key = month_key(today)
    by_day: dict[str, int] = {}
    for s in spending:
        by_day[s["purchased_on"]] = by_day.get(s["purchased_on"], 0) + s["amount_cents"]
    past = complete_months(today, first_day, 3)
    if past:
        days = sum(monthrange(int(k[:4]), int(k[5:]))[1] for k in past)
        total = sum(cents for day, cents in by_day.items() if day[:7] in past)
    else:
        days = today.day
        total = sum(cents for day, cents in by_day.items() if day[:7] == key)
    full = 2 * total / days
    entries = []
    for day in range(1, today.day + 1):
        cents = by_day.get(f"{key}-{day:02d}", 0)
        height = min(1.0, (cents / full) ** 0.5) if full else 0.0
        entries.append({"day": day, "spent_cents": cents, "height": round(height, 3)})
    return entries


# --- P0.6 goal trajectory -------------------------------------------------------


def account_pace(flows: dict[str, dict], account_id: str, today: date,
                 first_day: date | None) -> dict:
    """An account's average net per month over the last 3 and last 6 whole
    months (fewer if the data is younger)."""
    def average(keys: list[str]) -> int | None:
        if not keys:
            return None
        nets = [flows.get(k, _empty_month())["by_account"].get(account_id, 0) for k in keys]
        return round(sum(nets) / len(nets))

    three = complete_months(today, first_day, 3)
    six = complete_months(today, first_day, 6)
    return {"avg3_cents": average(three), "avg6_cents": average(six), "months": len(six)}


# Past this a date is arithmetic, not news: $900 a month toward a $1,200,000
# retirement lands in 2129. So it gets no date.
FARTHEST_ARRIVAL_MONTHS = 50 * 12


def _arrival(need: int, rate: int | None, now: str) -> str | None:
    """The month a goal needing `need` more arrives at `rate` a month. None
    when there's no date to give: nothing is coming in at that pace, or it's
    more than FARTHEST_ARRIVAL_MONTHS away."""
    if need <= 0:
        return now
    if rate is None or rate <= 0:
        return None
    months = ceil(need / rate)
    return add_months(now, months) if months <= FARTHEST_ARRIVAL_MONTHS else None


def _trajectory(need: int, pace: dict, target_on: str | None, today: date) -> dict:
    """When `need` more cents arrive at the pace given, as a range, and what
    a month would take to make the target date."""
    avg3, avg6 = pace["avg3_cents"], pace["avg6_cents"]
    paces = [p for p in (avg3, avg6) if p is not None]
    fast = max(paces) if paces else None
    slow = min(paces) if paces else None
    now = month_key(today)

    target_month = target_on[:7] if target_on else None
    soonest, latest = _arrival(need, fast, now), _arrival(need, slow, now)
    months_left = (
        (int(target_month[:4]) * 12 + int(target_month[5:]))
        - (today.year * 12 + today.month)
        if target_month
        else 0
    )
    return {
        "need_cents": max(need, 0),
        # What a month would take to make the target date, when there is one.
        "per_month_for_target_cents": (
            ceil(need / months_left) if need > 0 and months_left > 0 else None
        ),
        # The pace to quote: the last 3 months', or the last 6 when nothing came
        # in during those 3 (the date then comes from the 6).
        "rate_cents": avg3 if avg3 is not None and avg3 > 0 else avg6,
        "eta_from": soonest,
        "eta_to": latest,
        "history_months": pace["months"],
        "target_month": target_month,
        # On pace: even the slower end lands by the target month.
        "on_pace": bool(target_month and latest and latest <= target_month),
    }


def goal_trajectories(home: dict, pace: dict, today: date) -> dict[int, dict]:
    """When each of an account's active goals gets there, by goal id.

    home: one account from refine.goals.savings_by_account. A shared
    account's money fills its goals top first, so a goal arrives once the
    balance covers it and every goal above it. A goal that belongs to a
    milestone has none of its own: its milestone's is the one that counts
    (milestone_trajectories)."""
    balance = max(home["balance_cents"] or 0, 0)
    facts = {}
    covered = 0
    for goal in home["goals"]:
        if in_milestone(goal):
            continue
        if goal["goal_level"] == "critical":
            need = goal["budget_cents"] - balance
        else:
            covered += goal["budget_cents"]
            need = covered - balance
        facts[goal["id"]] = _trajectory(need, pace, goal.get("target_on"), today)
    return facts


def milestone_trajectories(milestones: list[dict], paces: dict[str, dict],
                           today: date) -> dict[int, dict]:
    """When each milestone gets there, by milestone id: what it still needs,
    at the pace of all its accounts together.

    paces: account_pace for each account, by account id. An account with no
    pace yet adds nothing to the sum; with none at all, there's no date."""
    facts = {}
    for milestone in milestones:
        own = [paces[a["account_id"]] for a in milestone["accounts"] if a["account_id"] in paces]
        avg3 = [p["avg3_cents"] for p in own if p["avg3_cents"] is not None]
        avg6 = [p["avg6_cents"] for p in own if p["avg6_cents"] is not None]
        pace = {
            "avg3_cents": sum(avg3) if avg3 else None,
            "avg6_cents": sum(avg6) if avg6 else None,
            "months": max((p["months"] for p in own), default=0),
        }
        need = milestone["budget_cents"] - milestone["saved_cents"]
        facts[milestone["id"]] = _trajectory(need, pace, milestone.get("target_on"), today)
    return facts
