---
title: "A balance is a moment"
description: "My bar for calling BlitZave's MVP done is a week without a data error, and until now nothing could detect one. Checking a balance against its transactions sounds like a subtraction. It turns out the hard part is deciding which transactions count."
tag: Engineering
date: 2026-11-29 11:00:00 -0600
published: false
---

<!-- EDIT: publish after p0.11-balance-reconciliation merges to main. -->
<!-- EDIT: the "matches" screenshot is the demo household as it ships. The "off" one is the same demo with one latest balance lowered by $42.10 in a throwaway database, as the caption says. -->
<!-- EDIT: the "week without a data error" quote comes from the MVP gate and TODOS.md P0.11; check it's worded the way you want. -->

The bar I set for calling BlitZave's MVP done is a week of my own real accounts "without a data error." I wrote that down, and then noticed the obvious problem with it: nothing in the app could tell me a data error had happened.

If a transaction goes missing, nothing complains. If one is counted twice, the spending numbers are a little wrong, and everything downstream (every card, every answer [Goose](../meet-goose/) gives) is a little wrong with it. The only way I'd find out is by noticing.

The bank, though, is already telling me the answer. Every sync brings a balance and the transactions behind it. If I add up the transactions, I should land on the balance. So I added that check. It's a subtraction. Almost all of the work was deciding what to subtract.

## The rule

For each account:

> **latest balance = the balance the check started at + every transaction that arrived after that**

In integer cents, with no tolerance. A missing row, a row counted twice, or a row with its sign flipped leaves a gap. They're three tests, and they use the same made-up account: it starts at $1,000.00, then a $45.00 charge and a $1,500.00 paycheck arrive, so the bank should say $2,455.00.

- The bank says $2,412.90: the sum is $42.10 high, so a $42.10 charge didn't come through (`test_a_missing_row_leaves_a_gap`).
- The $45.00 charge arrived twice: off by $45.00 (`test_a_row_counted_twice_leaves_a_gap`).
- The $45.00 charge arrived with its sign flipped: off by $90.00, twice the amount, which is how you can tell a flipped sign from a duplicate (`test_a_row_with_its_sign_flipped_leaves_twice_its_amount`).

Credit cards need no special case. A card's balance is negative when you owe, purchases are negative, payments are positive, and the same arithmetic holds.

## Which transactions count

The obvious version is: take the last balance recorded, add the transactions *posted since*, compare. It's how the task was first written down, and it doesn't survive contact with how a bank reports, for a reason worth spelling out.

**A balance is a moment. A transaction is only a day.** SimpleFIN reports a balance as of the moment the bridge refreshed. In the response I captured to build the parser, every transaction's `posted` time is noon UTC, so it's only accurate to the date. "Posted since" can't tell whether a transaction dated *today* is inside this morning's balance or not.

Here are three syncs on made-up figures, under both rules:

<div class="table-scroll" markdown="1">

| What happened | Rule A: rows dated after the last balance's day | Rule B: rows that arrived after the start |
|---|---|---|
| The 9am sync says $1,000.00. At lunch a $4.50 coffee posts. The next sync says $995.50 and brings the coffee, dated that same day. | The coffee is dated the same day as the balance, so it's left out. Expected $1,000.00, reported $995.50: **a false $4.50 gap.** | The coffee arrived after the start, so it counts. Expected $995.50: **matches.** |
| The check starts at $1,000.00 on Nov 20. On Nov 22 the bank sends a $20.00 charge it dated Nov 17, and reports $980.00. | Dated before the last balance, so it's left out. Expected $1,000.00: **a false $20.00 gap.** | It arrived after the start, so it counts. Expected $980.00: **matches.** |
| A bank counts a $40.00 charge in its balance, but the row only comes one sync later. | Gap of $40.00, then **matches** once the row arrives. | Gap of $40.00, then **matches** once the row arrives. |

</div>

Rule A is the one in my head, and the one I'd have shipped. Both of its false gaps come from ordinary bank behaviour: a purchase posts the same day as a sync, or a bank dates a transaction when it happened and sends it when it's ready. That second one is why every sync already re-fetches the last seven days.

So the check goes by **arrival**, not by date. Every transaction gets an `id` when it's stored, and ids only go up. The check records the newest `id` at the moment it starts. After that, "what arrived since" is just "every row with a higher `id`." No dates are compared, so there's no boundary to get wrong. Two of the cases in the table are tests: `test_two_syncs_on_one_day_still_add_up` and `test_a_row_the_bank_dates_before_the_last_balance_still_adds_up`.

Why this is sound for SimpleFIN: one answer carries a balance and its transactions from the same refresh. So when a balance arrives, it already holds every row BlitZave had at that moment. Everything that arrives later is a change on top of it.

