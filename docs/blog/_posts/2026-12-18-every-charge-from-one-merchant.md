---
title: "Every charge from one merchant"
description: "Tap a recurring charge and BlitZave lists every time it came. That needed a filter that agrees exactly with how the detector grouped charges, and a key SQL can't compute."
tag: Engineering
date: 2026-12-18 15:00:00 -0600
published: false
---

<!-- EDIT: publish with "Charges that come back", once PRs #71 and #73 are merged and released. -->
<!-- EDIT: the code is GET /api/transactions?merchant= in api/routes.py and the ids filter in store/transactions.list_transactions, on the branch with #73. Test names are from tests/test_recurring.py there. -->

On the [Recurring page](../charges-that-come-back/), every charge is a link. Tap the streaming service and you get its eight charges, May to December, with the price rise in October plain to see.

<figure class="shot"><img src="../../assets/blog/charges-that-come-back/one-merchant.webp" width="984" height="758" loading="lazy" decoding="async" alt="Transactions on the demo household, filtered to one merchant. The filter bar says From STREAMLY MONTHLY, with the search box reading Search these charges. Eight rows from Northwind Rewards ...9012, all under Subscriptions: Dec 11, Nov 11 and Oct 11, 2026 at -$17.99, then Sep 11, Aug 11, Jul 11, Jun 11 and May 11, 2026 at -$15.49."><figcaption>The series, every charge of it.</figcaption></figure>

It looks like a filter, and it is one. The interesting part was deciding what "this merchant" has to mean.

## The list has to agree with the page

The Recurring page said this charge came eight times. If the list behind it shows seven, or nine, one of them is lying, and I can't tell which. So the filter has one job: return exactly the rows the detector grouped, no more and no fewer.

The detector groups charges by a merchant key. It lowercases the description, strips payment wallets like `sq *` off the front, and drops every word with a digit in it. `NETFLIX 1234 COM` becomes `netflix com`. ([The detector post](../evenly-spaced-steady-amount/) has the rest.)

I had three ways to get from a tap to those rows.

**The search box.** Transactions already has a text search: a `LIKE` on the description. Searching `streamly monthly` would also find `STREAMLY MONTHLY GIFT CARD`, a different purchase. And `netflix com` wouldn't find `NETFLIX 1234 COM` at all, because the key dropped the middle word. That's close, and close isn't the same list.

**The transaction ids.** The series already lists its charges, so I could put their ids in the link. But a link would then carry dozens of ids. And the ids a bank sends are only unique within one account.

**The key itself.** The series carries the key it was grouped under, and the API takes it: `GET /api/transactions?merchant=streamly%20monthly`. The detector and the filter now call the same function and compare with `==`.

I went with the key.

## Exact, not fuzzy

BlitZave has a looser matcher too. When you file one Starbucks purchase under Dining and say "all of them", rules use `is_match`: it forgives a typo in a long word and lets one name have up to two extra words. That's right for "file every purchase from this place". It's wrong here: under `is_match`, `streamly monthly` and `streamly monthly gift card` are the same merchant.

So the filter compares keys with `==`. Two tests hold that line:

- `test_merchant_returns_exactly_that_keys_rows_across_dates`: 14 charges, 30 days apart, plus a gift card and an unrelated purchase. The filter returns the 14 and nothing else.
- `test_merchant_is_an_exact_key_not_a_fuzzy_match`: the gift card has its own key, and `streamly`, only part of a key, matches nothing.

We planted both wrong versions, `is_match` and a substring check, and both tests failed each time.

## A key SQL can't compute

The key is built in Python, with a regex and a list of wallet prefixes, so it can't go in a `WHERE` clause. "Apply to all" already had this problem and solved it plainly, and the filter does the same. The route reads every description, keeps the rows whose key matches, and hands their ids to the store:

```python
ids = [
    r["id"]
    for r in transactions.unpaired_descriptions(conn)
    if match_key(r["description"]) == merchant
]
```

The store gained one keyword argument, `ids`, which becomes `a.id IN (…)`. Everything else in the query, the sorting, the paging and the grouping of paired rows, is unchanged.

Two details:

- **An empty list returns nothing straight away.** SQLite happens to accept `a.id IN ()`, and most databases don't. I'd rather not lean on that, so `ids=[]` returns zero rows before any SQL is built. `test_an_unknown_merchant_has_no_rows` pins the answer.
- **It reads every description, on every tap.** A personal ledger is thousands of rows, not millions, so that's cheap enough to not think about. If it ever shows up when I measure, the key can become a stored column.

## Which rows count

The filter shows everything from that merchant that isn't half of a pair:

- **Pending charges show**, marked pending, the same as anywhere else in Transactions.
- **An unpaired credit from the merchant shows**, so a refund nobody has linked yet is right there next to the charge.
- **A leg of a linked transfer or refund doesn't.** It isn't spending, and it was never part of the series (`test_merchant_shows_unpaired_credits_but_not_paired_legs`).

One honest gap: the pending case works because the list reads the same `unpaired` view everything else does, but no test pins it yet.

## Every month at once

Transactions is built around one month at a time: a month bar on top, and every query bounded by that month's first and last day. A series spans months, so a filtered month would show a single charge.

With a merchant picked, the date bounds go, and the month bar steps aside. In their place the filter bar says "From STREAMLY MONTHLY", and the search box offers to search *these charges* instead of naming a month. Clear filters brings the month view back. A page test clicks through exactly that, in WebKit and Chromium: from Recurring, through the list of eight, and back.

In the engine, the whole change is one new field on each series, one query parameter in the API, and one keyword argument in the store. That's the size I like an engine change to be.
