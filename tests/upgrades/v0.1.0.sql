PRAGMA user_version = 6;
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
INSERT INTO "accounts" VALUES(1,1,'asset','1111','simplefin','up-chk-1111','{"name": "Everyday Checking ...1111", "account_number_source": "name"}');
INSERT INTO "accounts" VALUES(2,1,'asset','2222','simplefin','up-sav-2222','{"name": "Goals Savings ...2222", "account_number_source": "name"}');
INSERT INTO "accounts" VALUES(3,1,'liability','3333','simplefin','up-cc-3333','{"name": "Rewards Card ...3333", "account_number_source": "name"}');
INSERT INTO "accounts" VALUES(4,1,'asset','4444','simplefin','up-sav-4444','{"name": "Rainy Day Savings ...4444", "account_number_source": "name"}');
CREATE TABLE assets (                        -- checking and savings
  account_id INTEGER PRIMARY KEY REFERENCES accounts(id),
  bank_name  TEXT NOT NULL,
  asset_type TEXT NOT NULL CHECK (asset_type IN ('checking', 'savings'))
) STRICT;
INSERT INTO "assets" VALUES(1,'Example Credit Union','checking');
INSERT INTO "assets" VALUES(2,'Example Credit Union','savings');
INSERT INTO "assets" VALUES(4,'Example Credit Union','savings');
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
  CHECK (budget_cents IS NULL OR budget_cents > 0),
  -- 'savings' covers money moved to or from the user's own unlinked accounts
  UNIQUE (user_id, name)
) STRICT;
INSERT INTO "categories" VALUES(1,1,'Paycheck','income',NULL);
INSERT INTO "categories" VALUES(2,1,'Rent','expense',120000);
INSERT INTO "categories" VALUES(3,1,'Groceries','expense',40000);
INSERT INTO "categories" VALUES(4,1,'Dining','expense',12000);
INSERT INTO "categories" VALUES(5,1,'Household','expense',NULL);
CREATE TABLE category_rules (
  id          INTEGER PRIMARY KEY,
  user_id     INTEGER NOT NULL REFERENCES users(id),
  match_key   TEXT NOT NULL CHECK (match_key <> ''),  -- normalize_description(description)
  description TEXT NOT NULL,                -- the transaction description the rule was made from
  category_id INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
  created_at  INTEGER NOT NULL,             -- unix seconds
  UNIQUE (user_id, match_key)
) STRICT;
INSERT INTO "category_rules" VALUES(1,1,'payroll example employer','PAYROLL EXAMPLE EMPLOYER',1,1797488621);
INSERT INTO "category_rules" VALUES(2,1,'rent example apartments','RENT EXAMPLE APARTMENTS',2,1797488621);
INSERT INTO "category_rules" VALUES(3,1,'corner grocer','CORNER GROCER',3,1797488621);
INSERT INTO "category_rules" VALUES(4,1,'noodle house','NOODLE HOUSE',4,1797488621);
CREATE TABLE job_runs (
  job         TEXT PRIMARY KEY,
  last_ok_at  INTEGER,
  watermark   TEXT                          -- e.g. last ingested date
) STRICT;
INSERT INTO "job_runs" VALUES('ingest',1797488621,'2026-12-17');
CREATE TABLE liabilities (                   -- credit cards today; loans modeled, not ingested
  account_id     INTEGER PRIMARY KEY REFERENCES accounts(id),
  issuer_name    TEXT NOT NULL,
  liability_type TEXT NOT NULL CHECK (liability_type IN ('credit_card', 'loan'))
) STRICT;
INSERT INTO "liabilities" VALUES(3,'Example Card Co','credit_card');
CREATE TABLE refunds (
  id                     INTEGER PRIMARY KEY,
  user_id                INTEGER NOT NULL REFERENCES users(id),
  debit_transaction_id   INTEGER NOT NULL UNIQUE REFERENCES transactions(id),
  credit_transaction_id  INTEGER NOT NULL UNIQUE REFERENCES transactions(id),
  created_at             INTEGER NOT NULL
) STRICT;
INSERT INTO "refunds" VALUES(1,1,25,26,1797488621);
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
INSERT INTO "transactions" VALUES(1,1,1,'up-tx-001',250000,'USD','credit','2026-09-01','PAYROLL EXAMPLE EMPLOYER',NULL,'{"1": 1.0}','user','{}',1797488621);
INSERT INTO "transactions" VALUES(2,1,1,'up-tx-002',-120000,'USD','debit','2026-09-03','RENT EXAMPLE APARTMENTS',NULL,'{"2": 1.0}','user','{}',1797488621);
INSERT INTO "transactions" VALUES(3,1,1,'up-tx-003',-30000,'USD','debit','2026-09-15','TRANSFER TO GOALS SAVINGS',NULL,'{}',NULL,'{}',1797488621);
INSERT INTO "transactions" VALUES(4,1,1,'up-tx-005',250000,'USD','credit','2026-10-01','PAYROLL EXAMPLE EMPLOYER',NULL,'{"1": 1.0}','rule','{}',1797488621);
INSERT INTO "transactions" VALUES(5,1,1,'up-tx-006',-120000,'USD','debit','2026-10-03','RENT EXAMPLE APARTMENTS',NULL,'{"2": 1.0}','rule','{}',1797488621);
INSERT INTO "transactions" VALUES(6,1,1,'up-tx-007',-30000,'USD','debit','2026-10-15','TRANSFER TO GOALS SAVINGS',NULL,'{}',NULL,'{}',1797488621);
INSERT INTO "transactions" VALUES(7,1,1,'up-tx-009',250000,'USD','credit','2026-11-01','PAYROLL EXAMPLE EMPLOYER',NULL,'{"1": 1.0}','rule','{}',1797488621);
INSERT INTO "transactions" VALUES(8,1,1,'up-tx-010',-120000,'USD','debit','2026-11-03','RENT EXAMPLE APARTMENTS',NULL,'{"2": 1.0}','rule','{}',1797488621);
INSERT INTO "transactions" VALUES(9,1,1,'up-tx-011',-30000,'USD','debit','2026-11-15','TRANSFER TO GOALS SAVINGS',NULL,'{}',NULL,'{}',1797488621);
INSERT INTO "transactions" VALUES(10,1,1,'up-tx-013',-65000,'USD','debit','2026-10-20','EXAMPLE CARD PAYMENT',NULL,'{}',NULL,'{}',1797488621);
INSERT INTO "transactions" VALUES(11,1,1,'up-tx-024',-10000,'USD','debit','2026-11-16','TRANSFER TO RAINY DAY SAVINGS',NULL,'{}',NULL,'{}',1797488621);
INSERT INTO "transactions" VALUES(12,1,2,'up-tx-004',30000,'USD','credit','2026-09-15','TRANSFER FROM CHECKING',NULL,'{}',NULL,'{}',1797488621);
INSERT INTO "transactions" VALUES(13,1,2,'up-tx-008',30000,'USD','credit','2026-10-15','TRANSFER FROM CHECKING',NULL,'{}',NULL,'{}',1797488621);
INSERT INTO "transactions" VALUES(14,1,2,'up-tx-012',30000,'USD','credit','2026-11-15','TRANSFER FROM CHECKING',NULL,'{}',NULL,'{}',1797488621);
INSERT INTO "transactions" VALUES(15,1,3,'up-tx-014',65000,'USD','credit','2026-10-20','PAYMENT THANK YOU',NULL,'{}',NULL,'{}',1797488621);
INSERT INTO "transactions" VALUES(16,1,3,'up-tx-015',-8412,'USD','debit','2026-09-05','CORNER GROCER',NULL,'{"3": 1.0}','user','{}',1797488621);
INSERT INTO "transactions" VALUES(17,1,3,'up-tx-016',-9140,'USD','debit','2026-09-19','CORNER GROCER',NULL,'{"3": 1.0}','rule','{}',1797488621);
INSERT INTO "transactions" VALUES(18,1,3,'up-tx-017',-7703,'USD','debit','2026-10-07','CORNER GROCER',NULL,'{"3": 1.0}','rule','{}',1797488621);
INSERT INTO "transactions" VALUES(19,1,3,'up-tx-018',-10255,'USD','debit','2026-11-04','CORNER GROCER',NULL,'{"3": 1.0}','rule','{}',1797488621);
INSERT INTO "transactions" VALUES(20,1,3,'up-tx-019',-3250,'USD','debit','2026-09-12','NOODLE HOUSE',NULL,'{"4": 1.0}','user','{}',1797488621);
INSERT INTO "transactions" VALUES(21,1,3,'up-tx-020',-4100,'USD','debit','2026-10-14','NOODLE HOUSE',NULL,'{"4": 1.0}','rule','{}',1797488621);
INSERT INTO "transactions" VALUES(22,1,3,'up-tx-021',-2875,'USD','debit','2026-11-18','NOODLE HOUSE',NULL,'{"4": 1.0}','rule','{}',1797488621);
INSERT INTO "transactions" VALUES(23,1,3,'up-tx-022',-21033,'USD','debit','2026-10-09','WAREHOUSE CLUB',NULL,'{"3": 0.7, "5": 0.3}','user','{}',1797488621);
INSERT INTO "transactions" VALUES(24,1,3,'up-tx-023',-1999,'USD','debit','2026-11-21','STREAMING EXAMPLE',NULL,'{}',NULL,'{}',1797488621);
INSERT INTO "transactions" VALUES(25,1,3,'up-tx-026',-6000,'USD','debit','2026-10-02','SHOE OUTLET',NULL,'{}',NULL,'{}',1797488621);
INSERT INTO "transactions" VALUES(26,1,3,'up-tx-027',6000,'USD','credit','2026-10-10','SHOE OUTLET',NULL,'{}',NULL,'{}',1797488621);
INSERT INTO "transactions" VALUES(27,1,4,'up-tx-025',10000,'USD','credit','2026-11-16','TRANSFER FROM CHECKING',NULL,'{}',NULL,'{}',1797488621);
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
INSERT INTO "transfers" VALUES(1,1,3,12,30000,'2026-09-15',NULL,'user','{}',1797488621);
INSERT INTO "transfers" VALUES(2,1,6,13,30000,'2026-10-15',NULL,'user','{}',1797488621);
INSERT INTO "transfers" VALUES(3,1,9,14,30000,'2026-11-15',NULL,'user','{}',1797488621);
INSERT INTO "transfers" VALUES(4,1,10,15,65000,'2026-10-20',NULL,'user','{}',1797488621);
INSERT INTO "transfers" VALUES(5,1,11,27,10000,'2026-11-16',NULL,'user','{}',1797488621);
CREATE TABLE users (
  id             INTEGER PRIMARY KEY,
  username       TEXT NOT NULL UNIQUE,
  simplefin_hash TEXT,                      -- hash of the SimpleFIN access URL; never the URL itself
  meta           TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(meta)),
  created_at     INTEGER NOT NULL
) STRICT;
INSERT INTO "users" VALUES(1,'me',NULL,'{}',1797488621);
CREATE TRIGGER assets_require_asset_type
BEFORE INSERT ON assets
WHEN NOT EXISTS (
  SELECT 1 FROM accounts WHERE id = NEW.account_id AND account_type = 'asset'
)
BEGIN
  SELECT RAISE(ABORT, 'assets.account_id must reference an accounts row with account_type = asset');
