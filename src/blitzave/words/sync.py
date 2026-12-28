"""The one calm line when a bank hasn't updated (TODOS.md P0.10). It says
what's true and the one thing that usually helps. Never an alarm: no
"error", no "failed", no exclamation marks."""

from datetime import date

from blitzave.words import MONTHS

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def since(ok_on: str, today: date) -> str:
    """When an account last updated, as the line says it: "earlier today",
    "yesterday", a weekday within the week, then a date ("November 19", or
    "December 30, 2025" in another year). Seven days back is a date, not a
    weekday: on a Thursday, "since Thursday" would mean this morning."""
    day = date.fromisoformat(ok_on)
    days = (today - day).days
    if days <= 0:
        return "earlier today"
    if days == 1:
        return "yesterday"
    if days < 7:
        return WEEKDAYS[day.weekday()]
    name = f"{MONTHS[day.month - 1]} {day.day}"
    return name if day.year == today.year else f"{name}, {day.year}"


def _join(names: list[str]) -> str:
    if len(names) == 1:
        return names[0]
    return f"{', '.join(names[:-1])} and {names[-1]}"


def quiet_line(names: list[str], ok_on: str | None, today: date) -> str:
    """"Chase hasn't updated since Tuesday. Reconnecting it at SimpleFIN
    usually fixes this." One bank or several; no good day yet reads "isn't
    updating right now"."""
    one = len(names) == 1
    fix = f"Reconnecting {'it' if one else 'them'} at SimpleFIN usually fixes this."
    if ok_on is None:
        return f"{_join(names)} {'isn' if one else 'aren'}'t updating right now. {fix}"
    return f"{_join(names)} {'has' if one else 'have'}n't updated since {since(ok_on, today)}. {fix}"


def note_line(message: str) -> str:
    """SimpleFIN's own words, already cleaned at the source, in quotes."""
    return f"SimpleFIN left a note on the last sync: “{message}”"


# The connection itself (jobs.CONNECTION_PROBLEM). A token that's gone and one
# SimpleFIN revoked read the same: the fix is the same, a new token.
NOT_LINKED = "BlitZave isn't linked to SimpleFIN right now"
PAYMENT = "SimpleFIN is waiting on a payment"
STILL_HERE = "Everything you had is still here."


def connection_reason(problem: str | None) -> str | None:
    """Why a sync the user asked for didn't run, short enough for the pill."""
    if problem is None:
        return None
    return PAYMENT if problem == "payment" else NOT_LINKED


def connection_line(problem: str) -> str:
    """Home's line: what's true, and that nothing was lost."""
    if problem == "payment":
        return f"{PAYMENT}, so nothing new is coming in. {STILL_HERE}"
    return f"{NOT_LINKED}. {STILL_HERE}"
