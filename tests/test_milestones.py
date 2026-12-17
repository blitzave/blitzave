"""Migration 013: milestones. A milestone is one target that owns goal
accounts outright; each account holds one critical goal that belongs to it.
The critical rule from 009 still holds, and regular goals are untouched."""

import sqlite3
from datetime import date

import pytest
from fastapi.testclient import TestClient

from blitzave.__main__ import URL
from blitzave.api.app import create_app
from blitzave.refine.goals import fill, goal_questions, milestones, savings_by_account
from blitzave.refine.home import newly_reached, pick
from blitzave.refine.savings import (
    add_months,
    goal_trajectories,
    milestone_trajectories,
    month_key,
)
from blitzave.sources.base import AccountRow, BalanceRow, TxRow
from blitzave.store import categories, db, export, ingest, users

TODAY = date(2026, 12, 2)


# --- the database's rules ---------------------------------------------------------


@pytest.fixture
def conn(tmp_path):
    conn = sqlite3.connect(tmp_path / "direct.db")
    conn.execute("PRAGMA foreign_keys = ON")
    db.migrate(conn)
    user_id = users.get_or_create_user(conn)
    for external_id, number in [("A1", "1111"), ("A2", "2222"), ("A3", "3333")]:
        ingest.upsert_account(conn, user_id, AccountRow(
            external_id=external_id, account_type="asset", account_number=number,
            bank_name="Ally", asset_type="targeted"))
    conn.execute("INSERT INTO users (id, username, created_at) VALUES (2, 'someone else', 0)")
    conn.commit()
    yield conn
    conn.close()


def _insert(conn, name, *, user_id=1, budget=None, level=None, account=None, place=None,
            milestone=None, is_milestone=0, completed_on=None, kind="savings"):
    plan = ("once", None) if budget is not None else (None, None)
    cursor = conn.execute(
        "INSERT INTO categories (user_id, name, kind, budget_cents, schedule, target_on,"
        " goal_level, account_id, fill_order, milestone_id, is_milestone, completed_on)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (user_id, name, kind, budget, *plan, level, account, place, milestone, is_milestone,
         completed_on))
    return cursor.lastrowid


def test_a_milestone_is_a_savings_target_with_no_account_of_its_own(conn):
    assert _insert(conn, "Retirement", budget=120000000, is_milestone=1)
    for bad in (
        {"budget": None},  # no target
        {"budget": 100, "kind": "expense"},
        {"budget": 100, "level": "critical", "account": 1, "place": 1},
    ):
        with pytest.raises(sqlite3.IntegrityError, match="a milestone is a savings category"):
            _insert(conn, "Bad", is_milestone=1, **bad)


def test_a_child_is_a_critical_goal_and_may_go_without_an_amount(conn):
    m = _insert(conn, "Retirement", budget=120000000, is_milestone=1)
    assert _insert(conn, "401k", level="critical", account=1, place=1, milestone=m)
    assert _insert(conn, "IRA", budget=5000, level="critical", account=2, place=1, milestone=m)
    # A standalone critical goal still needs its amount, as before.
    with pytest.raises(sqlite3.IntegrityError, match="a goal is a savings category"):
        _insert(conn, "Fund", level="critical", account=3, place=1)


@pytest.mark.parametrize("shape", [
    {"budget": 500, "level": "regular", "account": 3, "place": 1},  # a regular goal
    {"budget": 500},  # not a goal at all
])
def test_only_a_critical_goal_belongs_to_a_milestone(conn, shape):
    m = _insert(conn, "Retirement", budget=120000000, is_milestone=1)
    with pytest.raises(sqlite3.IntegrityError, match="only a critical goal"):
        _insert(conn, "Bad", milestone=m, **shape)


def test_milestones_dont_nest(conn):
    m = _insert(conn, "Retirement", budget=120000000, is_milestone=1)
    with pytest.raises(sqlite3.IntegrityError):
        _insert(conn, "Early retirement", budget=500, is_milestone=1, milestone=m)


def test_a_child_joins_only_an_open_milestone_of_its_own_user(conn):
    plain = _insert(conn, "Travel", budget=500)
    theirs = _insert(conn, "Their retirement", user_id=2, budget=100, is_milestone=1)
    done = _insert(conn, "Old target", budget=100, is_milestone=1, completed_on="2026-11-01")
    for target in (plain, theirs, done, 9999):
        with pytest.raises(sqlite3.IntegrityError, match="open milestone of its own"):
            _insert(conn, "401k", level="critical", account=1, place=1, milestone=target)


