PRAGMA user_version = 13;
BEGIN TRANSACTION;
CREATE TABLE accounts (
  id             INTEGER PRIMARY KEY,
  user_id        INTEGER NOT NULL REFERENCES users(id),
  account_type   TEXT NOT NULL CHECK (account_type IN ('asset', 'liability')),
  account_number TEXT NOT NULL,              -- last 4 digits only; never the full number
  display_name   TEXT GENERATED ALWAYS AS (account_type || '-' || account_number) STORED UNIQUE,
  source         TEXT NOT NULL DEFAULT 'simplefin',
  external_id    TEXT NOT NULL,              -- SimpleFIN account id
  meta           TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(meta)),
  UNIQUE (source, external_id)
) STRICT;
INSERT INTO "accounts" VALUES(1,1,'asset','1111','simplefin','up-chk-1111','{"name":"Everyday Checking ...1111","account_number_source":"name","reconciliation_start":{"as_of":"2026-11-30","balance_cents":312045,"last_transaction_id":27},"sync":{"ok_on":"2026-12-17","problem":null}}');
INSERT INTO "accounts" VALUES(2,1,'asset','2222','simplefin','up-sav-2222','{"name":"Goals Savings ...2222","account_number_source":"name","reconciliation_start":{"as_of":"2026-11-30","balance_cents":150000,"last_transaction_id":27},"sync":{"ok_on":"2026-12-17","problem":null}}');
INSERT INTO "accounts" VALUES(3,1,'liability','3333','simplefin','up-cc-3333','{"name":"Rewards Card ...3333","account_number_source":"name","reconciliation_start":{"as_of":"2026-11-30","balance_cents":-41230,"last_transaction_id":27},"sync":{"ok_on":"2026-12-17","problem":null}}');
INSERT INTO "accounts" VALUES(4,1,'asset','4444','simplefin','up-sav-4444','{"name":"Rainy Day Savings ...4444","account_number_source":"name","reconciliation_start":{"as_of":"2026-11-30","balance_cents":200000,"last_transaction_id":27},"sync":{"ok_on":"2026-12-17","problem":null}}');
CREATE TABLE "assets" (
  account_id INTEGER PRIMARY KEY REFERENCES accounts(id),
  bank_name  TEXT NOT NULL,
  asset_type TEXT NOT NULL CHECK (asset_type IN ('checking', 'savings', 'targeted'))
) STRICT;
INSERT INTO "assets" VALUES(1,'Example Credit Union','checking');
INSERT INTO "assets" VALUES(2,'Example Credit Union','targeted');
INSERT INTO "assets" VALUES(4,'Example Credit Union','targeted');
CREATE TABLE balances (
  account_id     INTEGER NOT NULL REFERENCES accounts(id),
  as_of          TEXT NOT NULL,             -- ISO date
  balance_cents  INTEGER NOT NULL,
  PRIMARY KEY (account_id, as_of)
) STRICT;
INSERT INTO "balances" VALUES(1,'2026-11-30',312045);
INSERT INTO "balances" VALUES(2,'2026-11-30',150000);
INSERT INTO "balances" VALUES(3,'2026-11-30',-41230);
INSERT INTO "balances" VALUES(4,'2026-11-30',200000);
CREATE TABLE categories (
  id      INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id),
  name    TEXT NOT NULL,
  kind    TEXT NOT NULL CHECK (kind IN ('expense', 'income', 'savings')), budget_cents INTEGER
  CHECK (budget_cents IS NULL OR budget_cents > 0), schedule TEXT
  CHECK (schedule IN ('once', 'recurring')), period_months INTEGER
  CHECK (period_months IN (1, 2, 3, 4, 6, 12)), target_on TEXT      -- ISO date
  CHECK (target_on IS NULL OR target_on IS date(target_on)), ends_on TEXT        -- ISO date
  CHECK (ends_on IS NULL OR ends_on IS date(ends_on)), goal_level TEXT
  CHECK (goal_level IN ('critical', 'regular')), account_id INTEGER REFERENCES accounts(id), fill_order INTEGER
  CHECK (fill_order >= 1), completed_on TEXT    -- ISO date
  CHECK (completed_on IS NULL OR completed_on IS date(completed_on)), plan_set_on TEXT    -- ISO date
  CHECK (plan_set_on IS NULL OR plan_set_on IS date(plan_set_on)), is_milestone INTEGER NOT NULL DEFAULT 0
  CHECK (is_milestone IN (0, 1)), milestone_id INTEGER REFERENCES categories(id),
  -- 'savings' covers money moved to or from the user's own unlinked accounts
  UNIQUE (user_id, name)
) STRICT;
INSERT INTO "categories" VALUES(1,1,'Paycheck','income',NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,0,NULL);
INSERT INTO "categories" VALUES(2,1,'Rent','expense',120000,'recurring',1,NULL,NULL,NULL,NULL,NULL,NULL,'2026-12-17',0,NULL);
INSERT INTO "categories" VALUES(3,1,'Groceries','expense',40000,'recurring',1,NULL,NULL,NULL,NULL,NULL,NULL,'2026-12-17',0,NULL);
INSERT INTO "categories" VALUES(4,1,'Dining','expense',12000,'recurring',1,NULL,NULL,NULL,NULL,NULL,NULL,'2026-12-17',0,NULL);
INSERT INTO "categories" VALUES(5,1,'Household','expense',NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,0,NULL);
INSERT INTO "categories" VALUES(6,1,'Safety net','savings',500000,'once',NULL,NULL,NULL,NULL,NULL,NULL,NULL,'2026-12-17',1,NULL);
INSERT INTO "categories" VALUES(7,1,'Emergency fund','savings',300000,'once',NULL,NULL,NULL,'critical',4,1,NULL,'2026-12-17',0,6);
INSERT INTO "categories" VALUES(8,1,'New laptop','savings',150000,'once',NULL,'2027-06-01',NULL,'regular',2,1,NULL,'2026-12-17',0,NULL);
INSERT INTO "categories" VALUES(9,1,'Weekend trip','savings',60000,'once',NULL,NULL,NULL,'regular',2,2,NULL,'2026-12-17',0,NULL);
CREATE TABLE category_rules (
  id          INTEGER PRIMARY KEY,
  user_id     INTEGER NOT NULL REFERENCES users(id),
  match_key   TEXT NOT NULL CHECK (match_key <> ''),  -- normalize_description(description)
  description TEXT NOT NULL,                -- the transaction description the rule was made from
  category_id INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
  created_at  INTEGER NOT NULL,             -- unix seconds
  UNIQUE (user_id, match_key)
) STRICT;
INSERT INTO "category_rules" VALUES(1,1,'payroll example employer','PAYROLL EXAMPLE EMPLOYER',1,1797488584);
INSERT INTO "category_rules" VALUES(2,1,'rent example apartments','RENT EXAMPLE APARTMENTS',2,1797488584);
INSERT INTO "category_rules" VALUES(3,1,'corner grocer','CORNER GROCER',3,1797488584);
INSERT INTO "category_rules" VALUES(4,1,'noodle house','NOODLE HOUSE',4,1797488584);
CREATE TABLE job_runs (
  job         TEXT PRIMARY KEY,
  last_ok_at  INTEGER,
  watermark   TEXT                          -- e.g. last ingested date
) STRICT;
INSERT INTO "job_runs" VALUES('match_transfers',1797488584,'2026-12-17');
INSERT INTO "job_runs" VALUES('ingest',1797488584,'2026-12-17');
CREATE TABLE liabilities (                   -- credit cards today; loans modeled, not ingested
  account_id     INTEGER PRIMARY KEY REFERENCES accounts(id),
  issuer_name    TEXT NOT NULL,
  liability_type TEXT NOT NULL CHECK (liability_type IN ('credit_card', 'loan'))
) STRICT;
INSERT INTO "liabilities" VALUES(3,'Example Card Co','credit_card');
CREATE TABLE tags (
  id      INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id),
  name    TEXT NOT NULL,
  UNIQUE (user_id, name)
) STRICT;
CREATE TABLE transaction_tags (               -- a transaction may carry any number of tags
  transaction_id INTEGER NOT NULL REFERENCES transactions(id),
  tag_id         INTEGER NOT NULL REFERENCES tags(id),
  PRIMARY KEY (transaction_id, tag_id)
) STRICT;
CREATE TABLE transactions (
  id                INTEGER PRIMARY KEY,
  user_id           INTEGER NOT NULL REFERENCES users(id),
  account_id        INTEGER NOT NULL REFERENCES accounts(id),
  external_id       TEXT NOT NULL,           -- SimpleFIN transaction id; unique only within an account
  amount_cents      INTEGER NOT NULL,        -- negative = money left the account; positive = arrived
  currency          TEXT NOT NULL DEFAULT 'USD' CHECK (length(currency) = 3),
  transaction_type  TEXT NOT NULL CHECK (transaction_type IN ('debit', 'credit')),
  posted_on         TEXT NOT NULL,           -- ISO date, local timezone
  description       TEXT NOT NULL,
  merchant_name     TEXT,
  categories        TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(categories)),  -- {category_id: split_fraction}
  categories_set_by TEXT CHECK (categories_set_by IN ('rule', 'user')),
  meta              TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(meta)),
  created_at        INTEGER NOT NULL,        -- unix seconds
  UNIQUE (account_id, external_id),
  -- amount_cents is still the sign of truth; transaction_type can't drift from it.
  CHECK (
    (transaction_type = 'debit' AND amount_cents < 0) OR
    (transaction_type = 'credit' AND amount_cents > 0)
  )
) STRICT;
INSERT INTO "transactions" VALUES(1,1,1,'up-tx-001',250000,'USD','credit','2026-09-01','PAYROLL EXAMPLE EMPLOYER',NULL,'{"1": 250000}','user','{}',1797488584);
INSERT INTO "transactions" VALUES(2,1,1,'up-tx-002',-120000,'USD','debit','2026-09-03','RENT EXAMPLE APARTMENTS',NULL,'{"2": -120000}','user','{}',1797488584);
INSERT INTO "transactions" VALUES(3,1,1,'up-tx-003',-30000,'USD','debit','2026-09-15','TRANSFER TO GOALS SAVINGS',NULL,'{}',NULL,'{}',1797488584);
INSERT INTO "transactions" VALUES(4,1,1,'up-tx-005',250000,'USD','credit','2026-10-01','PAYROLL EXAMPLE EMPLOYER',NULL,'{"1":250000}','rule','{}',1797488584);
INSERT INTO "transactions" VALUES(5,1,1,'up-tx-006',-120000,'USD','debit','2026-10-03','RENT EXAMPLE APARTMENTS',NULL,'{"2":-120000}','rule','{}',1797488584);
INSERT INTO "transactions" VALUES(6,1,1,'up-tx-007',-30000,'USD','debit','2026-10-15','TRANSFER TO GOALS SAVINGS',NULL,'{}',NULL,'{}',1797488584);
INSERT INTO "transactions" VALUES(7,1,1,'up-tx-009',250000,'USD','credit','2026-11-01','PAYROLL EXAMPLE EMPLOYER',NULL,'{"1":250000}','rule','{}',1797488584);
INSERT INTO "transactions" VALUES(8,1,1,'up-tx-010',-120000,'USD','debit','2026-11-03','RENT EXAMPLE APARTMENTS',NULL,'{"2":-120000}','rule','{}',1797488584);
INSERT INTO "transactions" VALUES(9,1,1,'up-tx-011',-30000,'USD','debit','2026-11-15','TRANSFER TO GOALS SAVINGS',NULL,'{}',NULL,'{}',1797488584);
INSERT INTO "transactions" VALUES(10,1,1,'up-tx-013',-65000,'USD','debit','2026-10-20','EXAMPLE CARD PAYMENT',NULL,'{}',NULL,'{}',1797488584);
INSERT INTO "transactions" VALUES(11,1,1,'up-tx-024',-10000,'USD','debit','2026-11-16','TRANSFER TO RAINY DAY SAVINGS',NULL,'{}',NULL,'{}',1797488584);
INSERT INTO "transactions" VALUES(12,1,2,'up-tx-004',30000,'USD','credit','2026-09-15','TRANSFER FROM CHECKING',NULL,'{}',NULL,'{}',1797488584);
INSERT INTO "transactions" VALUES(13,1,2,'up-tx-008',30000,'USD','credit','2026-10-15','TRANSFER FROM CHECKING',NULL,'{}',NULL,'{}',1797488584);
INSERT INTO "transactions" VALUES(14,1,2,'up-tx-012',30000,'USD','credit','2026-11-15','TRANSFER FROM CHECKING',NULL,'{}',NULL,'{}',1797488584);
INSERT INTO "transactions" VALUES(15,1,3,'up-tx-014',65000,'USD','credit','2026-10-20','PAYMENT THANK YOU',NULL,'{}',NULL,'{}',1797488584);
INSERT INTO "transactions" VALUES(16,1,3,'up-tx-015',-8412,'USD','debit','2026-09-05','CORNER GROCER',NULL,'{"3": -8412}','user','{}',1797488584);
INSERT INTO "transactions" VALUES(17,1,3,'up-tx-016',-9140,'USD','debit','2026-09-19','CORNER GROCER',NULL,'{"3":-9140}','rule','{}',1797488584);
INSERT INTO "transactions" VALUES(18,1,3,'up-tx-017',-7703,'USD','debit','2026-10-07','CORNER GROCER',NULL,'{"3":-7703}','rule','{}',1797488584);
INSERT INTO "transactions" VALUES(19,1,3,'up-tx-018',-10255,'USD','debit','2026-11-04','CORNER GROCER',NULL,'{"3":-10255}','rule','{}',1797488584);
INSERT INTO "transactions" VALUES(20,1,3,'up-tx-019',-3250,'USD','debit','2026-09-12','NOODLE HOUSE',NULL,'{"4": -3250}','user','{}',1797488584);
INSERT INTO "transactions" VALUES(21,1,3,'up-tx-020',-4100,'USD','debit','2026-10-14','NOODLE HOUSE',NULL,'{"4":-4100}','rule','{}',1797488584);
INSERT INTO "transactions" VALUES(22,1,3,'up-tx-021',-2875,'USD','debit','2026-11-18','NOODLE HOUSE',NULL,'{"4":-2875}','rule','{}',1797488584);
INSERT INTO "transactions" VALUES(23,1,3,'up-tx-022',-21033,'USD','debit','2026-10-09','WAREHOUSE CLUB',NULL,'{"3": -14723, "5": -6310}','user','{}',1797488584);
INSERT INTO "transactions" VALUES(24,1,3,'up-tx-023',-1999,'USD','debit','2026-11-21','STREAMING EXAMPLE',NULL,'{}',NULL,'{}',1797488584);
INSERT INTO "transactions" VALUES(25,1,3,'up-tx-026',-6000,'USD','debit','2026-10-02','SHOE OUTLET',NULL,'{}',NULL,'{}',1797488584);
INSERT INTO "transactions" VALUES(26,1,3,'up-tx-027',6000,'USD','credit','2026-10-10','SHOE OUTLET',NULL,'{}',NULL,'{}',1797488584);
INSERT INTO "transactions" VALUES(27,1,4,'up-tx-025',10000,'USD','credit','2026-11-16','TRANSFER FROM CHECKING',NULL,'{}',NULL,'{}',1797488584);
CREATE TABLE transfers (
  id                     INTEGER PRIMARY KEY,
  user_id                INTEGER NOT NULL REFERENCES users(id),
  debit_transaction_id   INTEGER NOT NULL UNIQUE REFERENCES transactions(id),
  credit_transaction_id  INTEGER NOT NULL UNIQUE REFERENCES transactions(id),
  transfer_amount_cents  INTEGER NOT NULL,    -- must equal both legs' unsigned amount
  transfer_date          TEXT NOT NULL,
  description            TEXT,
  matched_by             TEXT NOT NULL CHECK (matched_by IN ('rule', 'user')),
  meta                   TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(meta)),
  created_at             INTEGER NOT NULL
) STRICT;
INSERT INTO "transfers" VALUES(1,1,3,12,30000,'2026-09-15',NULL,'rule','{}',1797488584);
INSERT INTO "transfers" VALUES(2,1,6,13,30000,'2026-10-15',NULL,'rule','{}',1797488584);
INSERT INTO "transfers" VALUES(3,1,9,14,30000,'2026-11-15',NULL,'rule','{}',1797488584);
INSERT INTO "transfers" VALUES(4,1,10,15,65000,'2026-10-20',NULL,'rule','{}',1797488584);
INSERT INTO "transfers" VALUES(5,1,11,27,10000,'2026-11-16',NULL,'rule','{}',1797488584);
INSERT INTO "transfers" VALUES(6,1,25,26,6000,'2026-10-10',NULL,'user','{}',1797488584);
CREATE TABLE users (
  id             INTEGER PRIMARY KEY,
  username       TEXT NOT NULL UNIQUE,
  simplefin_hash TEXT,                      -- hash of the SimpleFIN access URL; never the URL itself
  meta           TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(meta)),
  created_at     INTEGER NOT NULL
) STRICT;
INSERT INTO "users" VALUES(1,'me',NULL,'{}',1797488584);
CREATE TRIGGER liabilities_require_liability_type
BEFORE INSERT ON liabilities
WHEN NOT EXISTS (
  SELECT 1 FROM accounts WHERE id = NEW.account_id AND account_type = 'liability'
)
BEGIN
  SELECT RAISE(ABORT, 'liabilities.account_id must reference an accounts row with account_type = liability');
