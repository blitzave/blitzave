---
title: "One goal, many accounts"
description: "My emergency fund sits in two places. My retirement sits in three. BlitZave now lets one goal own several accounts, and gives every account a single job."
tag: Product
date: 2026-12-02 09:00:00 -0600
published: false
---

<!-- EDIT: publish after the milestones change merges to main. -->
<!-- EDIT: all screenshots below are placeholders. Capture them on the demo household once the UI is built, then convert to .webp and fill in the real width/height. -->
<!-- EDIT: confirm the UI wording ("Milestone", "goal account", "Savings", "Checking") matches the shipped labels. -->

I added more of my accounts to BlitZave and noticed something. My money isn't where my goals are.

My emergency fund is split between a high-yield savings account and a brokerage. My retirement is spread across a 401k, an IRA and another brokerage. Each goal is one number in my head and three or four balances in real life.

BlitZave's goals could only point at one account, so it couldn't tell the truth about either of those. Fixing that took a rethink of what an account is *for*.

## Every account has one job

An asset account now does exactly one of three things.

<!-- DIAGRAM: simple inline SVG or HTML. Left column "Account jobs": Checking / Savings / Goal account. Right column "Goal types": Regular / Critical / Milestone. Arrows: Regular goals -> a shared goal account; Critical goal -> its own goal account; Milestone -> several goal accounts. Replace this comment with the diagram. -->

- **Checking.** Money in, spending out.
- **Savings.** A buffer for day-to-day liquidity: this month's bills, the cushion that keeps checking from running dry. It's useful, but it's a throwaway buffer, so BlitZave doesn't count it as "set aside."
- **Goal account.** A proper home for a goal. Every goal account is a savings account in spirit, but not every savings account is a goal account. Brokerage, 401k and IRA accounts are marked as goal accounts too.

That last one is the point. BlitZave tracks those accounts. It doesn't manage them, and it has no opinion about what's in them.

## Three kinds of goal

**Regular goals** are the PS5 and the trip to Lisbon. Several can share one goal account. The account's balance fills them from the top, in the order you set.

<!-- SCREENSHOT: Savings page showing one goal account holding two regular goals, the first filled, the second partly filled. -->
<figure class="shot"><img src="../../assets/blog/one-goal-many-accounts/regular.webp" width="600" height="400" loading="lazy" decoding="async" alt="The Savings page on the demo household: one goal account holding two regular goals, the first one full and the second partly filled, in the order set."><figcaption>Two regular goals, one account. The balance fills them top-first.</figcaption></figure>

**Critical goals** are the emergency fund or a down payment. A critical goal always sits alone in its account. This is a hygiene rule: retirement money should never get muddied with PS5 money. And since accounts cost nothing to open, there's no reason not to give each one its own.

**Milestones** are the new one. A milestone is one big target that owns several goal accounts outright. Retirement can own a 401k, an IRA and a brokerage. Its progress is the sum of those accounts against the milestone's target.

<!-- SCREENSHOT: Savings page showing the Retirement milestone owning two (or three) accounts, one of them carrying its own amount. -->
<figure class="shot"><img src="../../assets/blog/one-goal-many-accounts/milestone.webp" width="600" height="440" loading="lazy" decoding="async" alt="The Savings page on the demo household: a Retirement milestone with one target, owning a 401k, an IRA and a brokerage account, one of them showing its own amount, and a single progress bar for the total."><figcaption>One target, three accounts, one progress bar.</figcaption></figure>

Each owned account can optionally carry its own amount. That number is informative only. It helps you see whether you'd want to shift things around, but it doesn't change the result. The milestone's target is what counts.

A critical goal on its own account works exactly as it did before.

## Growth counts

Progress is balance-based. If the market lifts your brokerage account, your milestone moves with it. That felt right: the point of the goal is what you have, not what you put in.

<!-- EDIT: this screenshot assumes a milestone detail view one tap down. Drop it if the UI doesn't have one. -->
<!-- SCREENSHOT: Milestone detail (one tap down) listing each owned account with its balance and the total against the target. -->
<figure class="shot"><img src="../../assets/blog/one-goal-many-accounts/detail.webp" width="600" height="420" loading="lazy" decoding="async" alt="The Retirement milestone's detail view on the demo household, listing each owned account with its balance, and the total against the target."><figcaption>One tap down, you can see where the total comes from.</figcaption></figure>

I'll be plain about what this is. BlitZave adds up balances you already have. It doesn't tell you what to hold, what to buy, or whether you're on track in some way a professional would sign off on. That's a line I'm keeping.

## Why this shape

I could have let any goal point at any number of accounts and left the rest to you. I didn't, because that's how it gets muddy. A PS5 fund in the same pile as retirement turns both numbers into guesses.

So the rules are small and they hold. An account has one job. A critical goal is alone. A milestone owns its accounts outright. When every number has exactly one home, the one you see on Home is one you can trust.

<!-- EDIT: the Home screen's 25/50/75/100% moments are now called "progress" moments. Keep the next paragraph only if it fits and the Home UI shows it. -->
One small thing along the way: the 25, 50, 75 and 100 percent moments on Home are now called "progress" moments. Same moments, plainer word.

If your money is spread across more places than your goals, that's how mine looked too. This is the first version of BlitZave that shows it that way.