def test_the_critical_rule_still_keeps_a_childs_account_to_itself(conn):
    m = _insert(conn, "Retirement", budget=120000000, is_milestone=1)
    _insert(conn, "401k", level="critical", account=1, place=1, milestone=m)
    for level, milestone in (("regular", None), ("critical", None), ("critical", m)):
        with pytest.raises(sqlite3.IntegrityError, match="to itself"):
            _insert(conn, "Squatter", budget=500, level=level, account=1, place=2,
                    milestone=milestone)


def test_a_milestone_keeps_its_goals_until_they_leave(conn):
    m = _insert(conn, "Retirement", budget=120000000, is_milestone=1)
    child = _insert(conn, "401k", level="critical", account=1, place=1, milestone=m)
    with pytest.raises(sqlite3.IntegrityError, match="holds goal accounts"):
        conn.execute("DELETE FROM categories WHERE id = ?", (m,))
    with pytest.raises(sqlite3.IntegrityError, match="holds goal accounts"):
        conn.execute("UPDATE categories SET is_milestone = 0, budget_cents = NULL,"
                     " schedule = NULL WHERE id = ?", (m,))
    # Completed on its own, its goal would be left open under it.
    with pytest.raises(sqlite3.IntegrityError, match="together with it"):
        conn.execute("UPDATE categories SET completed_on = '2026-12-01' WHERE id = ?", (m,))
    conn.execute("UPDATE categories SET completed_on = '2026-12-01' WHERE id = ?", (child,))
    conn.execute("UPDATE categories SET completed_on = '2026-12-01' WHERE id = ?", (m,))


# --- the math, pure ---------------------------------------------------------------


def _child(goal_id, name, account, amount=None, milestone=10):
    return {"id": goal_id, "name": name, "budget_cents": amount, "goal_level": "critical",
            "account_id": account, "fill_order": 1, "completed_on": None,
            "milestone_id": milestone, "schedule": None if amount is None else "once",
            "target_on": None}


def _account(account_id, balance):
    return {"id": account_id, "name": f"Account {account_id}",
            "simplefin_name": f"Savings {account_id}", "bank_name": "Ally",
            "account_number": "0000", "asset_type": "targeted", "balance_cents": balance,
            "balance_as_of": "2026-12-01", "account_type": "asset"}


def _milestone(milestone_id=10, amount=100000, name="Retirement", completed_on=None):
    return {"id": milestone_id, "name": name, "budget_cents": amount, "is_milestone": True,
            "goal_level": None, "account_id": None, "fill_order": None,
            "completed_on": completed_on, "milestone_id": None, "schedule": "once",
            "target_on": None}


def test_a_child_with_no_amount_has_its_whole_account_and_nothing_to_measure():
    [ira], left = fill(25000, [_child(2, "IRA", "A2")])
    assert (ira["saved_cents"], ira["to_go_cents"], ira["saved_percent"], ira["state"]) == (
        25000, None, None, "in_progress")
    assert left == 0
    [empty], _ = fill(0, [_child(2, "IRA", "A2")])
    assert empty["state"] == "backlog"


def test_a_milestone_adds_up_its_accounts_even_past_its_target():
    accounts = [_account("A1", 80000), _account("A2", 45000), _account("A3", 0)]
    cats = [
        _milestone(),
        _milestone(11, 50000, "Emergency"),  # no accounts yet: still listed
        _milestone(12, 50000, "Old", completed_on="2026-01-01"),  # completed: not open
        _child(1, "401k", "A1", amount=60000),
        _child(2, "IRA", "A2"),
    ]
    view = savings_by_account(accounts, cats)
    retirement, emergency = view["milestones"]
    assert (retirement["saved_cents"], retirement["to_go_cents"], retirement["saved_percent"],
            retirement["state"]) == (125000, 0, 125.0, "done")
    assert [(a["goal_name"], a["account_id"], a["saved_cents"], a["budget_cents"],
             a["saved_percent"]) for a in retirement["accounts"]] == [
        ("401k", "A1", 80000, 60000, 133.3), ("IRA", "A2", 45000, None, None)]
    assert (emergency["saved_cents"], emergency["state"], emergency["accounts"]) == (
        0, "backlog", [])
    # The accounts list is as it always was: each child alone in its account.
    assert [len(a["goals"]) for a in view["accounts"]] == [1, 1, 0]


