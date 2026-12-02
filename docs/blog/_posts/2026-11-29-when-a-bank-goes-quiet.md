---
title: "When a bank goes quiet"
description: "BlitZave used to tell you everything was synced without checking. Now it says so only when it knows, and when a bank hasn't updated, it says that too, in one calm line."
tag: Product
date: 2026-11-29 10:00:00 -0600
published: false
---

<!-- EDIT: publish after both p0.10-sync-health and p0.10-last-synced merge to main ("last synced" from the engine and the same-day check are in the second). -->
<!-- EDIT: the screenshots are the demo household with one account (Bills Savings at Juniper Credit Union) marked as not updated since four days earlier, in a throwaway database. Nothing here is a real bank outage. The demo shows no such line as it ships (test_demo_shows_no_sync_line), which the post says. -->

A calm app that says calm things about stale data is breaking its own promise. BlitZave is meant to show you the one thing that matters and to make sure nothing important is hidden. A bank that quietly stopped updating is important. A reassuring sentence on top of it is worse than silence.

I found that BlitZave did exactly this.

## The honest "before"

Two places claimed things the engine had never checked.

- **Home's quiet-day sentence was hard-coded.** On a day with nothing to say, Home printed "Everything's synced and up to date." It was a string in the code. It didn't look at anything.
- **"Synced 3d ago" came from the browser.** The top bar's timestamp lived in the browser's `localStorage`, and only a sync started from the page (the **Sync now** button, or setup's first sync) wrote to it. The sync that runs when BlitZave starts, which is the main one, never did. So the label told you about the last time you pressed a button, not the last time your data moved.

And a third gap, behind both: SimpleFIN can tell BlitZave a connection needs attention, and the app never read what it said. An account it left out of the answer on a day like that kept its old balance on screen, with nothing to say it was old.

## What it does now

The engine records, on every sync, which accounts actually updated, and when each last did. "Last synced" is its number now, not the browser's. And Home says "Everything's synced and up to date" only when the last sync finished today and every account came back. Otherwise it falls back to "Nothing stands out so far this month," which is also true. The tests are `test_last_synced_comes_from_the_engine` and `test_home_claims_everything_is_synced_only_when_it_is`.

When a bank hasn't updated, you get one line, in two places. On Home, under the day's answer:

<figure class="shot"><img src="../../assets/blog/when-a-bank-goes-quiet/home-quiet-line.webp" width="618" height="258" loading="lazy" decoding="async" alt="The lower part of Home in the demo household: Emergency fund is $1,669.80 away, at $400.00 a month that's April 2027. Below it, in quieter grey text: Juniper Credit Union hasn't updated since Wednesday. Reconnecting it at SimpleFIN usually fixes this. Then three chips: $3,427.66 spent so far, $1,100.00 set aside, 4 goals underway."><figcaption>Home, with one account marked as not updated since Wednesday. The line sits below the answer and links to Accounts.</figcaption></figure>

And on the account itself:

<figure class="shot"><img src="../../assets/blog/when-a-bank-goes-quiet/account-card.webp" width="380" height="223" loading="lazy" decoding="async" alt="The Bills Savings ...3307 card at Juniper Credit Union: a Savings badge, a balance of $1,711.90 as of Nov 29, and under it the same line, Juniper Credit Union hasn't updated since Wednesday. Reconnecting it at SimpleFIN usually fixes this."><figcaption>The same line on the account card. The balance is still the last one that came back.</figcaption></figure>

It clears itself on the next sync where the bank comes back. There's nothing to dismiss.

## Why it's worded like that

It says what's true (which bank, since when) and the one thing that usually helps (reconnecting it at SimpleFIN). That's the whole line.

There's no red, no icon, no count, and no word like "error" or "failed." A bank going quiet is almost never your doing, and it isn't an emergency. It's a fact about your data, so it reads like one. `test_the_line_is_the_spec_line_and_reads_as_an_ally` runs every variant of the sentence through the same wording check that guards the rest of BlitZave and also asserts there is no "error", no "fail", and no exclamation mark.

A few small choices:

- **Several banks, one sentence.** "Chase and Harbor Bank haven't updated since yesterday." The day named is the latest of their last good days, so the sentence stays true for all of them (`test_quiet_names_each_bank_once_with_the_latest_good_day`).
- **"Since Tuesday" turns into a date at seven days.** On a Tuesday, "since Tuesday" would mean this morning. So it goes: earlier today, yesterday, a weekday, then "November 19" (`test_since_says_today_yesterday_a_weekday_then_a_date`).
- **A bank with no good day yet** reads "isn't updating right now."
- **A note that names no bank.** If SimpleFIN says something general, like "You must reauthenticate," Home quotes it, in quotes, as SimpleFIN's own words. It isn't pinned on an account.

## Two engineering details

A message from SimpleFIN is free text, and the account it's about isn't labelled. So BlitZave ties a message to an account only when the text names that account's bank, as whole words. "Ally needs you to sign in" counts. "Totally routine maintenance" doesn't (`test_a_bank_is_named_only_as_whole_words`). A message that names nothing is never guessed onto an account.

And a bank's message is cleaned before it's kept. Web addresses, including anything shaped like `user:password@host`, are replaced with "(link removed)", and characters that hide, flip or break text become spaces. The test feeds it a link with a password in it and checks the password appears nowhere in the API and nowhere in an export (`test_a_bank_message_never_reaches_the_api_with_a_password_in_it`).

## What you won't see

On the demo household, none of this shows. Every made-up account updates, so Home and Accounts look exactly as they always have (`test_demo_shows_no_sync_line`). The screenshots above come from a throwaway copy where I marked one account as not updated.

I also chose not to guess from a balance's date. In the sample SimpleFIN response BlitZave's parser is built from, two accounts' balance dates are a year older than the rest, and there's no real data yet to set a cut-off from. A false "hasn't updated" would teach you to ignore the line. So the line appears for two cases only: a bank's message that names the bank, and an account missing from the answer that BlitZave keeps. (It removes an account SimpleFIN stops returning, but not on a sync where SimpleFIN reported a problem, and never one that holds a goal.) If a bank is stale in some third way, BlitZave won't know, and it won't say it does.