END;
CREATE INDEX tx_posted ON transactions(posted_on);
CREATE VIEW activity AS
SELECT t.*
FROM transactions t
WHERE t.id NOT IN (SELECT debit_transaction_id FROM transfers)
  AND t.id NOT IN (SELECT credit_transaction_id FROM transfers);
CREATE TRIGGER transfers_must_balance
BEFORE INSERT ON transfers
WHEN NOT EXISTS (
  SELECT 1
  FROM transactions d, transactions c
  WHERE d.id = NEW.debit_transaction_id
    AND c.id = NEW.credit_transaction_id
    AND d.user_id = NEW.user_id AND c.user_id = NEW.user_id
    AND d.currency = c.currency
    AND d.amount_cents < 0
    AND d.amount_cents + c.amount_cents = 0
    AND -d.amount_cents = NEW.transfer_amount_cents
)
BEGIN
  SELECT RAISE(ABORT, 'transfer legs must be an equal debit and credit in one currency, matching transfer_amount_cents');
END;
CREATE TRIGGER transfers_cannot_be_updated
BEFORE UPDATE ON transfers
BEGIN
  SELECT RAISE(ABORT, 'unlink the pair before linking another');
END;
CREATE TRIGGER assets_require_asset_type
BEFORE INSERT ON assets
WHEN NOT EXISTS (
  SELECT 1 FROM accounts WHERE id = NEW.account_id AND account_type = 'asset'
)
BEGIN
  SELECT RAISE(ABORT, 'assets.account_id must reference an accounts row with account_type = asset');
