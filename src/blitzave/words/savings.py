"""A goal's pace line on the Savings page: when it gets there at the recent
pace, as a range, and what a month would take to make its date. No pace means
no date, said kindly, never "never". A date past a lifetime isn't given
either: just what's going in."""

from datetime import date

from blitzave.api.money import format_cents
from blitzave.words import month_name


def pace_line(goal: dict, trajectory: dict | None, today: date) -> str | None:
    if goal["state"] == "done" or trajectory is None:
        return None
    year = today.year
    rate, soonest = trajectory["rate_cents"], trajectory["eta_from"]
    if soonest is not None:
        when = _when(soonest, trajectory["eta_to"], year)
        line = f"At about {format_cents(rate)} a month, it gets there {when}."
    elif rate is not None and rate > 0:
        line = f"About {format_cents(rate)} a month is going in."
    else:
        # A milestone can have several accounts; every other goal has one.
        where = "these accounts" if len(goal.get("accounts", [])) > 1 else "this account"
        return (
            f"Nothing has come into {where} lately, so there's no date yet. "
            "Any amount gets it moving."
        )

    target = trajectory["target_month"]
    per_month = trajectory["per_month_for_target_cents"]
    if target and not trajectory["on_pace"] and per_month:
        line += f" About {format_cents(per_month)} a month gets it there by {month_name(target, year)}."
    months = trajectory["history_months"]
    if 0 < months < 3:
        line += f" That's from {months} month{'s' if months > 1 else ''} of history so far."
    return line


def _when(soonest: str, latest: str | None, year: int) -> str:
    """The range as words: "around May–June 2027". No latest: the slower pace
    gives no date, so "maybe later"."""
    if latest is None:
        return f"around {month_name(soonest, year)}, maybe later"
    if soonest == latest:
        return f"around {month_name(soonest, year)}"
    start, end = month_name(soonest, year), month_name(latest, year)
    # "May–June 2027" rather than "May 2027–June 2027".
    if soonest[:4] == latest[:4] and soonest[:4] != str(year):
        start = start.split(" ")[0]
    return f"around {start}–{end}"