END;
CREATE TRIGGER liabilities_require_liability_type
BEFORE INSERT ON liabilities
WHEN NOT EXISTS (
  SELECT 1 FROM accounts WHERE id = NEW.account_id AND account_type = 'liability'
)
BEGIN
  SELECT RAISE(ABORT, 'liabilities.account_id must reference an accounts row with account_type = liability');
END;
CREATE INDEX tx_posted ON transactions(posted_on);
CREATE TRIGGER transfers_must_balance
BEFORE INSERT ON transfers
WHEN NOT EXISTS (
  SELECT 1
  FROM transactions d, transactions c
  WHERE d.id = NEW.debit_transaction_id
    AND c.id = NEW.credit_transaction_id
    AND d.amount_cents < 0
    AND d.amount_cents + c.amount_cents = 0
    AND d.account_id <> c.account_id
    AND -d.amount_cents = NEW.transfer_amount_cents
)
BEGIN
  SELECT RAISE(ABORT, 'transfer legs must be an equal debit and credit in two accounts, matching transfer_amount_cents');
END;
CREATE VIEW activity AS
SELECT t.*
FROM transactions t
WHERE t.id NOT IN (SELECT debit_transaction_id FROM transfers)
  AND t.id NOT IN (SELECT credit_transaction_id FROM transfers);