END;
CREATE TRIGGER assets_goal_home_keeps_its_job
BEFORE UPDATE OF asset_type ON assets
WHEN NEW.asset_type != 'targeted'
  AND EXISTS (
    SELECT 1 FROM categories WHERE account_id = OLD.account_id AND completed_on IS NULL
  )
BEGIN
  SELECT RAISE(ABORT, 'this account holds goals; move them before changing its job');
END;
CREATE TRIGGER assets_goal_home_stays_an_asset
BEFORE DELETE ON assets
WHEN EXISTS (
  SELECT 1 FROM categories WHERE account_id = OLD.account_id AND completed_on IS NULL
)
BEGIN
  SELECT RAISE(ABORT, 'this account holds goals; move them before changing its job');
END;
CREATE TRIGGER categories_schedule_on_insert
BEFORE INSERT ON categories
WHEN NOT (
  (NEW.budget_cents IS NULL AND NEW.schedule IS NULL AND NEW.period_months IS NULL
     AND NEW.target_on IS NULL AND NEW.ends_on IS NULL)
  OR (NEW.budget_cents IS NOT NULL AND NEW.schedule = 'once'
     AND (NEW.target_on IS NOT NULL OR NEW.kind = 'savings')
     AND NEW.period_months IS NULL AND NEW.ends_on IS NULL)
  OR (NEW.budget_cents IS NOT NULL AND NEW.schedule = 'recurring' AND NEW.period_months IS NOT NULL
     AND NEW.target_on IS NULL)
)
BEGIN
  SELECT RAISE(ABORT, 'a one-time amount needs target_on (a savings goal may go without); a recurring one needs period_months; no amount means no schedule');
