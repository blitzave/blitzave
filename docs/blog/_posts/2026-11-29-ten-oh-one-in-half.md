---
title: "Ten-oh-one in half"
description: "Split a $10.01 dinner in half in BlitZave and the totals counted $10.02. The bug was in the query, not the data, so the fix is a rule for where each cent goes, and a database that refuses anything that doesn't follow it."
tag: Engineering
date: 2026-11-29 12:00:00 -0600
published: false
---

<!-- EDIT: publish after p0.12-splits-in-cents merges to main. -->
<!-- EDIT: the screenshots are the demo household with one purchase (APLPAY HARBOR COFFEE CO, -$46.19) split 50/50 between Dining out and Gifts in a throwaway database. The demo ships with no split, and its cents (-$23.10 and -$23.09) come from the API's `splits` field for that row, not from anything on screen. -->

You can split one transaction across categories in BlitZave: a dinner, say, half Dining and half Splitwise. I found that if you split a $10.01 dinner in half, the totals counted $10.02.

A cent is nothing, until the question is whether you can trust the numbers. My bar for calling the MVP done is a week of my own accounts "without a data error." A cent that appears out of nowhere is a data error.

## Where the cent came from

A split was stored as fractions: `{"3": 0.5, "7": 0.5}`. A category's total for the month was this, per category:

```sql
CAST(ROUND(SUM(amount_cents * fraction)) AS INTEGER)
```

The $10.01 dinner is 1001 cents. Half of 1001 is 500.5, and SQLite's `ROUND` takes 500.5 to 501. It does that for both categories. So Splitwise got $5.01, Dining got $5.01, and $10.01 counted as $10.02.

The data was fine. The rows held a purchase and two fractions. **The drift was a property of the query**: it rounded each category's *total*, so nothing ever checked that the pieces added back up to the purchase.

It's also worse than one wrong cent. Two such dinners, 50/50, give each category 500.5 + 500.5 = 1001 exactly, so they count $20.02, with no error showing at all. One dinner was off by a cent and two weren't. A week's totals and a month's could disagree with each other. And 33/33/34 of $10.01 went the other way and lost a cent: 330 + 330 + 340 = 1000.

<div class="table-scroll" markdown="1">

| One $10.01 purchase | What the old query counted | What it should be |
|---|---|---|
| Half and half | $5.01 + $5.01 = **$10.02** | $5.01 + $5.00 |
| 33 / 33 / 34 | $3.30 + $3.30 + $3.40 = **$10.00** | $3.40 + $3.30 + $3.31 |
| Two of them, half and half | $10.01 + $10.01 = $20.02, **right by accident** | $20.02 |

</div>

I reproduced all of these with the engine's own category summary before changing anything.

## The rule

> **Go from the largest share to the smallest. Each part but the last is its share of the amount, rounded to the cent, half up. The smallest part takes what's left.**

So $10.01 in half: the first part is $5.005, which rounds up to $5.01. The last takes $10.01 − $5.01 = $5.00. Equal shares go by category id, lowest first, so the same split always comes out the same. Everything is integer arithmetic, and the parts are stored as signed cents, `{"3": -501, "7": -500}`, which add up to the row's amount exactly. Totals became plain sums of those cents.

A few cases, all tests:

- $10.01 in half is $5.01 and $5.00 (`test_ten_oh_one_in_half_is_five_oh_one_and_five_oh_oh`).
- $100.00 at one share to two is $66.67 and $33.33 (`test_a_hundred_dollars_at_one_share_to_two_is_33_33_and_66_67`).
- 33/33/34 of $10.01 is $3.40, $3.30 and $3.31 (`test_33_33_34_adds_up_on_an_odd_cent`).
- 1 cent in half is 1 cent and 0. A part can hold nothing and stay in the split, because you chose that category (`test_a_part_can_be_zero_cents`).

`test_every_split_adds_up_to_its_amount_and_no_part_changes_sign` runs every amount from −$3.00 to $3.00 (600 amounts, zero excluded) through seven share maps, 4,200 cases, and checks both halves of its name.

### The one edge

The rule has exactly one place where "the last part takes what's left" goes wrong: a tiny amount in many parts. Take 5 cents at 30/30/30/10. Each 30% part is 1.5 cents, which rounds up to 2. That's 2 + 2 + 2 = 6 cents, and the last part would have to be −1.

So when the rounded-up parts add up to more than the amount, the larger parts round *down* instead: 1 + 1 + 1, and the smallest part takes the remaining 2. The 10% share ends up with the most cents. It looks odd, and it's the honest cost of never inventing or losing a cent. It only happens for amounts of a few cents (7 cents at the same split rounds normally to 2, 2, 2, 1), and it's pinned by `test_five_cents_at_30_30_30_10_rounds_the_larger_parts_down_instead` and `test_seven_cents_at_30_30_30_10_keeps_half_up`.

