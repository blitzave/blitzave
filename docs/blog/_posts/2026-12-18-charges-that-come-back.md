---
title: "Charges that come back"
description: "Some money leaves without me deciding anything that month. BlitZave now finds the charges that repeat on their own, says what they come to in one sentence, and shows every time each one came."
tag: Product
date: 2026-12-18 09:00:00 -0600
published: false
---

<!-- EDIT: publish once the Recurring page ships (PRs #71 and #73 merged and released): set published to true. -->
<!-- EDIT: the screenshots are the demo household on the branch with #71 and #73. Its six repeating charges, the $1,888.98 and the $15.49 to $17.99 rise are what GET /api/recurring returns for Demo. -->

Most of my spending is a decision. I'm at the store, I pick the thing, I pay.

Some of it isn't. Rent goes out on the 3rd. The phone bill, the gym, the transit pass and a streaming service I half forgot about. I decided once, months ago, and since then the money just leaves.

Those charges are easy to stop seeing. So BlitZave now looks for them.

## What counts as recurring

A charge repeats when three things hold:

- **The same merchant**, at least three times.
- **An even rhythm.** Not only monthly. A coffee subscription every 23 days counts, and so does a meal plan every week.
- **A steady amount.** Weekly groceries come at an even rhythm, but the amount swings from one week to the next, so they don't count. A coffee at the same café every morning doesn't either: the gap has to be at least a week.

That's the whole rule. BlitZave finds these on its own from the charges it already has. There's nothing to set up and nothing to tag.

## One sentence, then the list

<figure class="shot"><img src="../../assets/blog/charges-that-come-back/recurring.webp" width="680" height="648" loading="lazy" decoding="async" alt="The Recurring page on the demo household. At the top: About $1,888.98 a month in charges that repeat. Below it, six charges, each every month: Maple Court Apts Rent $1,650.00, Metro Transit Monthly Pass $98.00, Skyline Mobile $64.00, Ironleaf Gym Membership $49.00, Streamly Monthly $17.99 with the line Went from $15.49 to $17.99 in October, and Cloudnote Pro $9.99. At the bottom: BlitZave has your charges since May 1, so yearly ones won't show yet."><figcaption>What leaves on its own, in one sentence and six lines.</figcaption></figure>

The page opens with one number: about what these charges come to in a month. A monthly bill counts once. A weekly one counts about 4.35 times, because that's how many weeks an average month holds.

Each charge says what it is, how often it comes, and how much. That's it. There's no ranking and no score.

## When a price goes up

The streaming service went from $15.49 to $17.99 in October. BlitZave keeps it on the list at the new price and says so in one quiet line.

I thought about this one for a while. The obvious rule drops a charge the moment its amount changes and picks it up again once the new price settles. But a price rise is exactly when I'd want to see it, so a price change keeps its place.

There's one guard. The old price has to have held at least twice. One odd charge isn't a price.

## Tap a charge to see each time it came

Every charge on the page opens the transactions behind it. All of them, across every month, newest first.

<figure class="shot"><img src="../../assets/blog/charges-that-come-back/one-merchant.webp" width="984" height="758" loading="lazy" decoding="async" alt="Transactions on the demo household, filtered to one merchant. The filter bar says From STREAMLY MONTHLY, with the search box reading Search these charges. Eight rows from Northwind Rewards ...9012, all under Subscriptions: Dec 11, Nov 11 and Oct 11, 2026 at -$17.99, then Sep 11, Aug 11, Jul 11, Jun 11 and May 11, 2026 at -$15.49."><figcaption>Eight charges, the rise in October plain to see.</figcaption></figure>

Transactions usually shows one month at a time. Here a month would show one charge, which proves nothing. So with a merchant picked, the month bar steps aside and the whole history is there. Clear filters brings the month view back.

## What it doesn't do

The Recurring page is one tap down, in the sidebar. It's never a card on Home, never a count badge, and never a notification.

It doesn't tell you to cancel anything. It doesn't call any of it wasted. You signed up for these, and some are the best money you spend. The page shows what's there and lets you decide what, if anything, it means.

## Honest limits

- **Yearly charges need history.** Three charges a year apart is three years. BlitZave says how far back your charges go, so a missing yearly one isn't a mystery.
- **One odd purchase hides a series.** If you also bought a one-off from the same merchant, the rhythm breaks and that merchant isn't listed. The same goes for a first month at an introductory price.
- **Card payments repeat too, but their amounts swing,** so this rule doesn't find them. How BlitZave should show those is something I'm still thinking about.

The [engineering side](../evenly-spaced-steady-amount/) has the exact rules, the numbers behind them, and the bug that review caught in the monthly total.