def test_each_account_in_a_milestone_has_its_own_progress():
    accounts = [_account("A1", 80000), _account("A2", 45000), _account("A3", 0)]
    cats = [
        _milestone(),
        _child(1, "401k", "A1", amount=60000),  # past its own amount
        _child(2, "IRA", "A2", amount=90000),
        _child(3, "HSA", "A3"),  # no amount: the milestone's is what counts
    ]
    [m] = savings_by_account(accounts, cats)["milestones"]
    assert [(a["goal_name"], a["state"], a["saved_percent"], a["to_go_cents"], a["share_percent"])
            for a in m["accounts"]] == [
        ("401k", "done", 133.3, 0, 64),
        ("IRA", "in_progress", 50.0, 45000, 36),
        ("HSA", "backlog", None, None, 0),
    ]
    assert (m["accounts"][0]["account_name"], m["accounts"][0]["simplefin_name"]) == (
        "Account A1", "Savings A1")
    # Nothing in any of them: no share to speak of, and nothing divides by zero.
    [empty] = savings_by_account([_account("A1", 0), _account("A2", None)], cats[:3])["milestones"]
    assert [a["share_percent"] for a in empty["accounts"]] == [0, 0]


def test_a_milestones_pace_is_all_its_accounts_together():
    homes = savings_by_account(
        [_account("A1", 30000), _account("A2", 10000)],
        [_milestone(amount=100000), _child(1, "401k", "A1", amount=90000), _child(2, "IRA", "A2")],
    )
    paces = {"A1": {"avg3_cents": 4000, "avg6_cents": 3000, "months": 6},
             "A2": {"avg3_cents": 1000, "avg6_cents": None, "months": 6}}
    # A child has no trajectory of its own: its milestone has it.
    assert all(goal_trajectories(h, paces[h["id"]], TODAY) == {} for h in homes["accounts"])
    [m] = homes["milestones"]
    facts = milestone_trajectories([m], paces, TODAY)[10]
    # 60,000 to go at 5,000 (3 months) and 3,000 (6 months) a month.
    assert (facts["need_cents"], facts["rate_cents"], facts["eta_from"], facts["eta_to"]) == (
        60000, 5000, "2027-12", "2028-08")
    empty = milestone_trajectories([{**m, "accounts": []}], paces, TODAY)[10]
    assert (empty["rate_cents"], empty["eta_from"]) == (None, None)


def test_a_milestone_has_the_moments_its_accounts_dont():
    homes = savings_by_account(
        [_account("A1", 30000), _account("A2", 25000)],
        [_milestone(amount=100000), _child(1, "401k", "A1", amount=40000), _child(2, "IRA", "A2")],
    )
    history = {"A1": [("2026-11-01", 20000), ("2026-11-30", 30000)],
               "A2": [("2026-11-01", 20000), ("2026-11-29", 25000)]}
    # 40% on Nov 1, 45% on the 29th, 55% once the 401k moved on the 30th. The
    # 401k reaching 75% of its own amount that day isn't news on its own.
    [moment] = newly_reached(homes["accounts"], history, TODAY, homes["milestones"])
    assert (moment["name"], moment["progress"], moment["reached_on"]) == (
        "Retirement", 50, "2026-11-30")


def test_home_counts_a_milestone_once_and_never_its_accounts():
    homes = savings_by_account(
        [_account("A1", 80000), _account("A2", 4000)],
        [_milestone(amount=100000), _child(1, "401k", "A1", amount=81000), _child(2, "IRA", "A2")],
    )
    facts = {"today": TODAY, "first_purchased_on": "2026-05-01", "reached": [],
             "spending": {"heavier": False, "usual_to_date_cents": 0}, "trajectories": {},
             "pay_first": {"went_first": False, "in_cents": 0, "usual_in_cents": 0,
                           "usual_day": None}, "synced": True}
    card = pick(**facts, homes=homes["accounts"], milestones=homes["milestones"])
    # The 401k alone is 1% from its own amount; the milestone (84%) is what's close.
    assert (card["rule"], card["goal"]["name"]) == ("goal_close", "Retirement")