END;
CREATE TRIGGER categories_schedule_on_update
BEFORE UPDATE ON categories
WHEN NOT (
  (NEW.budget_cents IS NULL AND NEW.schedule IS NULL AND NEW.period_months IS NULL
     AND NEW.target_on IS NULL AND NEW.ends_on IS NULL)
  OR (NEW.budget_cents IS NOT NULL AND NEW.schedule = 'once'
     AND (NEW.target_on IS NOT NULL OR NEW.kind = 'savings')
     AND NEW.period_months IS NULL AND NEW.ends_on IS NULL)
  OR (NEW.budget_cents IS NOT NULL AND NEW.schedule = 'recurring' AND NEW.period_months IS NOT NULL
     AND NEW.target_on IS NULL)
)
BEGIN
  SELECT RAISE(ABORT, 'a one-time amount needs target_on (a savings goal may go without); a recurring one needs period_months; no amount means no schedule');
END;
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
CREATE TRIGGER categories_goal_rules_on_insert
BEFORE INSERT ON categories
BEGIN
  SELECT RAISE(ABORT, 'a goal is a savings category with an amount, a level, an account and a place in line')
  WHERE NEW.is_milestone = 0 AND NOT (
    (NEW.account_id IS NULL AND NEW.goal_level IS NULL AND NEW.fill_order IS NULL
       AND NEW.completed_on IS NULL)
    OR (NEW.account_id IS NOT NULL AND NEW.goal_level IS NOT NULL AND NEW.fill_order IS NOT NULL
       AND NEW.kind = 'savings'
       AND (NEW.budget_cents IS NOT NULL
            OR (NEW.goal_level = 'critical' AND NEW.milestone_id IS NOT NULL)))
  );
  SELECT RAISE(ABORT, 'goals live only in targeted savings accounts')
  WHERE NEW.account_id IS NOT NULL AND NEW.completed_on IS NULL
    AND NOT EXISTS (
      SELECT 1 FROM assets WHERE account_id = NEW.account_id AND asset_type = 'targeted'
    );
  SELECT RAISE(ABORT, 'a critical goal needs a targeted savings account to itself')
  WHERE NEW.account_id IS NOT NULL AND NEW.completed_on IS NULL
    AND EXISTS (
      SELECT 1 FROM categories c
      WHERE c.account_id = NEW.account_id AND c.completed_on IS NULL AND c.id IS NOT NEW.id
        AND (NEW.goal_level = 'critical' OR c.goal_level = 'critical')
    );
  SELECT RAISE(ABORT, 'a milestone is a savings category with an amount; its accounts are its goals')
  WHERE NEW.is_milestone = 1 AND NOT (
    NEW.kind = 'savings' AND NEW.budget_cents IS NOT NULL
    AND NEW.account_id IS NULL AND NEW.goal_level IS NULL AND NEW.fill_order IS NULL
  );
  SELECT RAISE(ABORT, 'only a critical goal can belong to a milestone')
  WHERE NEW.milestone_id IS NOT NULL AND NEW.goal_level IS NOT 'critical';
  SELECT RAISE(ABORT, 'a goal can belong only to an open milestone of its own')
  WHERE NEW.milestone_id IS NOT NULL AND NEW.completed_on IS NULL
    AND NOT EXISTS (
      SELECT 1 FROM categories m
      WHERE m.id = NEW.milestone_id AND m.is_milestone = 1 AND m.user_id = NEW.user_id
        AND m.completed_on IS NULL
    );
