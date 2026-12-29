"""Months beside their usual pace (refine/trends.py), and the two endpoints
the charts read."""

from datetime import date

import pytest
from fastapi.testclient import TestClient

from blitzave.__main__ import URL
from blitzave.api import routes
from blitzave.api.app import create_app
from blitzave.refine.rounds import monthly_share
from blitzave.refine.trends import (
    drawn,
    first_whole_month,
    monthly_trend,
    months_between,
    round_top,
    stack_parts,
    usual_before,
)
from blitzave.sources.base import AccountRow, TxRow
from blitzave.store import db, ingest, users

TODAY = date(2026, 12, 15)


def test_months_run_across_a_year_and_start_with_a_whole_one():
    assert months_between("2026-11", "2027-02") == ["2026-11", "2026-12", "2027-01", "2027-02"]
    assert first_whole_month(date(2026, 9, 1)) == "2026-09"
    assert first_whole_month(date(2026, 12, 2)) == "2027-01"


def test_usual_leaves_out_the_month_itself_and_counts_quiet_months_as_zero():
    amounts = {"2026-09": 9000, "2026-11": 3000, "2026-12": 99999}
    assert usual_before(amounts, "2026-12", 3, since="2026-09") == 4000
    # Two months of history never pass for three.
    assert usual_before(amounts, "2026-12", 3, since="2026-10") is None


def test_only_the_month_underway_is_so_far_and_paces_wait_for_their_history():
    facts = monthly_trend({"2026-11": 500}, months_between("2026-08", "2026-12"), "2026-08", TODAY)
    assert [m["month"] for m in facts["months"] if m["so_far"]] == ["2026-12"]
    chart = drawn(facts)
    assert [(p["months"], p["ready"]) for p in chart["paces"]] == [
        (3, True), (6, False), (12, False), (60, False)]
    assert [u and u["cents"] for u in chart["paces"][0]["usual"]] == [None, None, None, 0, 167]


def test_five_years_of_history_fills_every_pace():
    months = months_between("2021-12", "2026-12")
    amounts = dict.fromkeys(months, 1000) | {"2026-11": 7000}
    chart = drawn(monthly_trend(amounts, months[-12:], months[0], TODAY))
    assert [p["usual"][-1]["cents"] for p in chart["paces"]] == [3000, 2000, 1500, 1100]


@pytest.mark.parametrize("cents, top", [
    (0, 1000), (1000, 1000), (1001, 2000), (26000, 40000), (61000, 80000), (99000, 100000), (100001, 200000)])
def test_the_scale_ends_on_a_round_number(cents, top):
    assert round_top(cents) == top


def test_everything_is_drawn_on_one_scale_and_a_refund_month_sits_on_the_floor():
    facts = monthly_trend({"2026-10": 10000, "2026-11": -500}, ["2026-10", "2026-11", "2026-12"], "2026-10", TODAY)
    chart = drawn(facts, budget_cents=15000)
    assert [s["cents"] for s in chart["scale"]] == [0, 10000, 20000]
    assert [(m["total_cents"], m["height"]) for m in chart["months"]] == [(10000, 0.5), (-500, 0.0), (0, 0.0)]
    assert chart["budget"] == {"monthly_cents": 15000, "height": 0.75}


def test_bands_sit_on_each_other_up_to_the_months_total():
    parts = [{"name": "Lodging", "amounts": {"2026-10": 6000}},
             {"name": "Dining", "amounts": {"2026-10": 2000, "2026-11": 5000}}]
    facts = monthly_trend({"2026-10": 8000, "2026-11": 5000}, ["2026-10", "2026-11"], "2026-10", TODAY)
    [lodging, dining] = drawn(facts, parts=parts)["parts"]
    assert [(m["low"], m["high"]) for m in lodging["months"]] == [(0.0, 0.75), (0.0, 0.0)]
    assert [(m["low"], m["high"]) for m in dining["months"]] == [(0.75, 1.0), (0.0, 0.625)]


def test_a_long_stack_folds_its_smallest_parts_and_loses_no_money():
    parts = [{"name": str(n), "amounts": {"2026-10": 100 - n}} for n in range(8)]
    folded = stack_parts(parts)
    assert [p["name"] for p in folded] == ["0", "1", "2", "3", "4", "Everything else"]
    assert sum(p["amounts"]["2026-10"] for p in folded) == sum(p["amounts"]["2026-10"] for p in parts)
    assert stack_parts(parts[:6]) == parts[:6]  # one left over keeps its own name


def test_a_budget_as_a_monthly_amount():
    plan = {"kind": "expense", "schedule": "recurring", "budget_cents": 30000, "period_months": 3, "ends_on": None}
    assert monthly_share(plan, TODAY) == 10000
    assert monthly_share({**plan, "ends_on": "2026-12-14"}, TODAY) is None
    assert monthly_share({**plan, "schedule": None, "budget_cents": None}, TODAY) is None


