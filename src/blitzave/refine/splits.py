"""Splitting one transaction across categories, in whole cents (P0.12).

A split comes in as shares: {category_id: share}. A percentage is a share out
of 100, so 50/50 and 1:1 are the same split, and 1 share Groceries with 2
shares Travel is a third and two thirds. It's kept as cents, signed like the
transaction, and the parts always add up to it exactly. The maintainer's rule:

- Go from the largest share to the smallest. Equal shares go by category id,
  lowest first, so the same split always comes out the same.
- Each part but the last is its share of the amount, rounded to the cent,
  half up: $10.01 in half is $5.005, so $5.01.
- The last (smallest) part is what's left: the amount minus the others
  ($10.01 - $5.01 = $5.00).
- The one place that breaks is a tiny amount in many parts: 5 cents at
  30/30/30/10 rounds to 2 + 2 + 2, leaving -1 cent for the last. Then the
  larger parts are rounded down instead (1 + 1 + 1), which can never add up
  to more than the amount, so the last can't go below zero (it gets 2).

A part can be 0 cents (1 cent in half is 1 and 0). It stays in the split:
the category was chosen; it just holds nothing.

Pure, and whole numbers only: no floats, no Decimal.
"""

import math
from fractions import Fraction


def split_cents(amount_cents: int, shares: dict[int, int]) -> dict[int, int]:
    """amount_cents split by whole-number shares, by the rule above. The
    parts come back largest share first, signed like the amount."""
    if not shares:
        raise ValueError("a split needs at least one category")
    for share in shares.values():
        if isinstance(share, bool) or not isinstance(share, int) or share <= 0:
            raise ValueError(f"a share must be a whole number above zero, not {share!r}")
    sign = -1 if amount_cents < 0 else 1
    magnitude = abs(amount_cents)
    total = sum(shares.values())
    *larger, last = sorted(shares, key=lambda category_id: (-shares[category_id], category_id))
    cents = {c: _half_up(magnitude * shares[c], total) for c in larger}
    if sum(cents.values()) > magnitude:
        # The last part would go below zero: round the larger ones down.
        cents = {c: magnitude * shares[c] // total for c in larger}
    cents[last] = magnitude - sum(cents.values())
    return {c: sign * part for c, part in cents.items()}


def _half_up(numerator: int, denominator: int) -> int:
    """numerator / denominator to the nearest whole number, a half going up
    (numerator >= 0, denominator > 0)."""
    return (2 * numerator + denominator) // (2 * denominator)


def resplit(parts: dict[int, int], amount_cents: int) -> dict[int, int]:
    """The same split on a new amount, for a pending transaction whose amount
    the bank changed (a tip added, say). The old parts are the shares; a
    0-cent part stays at 0."""
    shares = {c: abs(part) for c, part in parts.items() if part != 0}
    if not shares:
        return parts  # no category to carry over
    return {**dict.fromkeys(parts, 0), **split_cents(amount_cents, shares)}


def whole_shares(values: dict[int, int | float]) -> dict[int, int]:
    """Shares as the API gets them (0.33 from the UI's whole percentages, 33,
    or 1 and 2) as whole numbers in exactly the same ratio.

    A number counts as the decimal it's written as: 0.35 is 35/100, never the
    float's binary value (0.34999999999999997...), which would round a half
    the wrong way. str() of a float is that shortest decimal."""
    exact = {}
    for category_id, value in values.items():
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or value <= 0
        ):
            raise ValueError(f"a share must be a number above zero, not {value!r}")
        exact[category_id] = Fraction(str(value))
    scale = math.lcm(*(f.denominator for f in exact.values()))
    return {category_id: int(f * scale) for category_id, f in exact.items()}


def percents(parts: dict[int, int]) -> dict[int, int]:
    """Each part of a split as a whole percentage, for the transaction
    editor: the same rule with the parts' cents as shares, so they add up to
    exactly 100 ($5.01 and $5.00 are 50 and 50). A 0-cent part is 0%."""
    shares = {c: abs(part) for c, part in parts.items() if part != 0}
    if not shares:
        return dict.fromkeys(parts, 0)
    whole = split_cents(100, shares)
    return {c: whole.get(c, 0) for c in parts}
