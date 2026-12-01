-- Splits in cents (maintainer call, 2026-11-29; TODOS.md P0.12).
--
-- transactions.categories held fractions ({"3": 0.5, "7": 0.5}), and totals
-- added up ROUND(SUM(amount_cents * fraction)) per category, so a 50/50 split
-- of $10.01 counted $5.01 twice: $10.02 in all. Now the map holds each
-- category's part in whole cents, signed like the row ({"3": -501, "7": -500}),
-- and the parts add up to amount_cents exactly. Totals are plain sums.
--
-- The rule lives in refine/splits.py: largest share first (equal shares by
-- category id, lowest first), each rounded to the cent, half up; the smallest
-- takes what's left. If that would flip its sign, the larger parts round down.
--
-- db.migrate runs this file in one transaction with its version bump.

-- 1. A split adds up. {} (uncategorized, and every transfer leg that never had
--    a category) is still fine. Otherwise it's a map from category ids to JSON
--    integers, each with the row's sign or zero (a tiny amount split many ways
--    can leave a part 0 cents), adding up to amount_cents.
CREATE TRIGGER transactions_split_adds_up_on_insert
BEFORE INSERT ON transactions
WHEN NEW.categories <> '{}' AND NOT (
  json_type(NEW.categories) = 'object'
  AND NOT EXISTS (
    SELECT 1 FROM json_each(NEW.categories) AS part
    WHERE part.key NOT GLOB '[1-9]*' OR part.key GLOB '*[^0-9]*'
       OR part.type <> 'integer'
       OR (NEW.amount_cents < 0 AND part.value > 0)
       OR (NEW.amount_cents > 0 AND part.value < 0)
  )
  AND (SELECT COALESCE(SUM(part.value), 0) FROM json_each(NEW.categories) AS part)
      = NEW.amount_cents
)
BEGIN
  SELECT RAISE(ABORT, 'a split must be whole cents, signed like the transaction, adding up to its amount');
END;

CREATE TRIGGER transactions_split_adds_up_on_update
BEFORE UPDATE OF categories, amount_cents ON transactions
WHEN NEW.categories <> '{}' AND NOT (
  json_type(NEW.categories) = 'object'
  AND NOT EXISTS (
    SELECT 1 FROM json_each(NEW.categories) AS part
    WHERE part.key NOT GLOB '[1-9]*' OR part.key GLOB '*[^0-9]*'
       OR part.type <> 'integer'
       OR (NEW.amount_cents < 0 AND part.value > 0)
       OR (NEW.amount_cents > 0 AND part.value < 0)
  )
  AND (SELECT COALESCE(SUM(part.value), 0) FROM json_each(NEW.categories) AS part)
      = NEW.amount_cents
)
BEGIN
  SELECT RAISE(ABORT, 'a split must be whole cents, signed like the transaction, adding up to its amount');
END;

-- 2. Every existing split, transfer legs included, converted by the same
--    rule, the old fractions as shares. old_split_in_cents is registered by
--    store/db.py's migrate(). The trigger above checks each row it writes.
UPDATE transactions
SET categories = old_split_in_cents(amount_cents, categories)
WHERE categories <> '{}';