### The start never moves

The third row of the table is the one that decided a design question. The easy idea is to check each sync against the last one: previous balance, plus the rows that came in this sync. Watch what that does with the $40.00 charge the bank counted early. At the first sync it's **−$40.00**. At the next, the row arrives and the bank's balance hasn't changed, so it's **+$40.00**. A pair of false alarms, one for each side of the same late row.

So the check starts once per account, at the first regular sync on this version, and never moves. The late row then closes its own gap the sync it shows up: the test is `test_a_row_that_comes_through_late_closes_the_gap_by_itself`, a $40.00 gap that turns into a match with no one touching it.

The start is one JSON key in the account's own record, `reconciliation_start`: the balance, its day, and the newest transaction `id`. There's no new table and no migration. The result isn't stored either; it's computed every time you open the account, so a late row or a re-synced month shows up immediately. It also travels with an export, and `test_the_check_survives_export_and_import` carries it through an export and an import.

### The one exception: old months

"Sync September" can bring back 40 rows BlitZave never had. They arrive after the start, but they're dated weeks before it, and the bank's balance already included them. Counting them would invent a gap.

So a row that arrives later and is dated more than 7 days before the start is treated as history that was already in the start. Seven days is the same overlap every normal sync already re-fetches, because banks post up to about a week late. One idea, used twice. The edge is pinned: exactly seven days counts, eight doesn't (`test_a_month_fill_in_counts_exactly_a_week_before_the_start_and_not_before`).

One related fix: filling in a month used to record *today's* balance, even though it fetched only one month of rows. That would have shown a gap that wasn't there. It no longer records one, and the next regular sync does (`test_syncing_a_month_again_records_no_balance_and_keeps_the_check`).

## What it looks like

On an account's own page, one line under the balance. Not on Home, and not anywhere you'd have to look at it.

<figure class="shot"><img src="../../assets/blog/a-balance-is-a-moment/matches.webp" width="596" height="243" loading="lazy" decoding="async" alt="The Emergency Savings ...6150 account page from the demo household: Harbor Bank, a balance of $8,330.20 as of Nov 29, and a quiet line under it reading Emergency Savings ...6150 matches what the bank reports."><figcaption>The demo household, as it ships. Every demo account matches.</figcaption></figure>

<figure class="shot"><img src="../../assets/blog/a-balance-is-a-moment/off.webp" width="596" height="265" loading="lazy" decoding="async" alt="The Everyday Checking ...4821 account page from the demo household: Juniper Credit Union, a balance of $10,494.19 as of Nov 29, and a line under it reading Everyday Checking ...4821 is $42.10 off from what the bank reports; some transactions may not have come through yet."><figcaption>The same demo, with that account's latest balance lowered by $42.10 in a throwaway database, to make a gap.</figcaption></figure>

The sentence is written by the engine, and the same engine produced the number. A gap is plain text: no red, no icon, no count. It's a fact about the data, not about you, so it reads like one. `test_both_lines_read_as_an_ally` runs both sentences, at several gap sizes, through the same check that guards the rest of BlitZave's wording.

## What it doesn't do

I'd rather you know the edges than discover them.

- **It doesn't know about pending transactions.** BlitZave doesn't fetch them, so it can't claim that pending explains a gap. That's why the line says "may not have come through yet" and doesn't say why. The next sync proves it one way or the other. I first wrote the task allowing a tolerance for what pending explains. There isn't one, because a tolerance is a place for a real error to hide.
- **A gap that never closes stays visible.** If a row is really missing and never arrives, the gap stays, because the start doesn't move and nothing resets it. There's no "mark as fine" button. I think that's right for a check whose whole purpose is to not be quiet about a data error.
- **Right after your first sync, "matches" is true and means little.** The check starts at the first balance it sees, so at that moment it's comparing a balance to itself. It starts doing real work from the second sync on. It also means it trusts that first sync: it catches errors *after* it starts, not before.
- **It assumes the balance and its rows come from the same refresh.** SimpleFIN's answer says so, and the captured data agrees. A bank that reports last night's balance next to this morning's transactions would show a standing gap under this rule, where the date rule would have matched. I haven't seen one. If I do, that's a different design, and I'd write about it then.
- **It checks the bank against BlitZave, and no more.** A row with the right amount and the wrong category adds up fine. That's a separate check, from the inside.

## Why bother

Because the line I most want to be able to say about this app is that the numbers are right, and "I looked at them and they seemed fine" isn't evidence. Every account now carries a small, deterministic test against the one source I don't control. If I get to a week of my own real accounts and every line says it matches, that will mean something. If one doesn't, I want to know the day it happens.
