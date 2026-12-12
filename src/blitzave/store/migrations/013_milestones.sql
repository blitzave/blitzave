-- Milestones (maintainer call, 2026-12-02).
--
-- A milestone is one big target, like Retirement $1.2M or Emergency $20k,
-- that owns one or more goal accounts outright (a 401k, an IRA, a brokerage
-- account, a high-yield savings account). Each account it owns holds one
-- critical goal that belongs to the milestone: its child. So the critical
-- rule from 009 holds as it is: nothing else lives in a child's account.
--
--   milestone  a savings category with an amount (its target) and no account
--              of its own. Its progress is what its children hold together.
--   child      a critical goal with milestone_id set. Its own amount is
--              optional: it's there to help the user balance the accounts,
--              never needed for the sum.
--
-- Regular goals are untouched: they still share accounts and fill in line,
-- and never belong to a milestone. A standalone critical goal still needs
-- its amount, exactly as before.

-- 1. Which rows are milestones, and which milestone a child belongs to.
ALTER TABLE categories ADD COLUMN is_milestone INTEGER NOT NULL DEFAULT 0
  CHECK (is_milestone IN (0, 1));
ALTER TABLE categories ADD COLUMN milestone_id INTEGER REFERENCES categories(id);

-- 2. 009's goal rules, made again. The shape check now lets a child go
--    without an amount and leaves milestones to their own check; the
--    targeted-only and critical rules are the same as 009's, word for word.
--    Then the new rules: what a milestone looks like, and who can join one.
DROP TRIGGER categories_goal_rules_on_insert;
DROP TRIGGER categories_goal_rules_on_update;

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

-- 3. A milestone can't be deleted while goals belong to it, open or
--    completed: move or remove its accounts first.
CREATE TRIGGER categories_milestone_keeps_its_goals
BEFORE DELETE ON categories
WHEN EXISTS (SELECT 1 FROM categories WHERE milestone_id = OLD.id)
BEGIN
  SELECT RAISE(ABORT, 'this milestone holds goal accounts; move or remove them first');
END;
