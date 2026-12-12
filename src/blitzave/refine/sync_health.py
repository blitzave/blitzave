"""Sync health (TODOS.md P0.10): which accounts didn't update on the last
sync, and since when. Pure: facts in, facts out; words/sync.py says it.

An account didn't update when SimpleFIN left it out of its answer, or when
one of SimpleFIN's messages names its bank. Those messages are plain strings
(protocol v1's `errors`), so naming is the only tie to an account; a message
that names none of them is kept as a note about the connection."""

import re
from datetime import date


def label(account: dict) -> str:
    """What the line calls an account: its bank, or SimpleFIN's name for it
    when the bank isn't known. Never the user's own name: SimpleFIN's messages
    don't know it, and SimpleFIN is where the account gets reconnected."""
    for institution in (account["bank_name"], account["issuer_name"]):
        if institution and institution != "Unknown":
            return institution
    return account["simplefin_name"]


def names(message: str, name: str | None) -> bool:
    """Whether a message names this, as whole words, ignoring case: "Ally"
    is in "Ally needs you to sign in", not in "totally"."""
    if not name:
        return False
    return re.search(rf"(?<!\w){re.escape(name)}(?!\w)", message, re.IGNORECASE) is not None


def after_sync(
    accounts: list[dict],
    previous: dict[str, dict],
    returned: set[str],
    messages: list[str],
    today: date,
) -> tuple[dict[str, dict], list[str]]:
    """Each stored account's sync state after this sync, by public id, and
    the messages that named none of them. An account that came back with no
    message naming it updated today; any other keeps its last good day."""
    states = {}
    named = set()
    for account in accounts:
        message = next((m for m in messages if names(m, label(account))), None)
        if message is not None:
            named.add(message)
        if account["id"] not in returned:
            problem = "missing"
        elif message is not None:
            problem = "bank_error"
        else:
            problem = None
        states[account["id"]] = {
            "ok_on": today.isoformat() if problem is None
            else previous.get(account["id"], {}).get("ok_on"),
            "problem": problem,
        }
    return states, [m for m in messages if m not in named]


def quiet(accounts: list[dict], states: dict[str, dict]) -> dict | None:
    """The accounts that didn't update, as one line's facts: their banks,
    once each, and the latest day any of them last updated, so "since then"
    is true of every one. None when every account updated."""
    stale = [a for a in accounts if states.get(a["id"], {}).get("problem")]
    if not stale:
        return None
    labels = []
    for account in stale:
        if label(account) not in labels:
            labels.append(label(account))
    days = [states[a["id"]]["ok_on"] for a in stale if states[a["id"]].get("ok_on")]
    return {"names": labels, "ok_on": max(days) if days else None}
