"""The balance check's one line, on an account's own page (TODOS.md P0.11).
Plain words, never on Home and never a failure: a gap is said with its most
likely cause, a transaction that hasn't come through yet."""

from blitzave.api.money import format_cents


def reconciliation_line(name: str, result: dict) -> str:
    if result["status"] == "matches":
        return f"{name} matches what the bank reports."
    return (
        f"{name} is {format_cents(result['gap_cents'])} off from what the bank reports; "
        "some transactions may not have come through yet."
    )
