"""The fixed words on the Recurring page."""

from blitzave.refine.recurring import is_monthly


def every_words(days: int) -> str:
    """How often a charge comes, in a few words. Only the usual rhythms get a
    name; anything else says its days, so the words are always true."""
    if days == 7:
        return "every week"
    if days == 14:
        return "every 2 weeks"
    if is_monthly(days):
        return "every month"
    return f"every {days} days"
