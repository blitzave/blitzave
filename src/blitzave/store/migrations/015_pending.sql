-- Pending transactions (maintainer call, 2026-12-11; TODOS.md P1.17).
--
-- A row is pending until the bank posts it, under the same id. Until then a
-- sync may change it, or delete it if the bank stops sending it; once posted
-- it's final (store/ingest.py: upsert_transaction). Every row already here
-- came in posted: pending ones were never asked for.
ALTER TABLE transactions ADD COLUMN status TEXT NOT NULL DEFAULT 'posted'
  CHECK (status IN ('pending', 'posted'));

-- Two views now. `unpaired` is what `activity` was: every transaction that
-- isn't a leg of a pair, so every one that can take a category. `activity`
-- is its posted rows: what's certain, and all that a total may count.
DROP VIEW activity;
CREATE VIEW unpaired AS
SELECT t.*
FROM transactions t
WHERE t.id NOT IN (SELECT debit_transaction_id FROM transfers)
  AND t.id NOT IN (SELECT credit_transaction_id FROM transfers);

CREATE VIEW activity AS
SELECT * FROM unpaired WHERE status = 'posted';

-- Only posted rows are linked: a pending one may still change or vanish.
DROP TRIGGER transfers_must_balance;
CREATE TRIGGER transfers_must_balance
BEFORE INSERT ON transfers
WHEN NOT EXISTS (
  SELECT 1
  FROM transactions d, transactions c
  WHERE d.id = NEW.debit_transaction_id
    AND c.id = NEW.credit_transaction_id
    AND d.user_id = NEW.user_id AND c.user_id = NEW.user_id
    AND d.status = 'posted' AND c.status = 'posted'
    AND d.currency = c.currency
    AND d.amount_cents < 0
    AND d.amount_cents + c.amount_cents = 0
    AND -d.amount_cents = NEW.transfer_amount_cents
)
BEGIN
  SELECT RAISE(ABORT, 'transfer legs must be a posted, equal debit and credit in one currency, matching transfer_amount_cents');
END;
