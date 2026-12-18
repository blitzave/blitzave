---
title: "Evenly spaced, steady amount"
description: "How BlitZave decides a charge repeats: a median gap with slack that grows with it, a steady amount in integer cents, one price change allowed, and a monthly total that was $34.28 short until review caught it."
tag: Engineering
date: 2026-12-18 12:00:00 -0600
published: false
---

<!-- EDIT: publish with "Charges that come back", once PRs #71 and #73 are merged and released. -->
<!-- EDIT: every number here is from refine/recurring.py on that branch and tests/test_recurring.py (32 tests). Demo figures are GET /api/recurring on the demo household. -->

The [Recurring page](../charges-that-come-back/) answers one question: which charges come back on their own? This is how BlitZave decides, in one file of pure Python (158 lines, docstrings included), and the one place it was wrong before it shipped.

## The rule, as I wrote it down

The first draft said *monthly*: the same merchant and the same amount, within three days of the same date each month. That's the usual picture of a subscription, and it misses things. A coffee subscription every 23 days isn't monthly. Neither is a meal plan every week.

So the rule became:

> **The same merchant, at least three charges, evenly spaced at any interval, at a steady amount. One price change is allowed.**

Every part of that needs a number. Here they are.

## What "the same merchant" means

Banks don't write a merchant's name the same way twice. `SQ *BLUE BOTTLE 123` and `SQ *BLUE BOTTLE 456` are the same café. BlitZave already had a key for this, from categorizing:

- lowercase everything,
- strip payment wallets off the front (`aplpay`, `sq *`, `tst*` and a few more, repeatedly, since they stack),
- split into words and drop every word with a digit in it.

So `NETFLIX 1234 COM` becomes `netflix com`, and `AplPay TST* LA LA` becomes `la la`. Charges are grouped by that key, exactly. A description with no words left, like `#1234 5678`, is skipped.

## Evenly spaced

Take the gaps between a merchant's charges, in days. The **usual gap** is their median, and every gap has to be close to it.

Why the median? One odd gap shouldn't set the rhythm. I learned that the honest way. While testing the code, we planted a break that used the *first* gap instead of the median, and every test still passed. So now there's a test with gaps of 26, 30, 34 and 30 days:

- From the median, 30 days, the slack is 4. Every gap fits, so it's a series.
- From the first gap, 26 days, the slack is 3, and 34 is 8 days off. That's not a series.

That's `test_the_usual_gap_is_the_median_not_the_first_gap`. With an even number of gaps there are two middle values, and BlitZave takes the upper one. It's always a gap that actually happened, so it stays in whole days.

**Close** means within 2 days or 15% of the usual gap, whichever is more:

<div class="table-scroll" markdown="1">

| Usual gap | Slack | Why it's there |
|---|---|---|
| 7 days | 2 days | a weekly plan that slips a day or two |
| 14 days | 2 days | every other Friday |
| 23 days | 3 days | the coffee subscription |
| 28 to 31 days | 4 days | a monthly bill: 30 days, 31 days, February |
| 91 days | 13 days | a quarterly charge |
| 365 days | 54 days | a yearly one |

</div>

The slack is in whole days, rounded down: `max(2, gap × 15 // 100)`. A bill charged on the last day of each month, August through November, has gaps of 30, 31 and 30 days. All of them land within 4 days of the median.

And the usual gap has to be **at least 7 days**. A latte at the same café every morning, same price, is evenly spaced and steady. It isn't a subscription (`test_a_daily_latte_is_not_a_subscription`).

## A steady amount

Every charge has to be within 5% of the merchant's median amount. That check is in integer cents, with no floats anywhere near money:

```python
abs(amount - median) * 100 <= 5 * median
```

$10.00, $10.40, $10.00 is steady: the median is $10.00 and $10.40 is 4% off. $10.00, $10.60, $10.00 isn't, at 6% (`test_five_percent_is_steady_and_six_is_not`).

That rule is what keeps groceries off the page. The test's weekly groceries are $84.20, $127.50, $63.10, $159.90 and $92.00: perfectly weekly, and nowhere near steady. The median is $92.00, and $159.90 is 74% above it.

## One price change