Why the fallback can't go negative: rounded down, the larger parts add up to at most the amount times (total shares minus the smallest share) over total shares, which is at most the amount. So what's left is never below zero.

## A float isn't a share

The editor sends whole percentages as fractions: 35% is `0.35`. In binary, `0.35` is really 0.34999999999999997. Take 35% of 10 cents: 3.5 should round up to 4, but fed the float directly, it can round down to 3.

So a number is read as the decimal it's written as, not as the float's binary value: `0.35` is exactly 35/100. The rule only ever sees whole-number shares (`0.33, 0.33, 0.34` become `33, 33, 34`; `0.5, 0.5` become `1, 1`). `test_shares_are_read_as_written_so_35_percent_of_10_cents_rounds_up` pins it: 10 cents at 35/30/35 is 4, 2, 4.

## Why a trigger, when the API already gets it right

The API is the main way a split gets written, and after this change it applies the rule. But it isn't the only way. Five things write that column:

- sync-time category rules,
- Goose's Apply and Undo,
- importing an export,
- the API,
- and the migration itself, which has to convert every split you already had.

I could audit all five and hope the next change doesn't add a sixth. Or I could make the database refuse. A pair of triggers on `transactions` reject any insert or update where the categories aren't whole cents, signed like the row, adding up to its amount. It's the same idea as `transfers_must_balance`, which already guards transfer pairs: put the invariant where every writer has to go through it.

`test_the_database_refuses_a_split_that_doesnt_add_up` includes the exact old drift, `{"3": -501, "7": -501}` on a −$10.01 row. The migration writes its conversion through the trigger too, so every converted row is checked by the same thing that checks every future one (`test_after_migration_012_every_split_adds_up_to_its_amount` runs 220 made-up old rows through it).

One more detail that matters for something that rewrites money data: the migration runner now runs each file in a single transaction together with its version bump. If conversion fails part way, nothing changes and the database is still at version 11. `test_migration_012_stops_on_a_map_that_isnt_a_split_and_changes_nothing` feeds it a row it can't convert and checks that no row, no trigger and no version moved.

## What it looks like

There's no new screen. You split a transaction the way you did before, and the chips show your percentages.

<figure class="shot"><img src="../../assets/blog/ten-oh-one-in-half/row-chips.webp" width="942" height="80" loading="lazy" decoding="async" alt="A transactions row from the demo household: Nov 11, 2026, APLPAY HARBOR COFFEE CO on Cedar Everyday Card ...5560, with two category chips reading Dining out 50% and Gifts 50%, and an amount of -$46.19."><figcaption>An odd-cent purchase, split in half in the demo household (in a throwaway database).</figcaption></figure>

Behind that row the engine stores `-2310` and `-2309`, $23.10 and $23.09, which add up to $46.19 (`test_ten_oh_one_split_in_half_files_five_oh_one_and_five` is the same case on the dinner). The cents are in the API as a `splits` list for each row: each part's cents, display string and percent.

<figure class="shot"><img src="../../assets/blog/ten-oh-one-in-half/editor-reopened.webp" width="430" height="280" loading="lazy" decoding="async" alt="The category editor for that transaction, reopened after a reload: Dining out 50 percent, Gifts 50 percent, a green line reading Splits total 100%, and a Save category button."><figcaption>Reopened after a reload, the editor reads the percentages back from the stored cents.</figcaption></figure>

## What it doesn't do

- **The editor works in whole percents.** A 1:2 split stored as $66.67 and $33.33 reopens as 67 and 33 (`test_a_hundred_dollars_at_one_to_two_files_33_33_and_66_67` checks the API returns 67 and 33). The cents are right and the percentages are rounded for display, by the same rule so they always add up to 100 (`test_percents_add_up_to_100`). But if you reopen that split and press Save without changing it, the editor sends 67 and 33, and the split becomes $67.00 and $33.00. The API also takes exact amounts (`test_exact_amounts_are_filed_as_typed`), but the editor doesn't offer them, so a split that isn't whole percentages is safest left alone once saved.
- **An export from before this version is refused, not converted.** Its splits are fractions, and the importer checks the version first. If you only have an old export, update both copies to the same version first (`test_an_export_from_before_splits_were_cents_is_refused`). Whether to bring older exports forward is something I'm still thinking about.
- **Converting your existing splits is a rounding decision made for you.** The migration applies the same rule to the old fractions and the row's amount. Where the old totals were a cent off, the new ones aren't, so some of your past totals may move by a cent. That's the fix working.
- **It doesn't say which cent is "fair".** Half a cent has to go somewhere. The rule puts it in the larger share, deterministically, and says so.

## Why bother

Because "the numbers are right" has to survive a dinner for two. Every split now adds up to its purchase to the cent, and the database enforces that. It doesn't depend on every future writer remembering to.