def test_a_child_with_no_amount_is_never_asked_about():
    [home] = savings_by_account([_account("A2", 0)], [_child(2, "IRA", "A2")])["accounts"]
    withdrawal = {"transaction_id": "T1", "account_id": "A2", "purchased_on": "2026-12-01",
                  "amount_cents": -25000}
    assert goal_questions([home], [withdrawal]) == []


# --- through the API --------------------------------------------------------------


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("BLITZAVE_HOME", str(tmp_path))
    with TestClient(create_app(), base_url=URL) as client:
        yield client


def _targeted(client, external_id: str, number: str, balance_cents: int) -> str:
    conn = db.connect()
    try:
        row_id = ingest.upsert_account(conn, users.get_or_create_user(conn), AccountRow(
            external_id=external_id, account_type="asset", account_number=number,
            bank_name="Ally", asset_type="savings", meta={"name": f"Savings {number}"}))
        ingest.upsert_balance(conn, row_id, BalanceRow(external_id, "2026-12-01", balance_cents))
    finally:
        conn.close()
    assert client.patch(f"/api/accounts/{external_id}",
                        json={"account_type": "asset", "asset_type": "targeted"}).status_code == 200
    return external_id


def _new(client, name, **body):
    made = client.post("/api/categories", json={"name": name, "kind": "savings", **body})
    assert made.status_code == 201, made.text
    return made.json()["id"]


def _goals(client) -> dict:
    """GET /api/goals, checked for the things that must always be true."""
    view = client.get("/api/goals").json()
    goals = {g["id"]: (a["id"], g) for a in view["accounts"] for g in a["goals"]}
    for account in view["accounts"]:
        if any(g["goal_level"] == "critical" for g in account["goals"]):
            assert len(account["goals"]) == 1  # the critical rule
    for m in view["milestones"]:
        assert m["saved_cents"] == sum(a["saved_cents"] for a in m["accounts"])
        assert m["to_go_cents"] == max(m["budget_cents"] - m["saved_cents"], 0)
        for a in m["accounts"]:
            account_id, goal = goals[a["goal_id"]]
            assert (account_id, goal["milestone_id"], goal["goal_level"]) == (
                a["account_id"], m["id"], "critical")
            assert a["saved_cents"] == goal["saved_cents"] == max(a["balance_cents"], 0)
    for account_id, goal in goals.values():
        if goal["milestone_id"] is not None:
            assert any(a["goal_id"] == goal["id"]
                       for m in view["milestones"] if m["id"] == goal["milestone_id"]
                       for a in m["accounts"])
    return view


def _goal(view, goal_id) -> dict:
    return next(g for a in view["accounts"] for g in a["goals"] if g["id"] == goal_id)