CREATE TRIGGER refunds_require_valid_pair
BEFORE INSERT ON refunds
WHEN NOT EXISTS (
  SELECT 1 FROM transactions d, transactions c
  WHERE d.id = NEW.debit_transaction_id
    AND c.id = NEW.credit_transaction_id
    AND d.user_id = NEW.user_id AND c.user_id = NEW.user_id
    AND d.account_id = c.account_id
    AND d.currency = c.currency
    AND d.amount_cents < 0 AND c.amount_cents > 0
    AND c.amount_cents <= -d.amount_cents
)
BEGIN
  SELECT RAISE(ABORT, 'refund requires a charge and a positive credit no larger than the charge, in the same account and currency');
END;
CREATE TRIGGER refunds_exclude_transfers
BEFORE INSERT ON refunds
WHEN EXISTS (
  SELECT 1 FROM transfers
  WHERE debit_transaction_id IN (NEW.debit_transaction_id, NEW.credit_transaction_id)
     OR credit_transaction_id IN (NEW.debit_transaction_id, NEW.credit_transaction_id)
)
BEGIN
  SELECT RAISE(ABORT, 'a transfer leg cannot also be linked as a refund');
END;
CREATE TRIGGER transfers_exclude_refunds
BEFORE INSERT ON transfers
WHEN EXISTS (
  SELECT 1 FROM refunds
  WHERE debit_transaction_id IN (NEW.debit_transaction_id, NEW.credit_transaction_id)
     OR credit_transaction_id IN (NEW.debit_transaction_id, NEW.credit_transaction_id)
)
BEGIN
  SELECT RAISE(ABORT, 'a refund transaction cannot also be a transfer leg');
END;
CREATE TRIGGER refunds_cannot_be_updated
BEFORE UPDATE ON refunds
BEGIN
  SELECT RAISE(ABORT, 'unlink the refund before linking another pair');
END;
COMMIT;
