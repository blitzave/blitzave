---
title: "One goal, many accounts"
description: "My savings are spread across accounts. BlitZave 0.3.0 lets one goal own several of them, gives every account a single job, and lets you call each one by your own name."
tag: Product
date: 2026-12-11 09:00:00 -0600
published: false
---

<!-- EDIT: publish once 0.3.0 is out (PR #38 merged and released): set published to true. -->
<!-- EDIT: the second paragraph paraphrases how you described your accounts on Dec 2. Adjust it if it's off. -->

I added more of my accounts to BlitZave and noticed something. My money isn't where my goals are.

My savings are spread out. Retirement lives in a 401k, an IRA and a brokerage. An emergency fund or a house fund can be a mix of plain savings, a high-yield account and a brokerage. Each goal is one number in my head and several balances in real life.

BlitZave's goals could only point at one account, so it couldn't tell the truth about any of them. Fixing that took a rethink of what an account is *for*.

## Every account has one job

An asset account does exactly one of three things.

- **Checking.** Pay comes in. Everyday spending and card payments go out.
- **Savings.** A short buffer: rent and groceries wait here until they're due. It's useful, but it's a buffer, so BlitZave doesn't count it as "set aside."
- **Goal account.** A proper home for a goal: money for something months or years away. Every goal account is a savings account in spirit, but not every savings account is a goal account.

You pick the job in the account's menu, right under a name of your own (more on names below).

<figure class="shot"><img src="../../assets/blog/one-goal-many-accounts/account-menu.webp" width="320" height="601" loading="lazy" decoding="async" alt="An account's menu on the demo household. The Name field says Rainy day, with a note that SimpleFIN calls it Bills Savings ...3307. Below it, What's this account for? offers Checking, Savings and Goal account, each with one line about what it's for, and Goal account is chosen."><figcaption>One account, one job, and a name you'd actually use.</figcaption></figure>

BlitZave tracks these accounts. It doesn't manage them, and it has no opinion about what's in them.

## Three kinds of goal

**Regular goals** are the PS5 and the trip to Japan. Several can share one goal account. The account's balance fills them from the top, in the order you set.

<figure class="shot"><img src="../../assets/blog/one-goal-many-accounts/regular.webp" width="704" height="678" loading="lazy" decoding="async" alt="The Regular section of Savings on the demo household: Goals Savings ...7742 at Harbor Bank holds $5,144.10, shared by 3 goals. PS5 is funded at $500.00 of $500.00, Japan trip is saving at $4,644.10 of $8,500.00, and New bike hasn't started and fills after Japan trip."><figcaption>Three regular goals, one account. The balance fills them top-first.</figcaption></figure>

**Critical goals** are the emergency fund or a down payment. A critical goal always sits alone in its account. This is a hygiene rule: emergency money should never get muddied with PS5 money. And since accounts cost nothing to open, there's no reason not to give each one its own.

**Milestones** are the new one. A milestone is one big target that owns several goal accounts outright, even at different banks. Its progress is everything those accounts hold, against the milestone's target.

<figure class="shot"><img src="../../assets/blog/one-goal-many-accounts/milestone.webp" width="696" height="484" loading="lazy" decoding="async" alt="A Safety net milestone on the demo household's Savings page: $9,945.16 of $15,000.00, 66%. Below it, its two accounts: Rainy day at Juniper Credit Union, $1,614.96 of a $5,000.00 aim, and Emergency Savings ...6150 at Harbor Bank, $8,330.20 of a $10,000.00 aim."><figcaption>One target, two banks, one ring.</figcaption></figure>

Each account in a milestone can carry an aim of its own. Aims are optional. They help you see whether you'd want to shift money around, but they don't change the result. The milestone's target is what counts.

A critical goal on its own account works exactly as it did before.

## One tap down

A milestone has its own page. The bar at the top is made of its accounts, one part each, in the order they're listed. Below it, each account says what it holds, how far it is toward its aim, and its share of what's saved so far.

<figure class="shot"><img src="../../assets/blog/one-goal-many-accounts/detail.webp" width="704" height="739" loading="lazy" decoding="async" alt="The Safety net milestone's own page on the demo household: $9,945.16 of $15,000.00, 66%, over one bar in two parts. Its accounts: Rainy day at Juniper Credit Union, $1,614.96 of $5,000.00, $3,385.04 to its aim and 16% of what's saved so far; Emergency Savings ...6150 at Harbor Bank, $8,330.20 of $10,000.00, $1,669.80 to its aim and 84% of what's saved so far."><figcaption>Where the total comes from, one account at a time.</figcaption></figure>

Progress goes by balance. If interest lifts an account, the milestone moves with it. The point of a goal is what you have, not only what you put in.

## Names you'd actually use

Once one goal spans two banks, "Bills Savings ...3307" stops being good enough. So accounts take your names now. Rename one from its card's menu or its page, and your name leads on every page. On Accounts and Savings, the bank and SimpleFIN's name stay beside it, so you always know which account it really is. Clear your name and you're back to SimpleFIN's. A sync never changes it.

## One honest limit

BlitZave brings in checking, savings and credit card accounts. It skips 401k, IRA and brokerage accounts, so on real accounts a milestone holds savings accounts. That covers an emergency fund split across two banks. It doesn't cover retirement.

The demo's Retirement milestone has a 401k and an IRA in it, because demo data can. How investment accounts should come in is something I'm still working out.

And I'll be plain about what this is. BlitZave adds up balances you already have. It doesn't tell you what to hold, what to buy, or whether you're on track in some way a professional would sign off on. That's a line I'm keeping.

## Why this shape

I could have let any goal point at any number of accounts and left the rest to you. I didn't, because that's how it gets muddy. A PS5 fund in the same pile as an emergency fund turns both numbers into guesses.

So the rules are small and they hold. An account has one job. A critical goal is alone. A milestone owns its accounts outright. When every number has exactly one home, the one you see on Home is one you can trust.

If your money is spread across more places than your goals, that's how mine looked too. BlitZave 0.3.0 is the first version that shows it that way.