END;
CREATE TRIGGER categories_goal_rules_on_update
BEFORE UPDATE ON categories
BEGIN
  SELECT RAISE(ABORT, 'a goal is a savings category with an amount, a level, an account and a place in line')
  WHERE NEW.is_milestone = 0 AND NOT (
    (NEW.account_id IS NULL AND NEW.goal_level IS NULL AND NEW.fill_order IS NULL
       AND NEW.completed_on IS NULL)
    OR (NEW.account_id IS NOT NULL AND NEW.goal_level IS NOT NULL AND NEW.fill_order IS NOT NULL
       AND NEW.kind = 'savings'
       AND (NEW.budget_cents IS NOT NULL
            OR (NEW.goal_level = 'critical' AND NEW.milestone_id IS NOT NULL)))
  );
  SELECT RAISE(ABORT, 'goals live only in targeted savings accounts')
  WHERE NEW.account_id IS NOT NULL AND NEW.completed_on IS NULL
    AND NOT EXISTS (
      SELECT 1 FROM assets WHERE account_id = NEW.account_id AND asset_type = 'targeted'
    );
  SELECT RAISE(ABORT, 'a critical goal needs a targeted savings account to itself')
  WHERE NEW.account_id IS NOT NULL AND NEW.completed_on IS NULL
    AND EXISTS (
      SELECT 1 FROM categories c
      WHERE c.account_id = NEW.account_id AND c.completed_on IS NULL AND c.id IS NOT NEW.id
        AND (NEW.goal_level = 'critical' OR c.goal_level = 'critical')
    );
  SELECT RAISE(ABORT, 'a milestone is a savings category with an amount; its accounts are its goals')
  WHERE NEW.is_milestone = 1 AND NOT (
    NEW.kind = 'savings' AND NEW.budget_cents IS NOT NULL
    AND NEW.account_id IS NULL AND NEW.goal_level IS NULL AND NEW.fill_order IS NULL
  );
  SELECT RAISE(ABORT, 'only a critical goal can belong to a milestone')
  WHERE NEW.milestone_id IS NOT NULL AND NEW.goal_level IS NOT 'critical';
  SELECT RAISE(ABORT, 'a goal can belong only to an open milestone of its own')
  WHERE NEW.milestone_id IS NOT NULL AND NEW.completed_on IS NULL
    AND NOT EXISTS (
      SELECT 1 FROM categories m
      WHERE m.id = NEW.milestone_id AND m.is_milestone = 1 AND m.user_id = NEW.user_id
        AND m.completed_on IS NULL
    );
  -- A milestone keeps being one while goals belong to it, and its goals
  -- are completed with it, never left open under a completed milestone.
  SELECT RAISE(ABORT, 'this milestone holds goal accounts; move them before changing it')
  WHERE OLD.is_milestone = 1 AND NEW.is_milestone = 0
    AND EXISTS (SELECT 1 FROM categories WHERE milestone_id = OLD.id);
  SELECT RAISE(ABORT, 'complete a milestone''s goals together with it')
  WHERE NEW.is_milestone = 1 AND NEW.completed_on IS NOT NULL
    AND EXISTS (
      SELECT 1 FROM categories WHERE milestone_id = NEW.id AND completed_on IS NULL
    );
END;
CREATE TRIGGER categories_milestone_keeps_its_goals
BEFORE DELETE ON categories
WHEN EXISTS (SELECT 1 FROM categories WHERE milestone_id = OLD.id)
BEGIN
  SELECT RAISE(ABORT, 'this milestone holds goal accounts; move or remove them first');
END;
COMMIT;