# --- through the API -----------------------------------------------------------------


class Today(date):
    @classmethod
    def today(cls):
        return cls(2026, 12, 15)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("BLITZAVE_HOME", str(tmp_path))
    monkeypatch.setattr(routes, "date", Today)
    with TestClient(create_app(), base_url=URL) as client:
        conn = db.connect()
        user = users.get_or_create_user(conn)
        account = ingest.upsert_account(conn, user, AccountRow(
            external_id="chk", account_type="asset", account_number="1001",
            bank_name="Harbor", asset_type="checking"))
        for ext, cents, day in [
            ("start", -100, "2026-08-20"), ("sep", -6000, "2026-09-05"), ("oct", -9000, "2026-10-05"),
            ("nov", -3000, "2026-11-05"), ("dec", -1000, "2026-12-05"), ("pay", 50000, "2026-11-01"),
        ]:
            ingest.upsert_transaction(conn, user, account, TxRow(
                "chk", ext, cents, "USD", "credit" if cents > 0 else "debit", day, ext))
        conn.close()
        yield client


def _category(client, name, kind, files, **plan):
    made = client.post("/api/categories", json={"name": name, "kind": kind, **plan}).json()["id"]
    for ext in files:
        assert client.patch(f"/api/transactions/{ext}", json={"categories": {made: 100}}).status_code == 200
    return made


def test_a_categorys_months_its_budget_and_its_usual_pace(client):
    """August has only its last days, so the chart starts in September."""
    food = _category(client, "Food", "expense", ["start", "sep", "oct", "nov", "dec"],
                     budget_amount="180", schedule="recurring", period_months=2)
    trend = client.get(f"/api/categories/{food}/trend").json()
    assert [(m["month"], m["total_display"], m["so_far"]) for m in trend["months"]] == [
        ("2026-09", "$60.00", False), ("2026-10", "$90.00", False),
        ("2026-11", "$30.00", False), ("2026-12", "$10.00", True)]
    assert trend["budget"]["monthly_display"] == "$90.00"
    assert [s["display"] for s in trend["scale"]] == ["$0", "$50", "$100"]
    assert trend["paces"][0]["usual"][-1]["display"] == "$60.00"
    assert trend["parts"] == []


def test_income_is_drawn_as_money_that_came_in_with_no_budget(client):
    pay = _category(client, "Pay", "income", ["pay"])
    trend = client.get(f"/api/categories/{pay}/trend").json()
    assert [m["total_cents"] for m in trend["months"]] == [0, 0, 50000, 0]
    assert trend["budget"] is None


def test_a_tag_stacks_the_categories_it_was_filed_under(client):
    food = _category(client, "Food", "expense", ["oct"])
    trip = client.post("/api/tags", json={"name": "Trip"}).json()["id"]
    travel = _category(client, "Travel", "expense", [])
    client.patch("/api/transactions/oct", json={"categories": {food: 1, travel: 2}, "tags": [trip]})
    client.patch("/api/transactions/nov", json={"tags": [trip]})
    trend = client.get(f"/api/tags/{trip}/trend").json()
    assert [(m["month"], m["total_display"]) for m in trend["months"]] == [
        ("2026-10", "$90.00"), ("2026-11", "$30.00")]
    [row] = client.get("/api/tags/summary").json()
    assert [p["name"] for p in trend["parts"]] == [c["name"] for c in row["categories"]]
    for i, month in enumerate(trend["months"]):
        assert sum(p["months"][i]["total_cents"] for p in trend["parts"]) == month["total_cents"]


def test_nothing_to_draw_yet_and_what_has_no_trend(client):
    once = client.post("/api/tags", json={"name": "Once"}).json()["id"]
    assert client.get(f"/api/tags/{once}/trend").json()["months"] == []
    client.patch("/api/transactions/oct", json={"tags": [once]})
    assert client.get(f"/api/tags/{once}/trend").json()["months"] == []
    assert client.get("/api/tags/999/trend").status_code == 404
    assert client.get("/api/categories/999/trend").status_code == 404
    roth = client.post("/api/categories", json={"name": "Roth", "kind": "savings"}).json()["id"]
    assert client.get(f"/api/categories/{roth}/trend").status_code == 409


def test_a_fresh_install_has_no_trend_and_no_error(tmp_path, monkeypatch):
    monkeypatch.setenv("BLITZAVE_HOME", str(tmp_path))
    with TestClient(create_app(), base_url=URL) as client:
        made = client.post("/api/categories", json={"name": "Food", "kind": "expense"}).json()["id"]
        assert client.get(f"/api/categories/{made}/trend").json()["months"] == []