def test_one_goal_walks_every_shape_and_the_page_stays_consistent(client):
    """The maintainer's transition walk: standalone critical, regular in a
    shared account, critical again, in a milestone, without an amount, out
    again, and back in."""
    home = _targeted(client, "ACT-a", "1111", 100000)
    other = _targeted(client, "ACT-b", "2222", 50000)
    g = _new(client, "Fund", budget_amount="2000", schedule="once",
             goal_level="critical", account_id=home)
    fund = _goal(_goals(client), g)
    assert (fund["saved_cents"], fund["to_go_cents"], fund["saved_percent"], fund["state"],
            fund["milestone_id"]) == (100000, 100000, 50.0, "in_progress", None)

    # Regular: other regular goals can join the account.
    assert client.patch(f"/api/categories/{g}",
                        json={"goal_level": "regular", "account_id": home}).status_code == 200
    r = _new(client, "PS5", budget_amount="500", schedule="once",
             goal_level="regular", account_id=home)
    view = _goals(client)
    assert [(x["name"], x["saved_cents"]) for x in view["accounts"][0]["goals"]] == [
        ("Fund", 100000), ("PS5", 0)]

    # Back to critical: refused while PS5 shares the account, fine once it leaves.
    refused = client.patch(f"/api/categories/{g}",
                           json={"goal_level": "critical", "account_id": home})
    assert (refused.status_code, "to itself" in refused.json()["detail"]) == (409, True)
    assert client.delete(f"/api/categories/{r}").status_code == 204
    assert client.patch(f"/api/categories/{g}",
                        json={"goal_level": "critical", "account_id": home}).status_code == 200
    assert _goal(_goals(client), g)["goal_level"] == "critical"

    # Into a milestone, with a sibling in another account that has no amount.
    m = _new(client, "Retirement", budget_amount="5000", schedule="once", is_milestone=True)
    assert _goals(client)["milestones"][0]["accounts"] == []  # empty, still listed
    joined = client.patch(f"/api/categories/{g}", json={"milestone_id": m})
    assert (joined.status_code, joined.json()["milestone_id"]) == (200, m)
    ira = _new(client, "IRA", goal_level="critical", account_id=other, milestone_id=m)
    [milestone] = _goals(client)["milestones"]
    assert (milestone["saved_cents"], milestone["to_go_cents"], milestone["saved_percent"],
            milestone["state"]) == (150000, 350000, 30.0, "in_progress")
    assert _goal(_goals(client), ira)["to_go_display"] is None

    # The child's own amount cleared: it still has its whole account.
    assert client.patch(f"/api/categories/{g}", json={"budget_amount": None}).status_code == 200
    view = _goals(client)
    fund = _goal(view, g)
    assert (fund["budget_cents"], fund["saved_cents"], fund["to_go_cents"],
            fund["saved_percent"], fund["state"]) == (None, 100000, None, None, "in_progress")
    assert view["milestones"][0]["saved_cents"] == 150000

    # Out again: without an amount of its own it's asked for one.
    for change in ({"milestone_id": None}, {"goal_level": "regular", "account_id": home}):
        asked = client.patch(f"/api/categories/{g}", json=change)
        assert (asked.status_code, "needs an amount" in asked.json()["detail"]) == (422, True)
    assert _goal(_goals(client), g)["milestone_id"] == m  # nothing changed
    to_regular = client.patch(f"/api/categories/{g}", json={
        "goal_level": "regular", "account_id": home, "budget_amount": "2000", "schedule": "once"})
    assert (to_regular.status_code, to_regular.json()["milestone_id"]) == (200, None)
    view = _goals(client)
    assert view["milestones"][0]["saved_cents"] == 50000  # just the IRA now
    assert (_goal(view, g)["goal_level"], _goal(view, g)["saved_cents"]) == ("regular", 100000)
    # A regular goal can't join a milestone.
    assert client.patch(f"/api/categories/{g}", json={"milestone_id": m}).status_code == 422

    # Back in, critical and attached in one request.
    back = client.patch(f"/api/categories/{g}",
                        json={"goal_level": "critical", "account_id": home, "milestone_id": m})
    assert (back.status_code, back.json()["milestone_id"]) == (200, m)
    assert _goals(client)["milestones"][0]["saved_cents"] == 150000

    # A goal account keeps its job while it holds a goal.
    refused = client.patch(f"/api/accounts/{home}",
                           json={"account_type": "asset", "asset_type": "savings"})
    assert (refused.status_code, "holds goals" in refused.json()["detail"]) == (409, True)


def test_a_milestone_through_the_api(client):
    home = _targeted(client, "ACT-a", "1111", 100000)
    m = _new(client, "Retirement", budget_amount="5000", schedule="once", is_milestone=True)
    for bad in (
        {"is_milestone": True},  # no target
        {"is_milestone": True, "budget_amount": "5", "goal_level": "critical",
         "account_id": home},
        {"budget_amount": "5", "goal_level": "regular", "account_id": home, "milestone_id": m},
        {"budget_amount": "5", "milestone_id": m},  # not a goal
        {"goal_level": "critical", "account_id": home},  # no amount, no milestone
    ):
        refused = client.post("/api/categories", json={"name": "Bad", "kind": "savings", **bad})
        assert refused.status_code == 422, bad
    child = _new(client, "401k", goal_level="critical", account_id=home, milestone_id=m)
    listed = next(c for c in client.get("/api/categories").json() if c["id"] == m)
    assert (listed["is_milestone"], listed["milestone_id"]) == (True, None)

    # Deleting it is refused while it holds accounts.
    refused = client.delete(f"/api/categories/{m}")
    assert (refused.status_code, "move or remove them" in refused.json()["detail"]) == (409, True)

    # Completing it completes its goals the same day, and frees their accounts.
    done = client.patch(f"/api/categories/{m}", json={"completed_on": "2026-12-01"})
    assert (done.status_code, done.json()["completed_on"]) == (200, "2026-12-01")
    view = _goals(client)
    assert view["milestones"] == []
    assert view["accounts"][0]["goals"] == []
    assert {(c["name"], c["completed_on"]) for c in view["completed"]} == {
        ("Retirement", "2026-12-01"), ("401k", "2026-12-01")}
    # Its goal can't come back while the milestone is completed.
    assert client.patch(f"/api/categories/{child}", json={"completed_on": None}).status_code == 409


