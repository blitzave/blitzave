"""Which one thing Home says (P0.8). The rules are the design canvas's
"Home message templates" board: checked top to bottom, the first that matches
wins. A win shows before a heavy month, and a heavy month before anything that
looks like a reminder. This picks the rule and its facts; words/home.py says it.

Progress (25%, 50% and 75% of a goal) is a win too, so it follows "goal
reached" (100%), before the heavy month. Not on the canvas yet: a first pass
(2026-11-08), to refine.

A milestone (migration 013) counts as one goal here. Its child goals don't
count on their own, so the same money never makes two moments.

Pure: facts in, one card's facts out.
"""

from datetime import date, timedelta

from blitzave.refine.goals import fill, in_milestone

GETTING_STARTED_DAYS = 30   # less history than this: still getting to know you
REACHED_SHOWS_DAYS = 7      # a reached goal is news for a week
CLOSE_SHARE = 0.25          # within 25% of the amount: almost there
PROGRESS_MARKS = (25, 50, 75, 100)  # a moment each, in words (TODOS.md P0.7)


def _progress(saved_cents: int, amount_cents: int) -> int:
    """The highest progress mark a saved amount has passed: 0, 25, 50, 75 or 100."""
    return max((m for m in PROGRESS_MARKS if saved_cents * 100 >= amount_cents * m), default=0)


def _reached_on(series: list[tuple[str, int]], amount_cents: int, progress: int) -> str | None:
    """The day a saved series last climbed to `progress`: the first entry
    after the last one below it. None when it was already there in the
    first entry: that's not news."""
    reached_on = None
    for as_of, saved in series:
        if _progress(saved, amount_cents) < progress:
            reached_on = None
        elif reached_on is None:
            reached_on = as_of
    first_recorded = series[0][0] if series else None
    return reached_on if reached_on != first_recorded else None


def _milestone_series(milestone: dict, history: dict[str, list[tuple[str, int]]]
                      ) -> list[tuple[str, int]]:
    """What a milestone's accounts held together on each recorded day: each
    account at its latest balance by then (a child has its whole account)."""
    events = sorted(
        (as_of, account["account_id"], cents)
        for account in milestone["accounts"]
        for as_of, cents in history.get(account["account_id"], [])
    )
    latest: dict[str, int] = {}
    series: list[tuple[str, int]] = []
    for as_of, account_id, cents in events:
        latest[account_id] = max(cents, 0)
        if series and series[-1][0] == as_of:
            series.pop()
        series.append((as_of, sum(latest.values())))
    return series


def newly_reached(homes: list[dict], history: dict[str, list[tuple[str, int]]],
                  today: date, milestones: list[dict] = ()) -> list[dict]:
    """One-time goals and milestones that passed a progress mark (25%, 50%,
    75% or 100% of their amount) in the last week, each with the highest one
    it's at now and the day it got there, newest first.

    The day is read from the recorded balances: the first balance after the
    last one that was below the mark. A goal already past it in every
    recorded balance has no such day, so it isn't news. A dip is never news
    either: only reaching a mark is, so nothing is ever "lost".

    A goal that belongs to a milestone has no moments of its own: its
    milestone has them, so the same money is never news twice."""
    since = (today - timedelta(days=REACHED_SHOWS_DAYS)).isoformat()
    found = []
    for home in homes:
        balances = history.get(home["id"], [])
        for goal in home["goals"]:
            if goal["schedule"] != "once" or in_milestone(goal):
                continue
            series = [
                (as_of, next(g["saved_cents"] for g in fill(cents, home["goals"])[0]
                             if g["id"] == goal["id"]))
                for as_of, cents in balances
            ]
            found.append((goal, series))
    for milestone in milestones:
        if milestone["schedule"] == "once":
            found.append((milestone, _milestone_series(milestone, history)))

    reached = []
    for goal, series in found:
        progress = _progress(goal["saved_cents"], goal["budget_cents"])
        if progress == 0:
            continue
        reached_on = _reached_on(series, goal["budget_cents"], progress)
        if reached_on and reached_on >= since:
            reached.append({**goal, "progress": progress, "reached_on": reached_on})
    return sorted(reached, key=lambda g: g["reached_on"], reverse=True)


def pick(
    *,
    today: date,
    first_purchased_on: str | None,
    reached: list[dict],
    spending: dict,
    homes: list[dict],
    trajectories: dict[int, dict],
    pay_first: dict,
    synced: bool,
    milestones: list[dict] = (),
) -> dict:
    """The first rule that matches, with what its words need. milestones:
    the open ones, from refine.goals.milestones; their trajectories are in
    trajectories, by milestone id."""
    if first_purchased_on is None or (today - date.fromisoformat(first_purchased_on)).days < (
        GETTING_STARTED_DAYS
    ):
        return {"rule": "getting_started"}

    # A goal that's all there comes before one that's part way.
    done = [g for g in reached if g["progress"] == 100]
    if done:
        return {"rule": "goal_reached", "goal": done[0]}
    if reached:
        goal = reached[0]
        return {"rule": "progress", "goal": goal, "trajectory": trajectories.get(goal["id"])}

    if spending["heavier"]:
        return {"rule": "heavier_month", "spending": spending}

    goals = [g for home in homes for g in home["goals"] if not in_milestone(g)]
    close = [
        g for g in [*goals, *milestones]
        if g["state"] == "in_progress" and g["to_go_cents"] <= g["budget_cents"] * CLOSE_SHARE
    ]
    if close:
        goal = min(close, key=lambda g: g["to_go_cents"] / g["budget_cents"])
        return {"rule": "goal_close", "goal": goal, "trajectory": trajectories.get(goal["id"])}

    if pay_first["went_first"]:
        return {"rule": "saved_first", "pay_first": pay_first, "spending": spending}

    if (
        pay_first["in_cents"] == 0
        and pay_first["usual_in_cents"] > 0
        and pay_first["usual_day"] is not None
        and today.day > pay_first["usual_day"]
    ):
        return {"rule": "not_yet", "pay_first": pay_first, "today": today}

    goals_moving = any(t["rate_cents"] and t["rate_cents"] > 0 for t in trajectories.values())
    return {
        "rule": "steady",
        "has_goals": any(home["goals"] for home in homes) or bool(milestones),
        "goals_moving": goals_moving,
        "spending": spending,
        "synced": synced,
    }


def balances(accounts: list[dict]) -> dict:
    """Where the money stands, for the overview under Home's one answer:
    what's in checking and savings, and what's owed on cards. Goal accounts
    (asset_type "targeted") stay out of the cash: Savings counts them. An
    account with no balance yet adds nothing. A figure is None when there is
    no account of its kind, so Home leaves it out instead of showing $0.00.

    accounts: store.accounts.list_accounts rows. A card's balance is negative
    when you owe (SCHEMA.md), so owed is the sum turned positive."""
    cash = [a for a in accounts if a["account_type"] == "asset" and a["asset_type"] != "targeted"]
    cards = [a for a in accounts if a["account_type"] == "liability"]
    return {
        "cash_cents": sum(a["balance_cents"] or 0 for a in cash) if cash else None,
        "owed_cents": -sum(a["balance_cents"] or 0 for a in cards) if cards else None,
    }