A strict "steady amount" rule drops a subscription the moment its price goes up. Then it comes back once the new price has held long enough. I didn't want that, because a price rise is the moment it matters most. So one change is allowed.

The charges, oldest first, may split into an older run and a newer run:

- the older run has **at least 2** charges, the newer at least 1,
- each run is steady on its own,
- and the two prices are more than 5% apart.

The series carries on at the newer price and reports where it came from. Demo's streaming service has five charges at $15.49 and three at $17.99. The split falls on October 11, and the page says "Went from $15.49 to $17.99 in October."

The guards matter as much as the rule:

<div class="table-scroll" markdown="1">

| Charges | A series? | Test |
|---|---|---|
| $15.49, $15.49, $15.49, $17.99 | yes, at $17.99, changed on the 4th charge | `test_a_price_rise_keeps_the_series_and_says_when` |
| $15.49, $15.49, $17.99, $17.99, $21.99 | no: two changes | `test_a_price_that_changes_twice_is_not_a_series` |
| $15.49, $22.00, $15.49, $15.49 | no: a one-off isn't a change | `test_a_one_off_is_not_read_as_a_price_change` |
| $15.49, $17.99, $17.99 | no: one charge isn't a price yet | `test_the_old_price_must_have_held_twice` |

</div>

## Active or stopped

A series is active until its next charge is overdue: the last charge, plus the usual gap, plus its slack. Demo's rent was last charged on December 3, every 31 days with 4 days' slack, so it counts as active through January 7. After that it moves down to "Stopped", quieter, with the date it was last charged.

## The bug: $34.28 a month, missing

The page's first line is a monthly figure: "About $1,888.98 a month in charges that repeat." The first version computed every series the same way:

```text
amount × 365.25 / 12 / usual gap
```

That's right for a weekly plan: $35 a week is $152.19 a month. For a monthly bill it's subtly wrong.

Demo's bills are charged on the same day each month, so their gaps are 30 and 31 days, with more 31s than 30s. For all six bills, the upper median is 31. Divide by 31 and every monthly bill counts as 30.4375 / 31 of itself, about 1.8% low. Rent, $1,650.00, counted as $1,620.06.

<div class="table-scroll" markdown="1">

| Demo's six monthly bills | Monthly figure |
|---|---|
| First version: each one × 30.4375 / 31 | $1,854.70 |
| Their plain sum | **$1,888.98** |

</div>

Review caught it, because the six numbers on the page didn't add up to the sentence above them. The fix: a usual gap of 28 to 31 days *is* a month, so it counts once. Every other rhythm keeps the formula, in integer arithmetic, rounded half up. Two tests pin it: `test_a_monthly_bill_counts_once_a_month_whatever_its_usual_gap` and `test_a_four_week_rhythm_is_not_monthly` (27 days is 27 days).

None of the tests the code was written with caught this. Each one checked a series on its own, with a 30-day gap, where the formula is off by less than 1.5%, and the expected values had been computed with the same formula. Checking against something that's true independently, the plain sum, is what caught it.

## Computed, never stored

There's no recurring table. The detector is a pure function: rows and today's date in, series out. It reads no database and no clock. The API hands it every posted debit that isn't half of a transfer or a refund, and runs it on each request.

That keeps two things simple. Nothing can go stale: relink a bank, recategorize a charge, and the next page load reflects it. And every rule above is tested with hand-made rows, without a database in sight.

## Honest limits

- **The whole merchant group has to fit.** One odd purchase from a subscription's merchant breaks the spacing or the amount, and the series isn't found (`test_a_one_off_under_the_same_name_hides_the_series`). A first month at an introductory price is the same thing: $1.00, then $17.99 every month, is never a series, because the old "price" held only once.
- **Yearly charges need three years** of history to have three charges. The page says how far back the data goes.
- **The same merchant on two cards is one group.** Two monthly charges interleaved break the spacing.
- **Card payments and paychecks** repeat at even rhythms with amounts that swing. This rule deliberately leaves them out. How to show them is still an open question for me.

The detector's test file holds 32 tests, covering the rules above, the API, and the merchant filter in [the next post](../every-charge-from-one-merchant/). The engine suite is 1,104 tests, all passing on the branch this ships from.