def test_a_milestone_calls_its_accounts_what_the_user_does(client):
    home = _targeted(client, "ACT-a", "1111", 100000)
    m = _new(client, "Retirement", budget_amount="5000", schedule="once", is_milestone=True)
    _new(client, "401k", goal_level="critical", account_id=home, milestone_id=m,
         budget_amount="4000", schedule="once")
    assert client.patch(f"/api/accounts/{home}", json={"name": "Old job"}).status_code == 200

    def account():
        return _goals(client)["milestones"][0]["accounts"][0]

    assert (account()["account_name"], account()["simplefin_name"], account()["bank_name"]) == (
        "Old job", "Savings 1111", "Ally")
    assert (account()["saved_display"], account()["budget_display"], account()["to_go_display"]) == (
        "$1,000.00", "$4,000.00", "$3,000.00")
    # It holds a goal, so its job can't change. Refused whole: the name stays too.
    refused = client.patch(f"/api/accounts/{home}", json={
        "name": "Spending", "account_type": "asset", "asset_type": "checking"})
    assert (refused.status_code, account()["account_name"]) == (409, "Old job")


def test_a_pace_of_pennies_never_breaks_savings_or_home(client):
    """33 cents a month toward $1,200,000 lands around the year 300,000. The
    date overflowed month_name, so Savings and Home both answered 500."""
    home = _targeted(client, "ACT-a", "1111", 8935000)
    m = _new(client, "Retirement", budget_amount="1200000", schedule="once", is_milestone=True)
    _new(client, "401k", goal_level="critical", account_id=home, milestone_id=m)
    last_month = add_months(month_key(date.today()), -1)
    conn = db.connect()
    try:
        user_id = users.get_or_create_user(conn)
        row_id = conn.execute("SELECT id FROM accounts WHERE external_id = ?", (home,)).fetchone()[0]
        for tx_id, day, cents in (
            ("T0", f"{add_months(month_key(date.today()), -4)}-01", 1),
            ("T1", f"{last_month}-01", 99),
        ):
            ingest.upsert_transaction(conn, user_id, row_id, TxRow(
                home, tx_id, cents, "USD", "credit", day, "Transfer from Chase"))
    finally:
        conn.close()
    [milestone] = _goals(client)["milestones"]
    assert milestone["pace_line"] == "About $0.33 a month is going in."
    assert client.get("/api/home").status_code == 200


def test_home_counts_a_milestone_as_one_goal(client):
    home = _targeted(client, "ACT-a", "1111", 100000)
    other = _targeted(client, "ACT-b", "2222", 50000)
    m = _new(client, "Retirement", budget_amount="500000", schedule="once", is_milestone=True)
    _new(client, "401k", goal_level="critical", account_id=home, milestone_id=m)
    _new(client, "IRA", goal_level="critical", account_id=other, milestone_id=m)
    assert client.get("/api/home").json()["goals_underway"] == 1


# --- upgrade, export and import ----------------------------------------------------


def _database_at_v12(path):
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.create_function("old_split_in_cents", 2, db._old_split_in_cents)
    for migration in sorted(db.MIGRATIONS_DIR.glob("*.sql")):
        if int(migration.name.split("_", 1)[0]) <= 12:
            conn.executescript(migration.read_text())
    conn.execute("PRAGMA user_version = 12")
    return conn


