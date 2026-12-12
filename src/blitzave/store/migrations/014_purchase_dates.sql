-- A transaction is dated by the purchase (maintainer call, 2026-12-11).
--
-- `posted_on` becomes `purchased_on`: the day you bought it, which every date
-- shown, month and total goes by. The day the bank posted it is kept beside
-- it, as detail, in `bank_posted_on`.
--
-- Rows already here keep the date they have. Their `bank_posted_on` is empty,
-- which is how a sync knows to fill in both days, once, when SimpleFIN sends
-- that row again (store/ingest.py: upsert_transaction).
ALTER TABLE transactions RENAME COLUMN posted_on TO purchased_on;
ALTER TABLE transactions ADD COLUMN bank_posted_on TEXT;  -- ISO date; empty until a sync fills it
DROP INDEX tx_posted;
CREATE INDEX tx_purchased ON transactions(purchased_on);

-- A pair's date was a copy of its later leg's, and pairs can't be updated, so
-- it would go stale when a leg's date is filled in. It's read from the legs now.
ALTER TABLE transfers DROP COLUMN transfer_date;
