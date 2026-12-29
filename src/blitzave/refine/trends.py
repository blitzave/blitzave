"""How a category or a tag moves from month to month, beside its own usual
pace. The first of the trend figures: plain averages for now.

Pure, and in two steps. monthly_trend() is the facts, in cents, for anything
that wants to reason about them. drawn() turns facts into heights from 0 to 1,
so a chart only has to draw what it's given.

Amounts are positive when money went out (for income, when it came in).
"""

from datetime import date

from blitzave.refine.savings import add_months, month_key

PACES = (3, 6, 12, 60)  # months averaged: three, six, a year, five years
CHART_MONTHS = 12
MOST_PARTS = 5  # a stack with more colors than this can't be read


def months_between(first: str, last: str) -> list[str]:
    """Every "YYYY-MM" from first to last, both included."""
    keys = []
    while first <= last:
        keys.append(first)
        first = add_months(first, 1)
    return keys


def first_whole_month(first_day: date) -> str:
    """The first month the data covers from its 1st."""
    key = month_key(first_day)
    return key if first_day.day == 1 else add_months(key, 1)


def usual_before(amounts: dict[str, int], month: str, count: int, since: str) -> int | None:
    """The average month over the `count` months before this one, so a month
    is never compared with itself, and a half-finished one is in no average.
    A month with nothing in it counts as zero. None when `since`, where the
    history starts, isn't far enough back: a shorter average would pass for
    the longer one."""
    if add_months(month, -count) < since:
        return None
    return round(sum(amounts.get(add_months(month, -n), 0) for n in range(1, count + 1)) / count)


def monthly_trend(amounts: dict[str, int], months: list[str], since: str, today: date) -> dict:
    """The facts: what each month came to, and for each pace, the usual month
    going into it."""
    this_month = month_key(today)
    return {
        "months": [
            {"month": m, "total_cents": amounts.get(m, 0), "so_far": m == this_month}
            for m in months
        ],
        "paces": [
            {
                "months": count,
                "usual": [usual_before(amounts, m, count, since) for m in months],
            }
            for count in PACES
        ],
    }


def stack_parts(parts: list[dict]) -> list[dict]:
    """The largest few parts, and the rest as one. parts: largest first, each
    with a name and its amounts by month."""
    top, rest = parts[:MOST_PARTS], parts[MOST_PARTS:]
    if len(rest) < 2:
        return parts
    together: dict[str, int] = {}
    for part in rest:
        for month, cents in part["amounts"].items():
            together[month] = together.get(month, 0) + cents
    return [*top, {"name": "Everything else", "amounts": together}]


def round_top(cents: int) -> int:
    """The top of the scale: the next 1, 2, 4, 6, 8 or 10 times a power of
    ten dollars, so half of it is a round number too."""
    step = 1000
    while step * 10 < cents:
        step *= 10
    return next(step * n for n in (1, 2, 4, 6, 8, 10) if step * n >= cents)


def drawn(facts: dict, budget_cents: int | None = None, parts: list[dict] | None = None) -> dict:
    """The facts with a height for everything, on one scale that holds all of
    it, so nothing shifts when a line is turned on or off. A month that came
    back as more refunds than spending sits on the floor; its figure is still
    below zero."""
    months = [m["month"] for m in facts["months"]]
    stacked = [
        [max(part["amounts"].get(m, 0), 0) for m in months] for part in parts or []
    ]
    top = round_top(max([
        budget_cents or 0,
        *(m["total_cents"] for m in facts["months"]),
        *(cents or 0 for pace in facts["paces"] for cents in pace["usual"]),
        *(sum(column) for column in zip(*stacked)),
    ]))

    def height(cents: int) -> float:
        return round(max(cents, 0) / top, 4)

    floor = [0] * len(months)
    bands = []
    for part, amounts in zip(parts or [], stacked):
        ceiling = [low + cents for low, cents in zip(floor, amounts)]
        bands.append({
            "name": part["name"],
            "months": [
                {"total_cents": part["amounts"].get(m, 0), "low": height(low), "high": height(high)}
                for m, low, high in zip(months, floor, ceiling)
            ],
        })
        floor = ceiling
    return {
        "months": [{**m, "height": height(m["total_cents"])} for m in facts["months"]],
        "scale": [{"cents": cents, "height": height(cents)} for cents in (0, top // 2, top)],
        "budget": None if budget_cents is None else {
            "monthly_cents": budget_cents, "height": height(budget_cents)},
        "paces": [
            {
                "months": pace["months"],
                "ready": pace["usual"][-1] is not None,
                "usual": [
                    None if cents is None else {"cents": cents, "height": height(cents)}
                    for cents in pace["usual"]
                ],
            }
            for pace in facts["paces"]
        ],
        "parts": bands,
    }