def test_upgrade_keeps_every_goal_as_it_was(tmp_path, monkeypatch):
    conn = _database_at_v12(tmp_path / "blitzave.db")
    try:
        user_id = users.get_or_create_user(conn)
        for external_id, number, cents in [("A1", "1111", 1000000), ("A2", "2222", 70000)]:
            row_id = ingest.upsert_account(conn, user_id, AccountRow(
                external_id=external_id, account_type="asset", account_number=number,
                bank_name="Ally", asset_type="targeted", meta={"name": f"Savings {number}"}))
            ingest.upsert_balance(conn, row_id, BalanceRow(external_id, "2026-12-01", cents))
        conn.executescript("""
            INSERT INTO categories (user_id, name, kind, budget_cents, schedule, goal_level,
                                    account_id, fill_order)
            VALUES (1, 'Emergency fund', 'savings', 900000, 'once', 'critical', 1, 1),
                   (1, 'PS5', 'savings', 50000, 'once', 'regular', 2, 1),
                   (1, 'Japan', 'savings', 120000, 'once', 'regular', 2, 2);
        """)
    finally:
        conn.close()

    monkeypatch.setenv("BLITZAVE_HOME", str(tmp_path))
    with TestClient(create_app(), base_url=URL) as client:
        view = client.get("/api/goals").json()
    conn = sqlite3.connect(tmp_path / "blitzave.db")
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 15
    conn.close()

    # The same figures 012 showed, plus the two new, empty fields.
    assert view["milestones"] == []
    assert [
        (g["name"], g["goal_level"], g["fill_order"], g["saved_cents"], g["to_go_cents"],
         g["saved_percent"], g["state"], g["budget_display"], g["milestone_id"],
         g["is_milestone"])
        for a in view["accounts"] for g in a["goals"]
    ] == [
        ("Emergency fund", "critical", 1, 1000000, 0, 111.1, "done", "$9,000.00", None, False),
        ("PS5", "regular", 1, 50000, 0, 100.0, "done", "$500.00", None, False),
        ("Japan", "regular", 2, 20000, 100000, 16.7, "in_progress", "$1,200.00", None, False),
    ]
    assert [a["unassigned_cents"] for a in view["accounts"]] == [0, 0]


def test_milestones_round_trip_even_when_a_goal_is_older(tmp_path, monkeypatch):
    monkeypatch.setenv("BLITZAVE_HOME", str(tmp_path / "old"))
    (tmp_path / "old").mkdir()
    with TestClient(create_app(), base_url=URL) as old:
        home = _targeted(old, "ACT-a", "1111", 100000)
        g = _new(old, "Fund", budget_amount="2000", schedule="once",
                 goal_level="critical", account_id=home)
        m = _new(old, "Retirement", budget_amount="5000", schedule="once", is_milestone=True)
        assert g < m
        assert old.patch(f"/api/categories/{g}", json={"milestone_id": m}).status_code == 200
        document = old.get("/api/export").json()
        before = old.get("/api/goals").json()

    monkeypatch.setenv("BLITZAVE_HOME", str(tmp_path / "new"))
    (tmp_path / "new").mkdir()
    with TestClient(create_app(), base_url=URL) as new:
        assert new.post("/api/import", json=document).status_code == 200
        assert new.get("/api/export").json() == document
        assert new.get("/api/goals").json() == before


def test_an_export_from_before_milestones_still_imports(tmp_path, monkeypatch):
    monkeypatch.setenv("BLITZAVE_HOME", str(tmp_path / "old"))
    (tmp_path / "old").mkdir()
    with TestClient(create_app(), base_url=URL) as old:
        home = _targeted(old, "ACT-a", "1111", 100000)
        _new(old, "Fund", budget_amount="2000", schedule="once",
             goal_level="critical", account_id=home)
        document = old.get("/api/export").json()
        before = old.get("/api/goals").json()
    # What 012 exported: no milestone columns.
    dump = document["tables"]["categories"]
    keep = [i for i, c in enumerate(dump["columns"]) if c not in ("is_milestone", "milestone_id")]
    dump["columns"] = [dump["columns"][i] for i in keep]
    dump["rows"] = [[row[i] for i in keep] for row in dump["rows"]]
    document["schema_version"] = 12
    assert 12 in export.ALSO_IMPORTS[15]

    monkeypatch.setenv("BLITZAVE_HOME", str(tmp_path / "new"))
    (tmp_path / "new").mkdir()
    with TestClient(create_app(), base_url=URL) as new:
        assert new.post("/api/import", json=document).status_code == 200
        assert new.get("/api/goals").json() == before


def test_store_lists_the_new_columns(conn):
    m = _insert(conn, "Retirement", budget=120000000, is_milestone=1)
    child = _insert(conn, "401k", level="critical", account=1, place=1, milestone=m)
    listed = {c["id"]: c for c in categories.list_categories(conn)}
    assert (listed[m]["is_milestone"], listed[m]["milestone_id"]) == (True, None)
    assert (listed[child]["is_milestone"], listed[child]["milestone_id"]) == (False, m)
    assert milestones(list(listed.values()), [])[0]["accounts"] == []
