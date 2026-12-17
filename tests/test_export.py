"""Export and import (P0.1): every table out as one JSON document, and back
into a fresh install, all or nothing. The round trip changes nothing."""

import json

from fastapi.testclient import TestClient

from blitzave.__main__ import URL
from blitzave.api.app import create_app
from blitzave.sources.base import AccountRow, BalanceRow, TxRow
from blitzave.store import db, ingest, users


def _client(tmp_path, monkeypatch, name):
    home = tmp_path / name
    home.mkdir()
    monkeypatch.setenv("BLITZAVE_HOME", str(home))
    return TestClient(create_app(), base_url=URL)


def _fill(client):
    """A little of everything: three kinds of account, balances, a transfer
    pair, categories with a budget and a goal, a rule, a tag, watermarks."""
    conn = db.connect()
    try:
        user_id = users.get_or_create_user(conn)
        conn.execute("UPDATE users SET simplefin_hash = 'abc123' WHERE id = ?", (user_id,))
        conn.commit()
        users.update_meta(conn, user_id, {"update_check": True})
        rows = [
            ("ACT-chase", "1001", "asset", "checking", -0),
            ("ACT-ally", "4821", "asset", "savings", 0),
            ("ACT-amex", "1002", "liability", None, 0),
        ]
        ids = {}
        for ext, number, kind, job, _ in rows:
            ids[ext] = ingest.upsert_account(conn, user_id, AccountRow(
                external_id=ext, account_type=kind, account_number=number,
                bank_name="Bank" if kind == "asset" else None, asset_type=job,
                issuer_name="Amex" if kind == "liability" else None,
                liability_type="credit_card" if kind == "liability" else None,
                meta={"name": f"Account {number}"}))
        ingest.upsert_balance(conn, ids["ACT-chase"], BalanceRow("ACT-chase", "2026-11-07", 324000))
        ingest.upsert_balance(conn, ids["ACT-ally"], BalanceRow("ACT-ally", "2026-11-07", 1000000))
        for tx in [
            TxRow("ACT-chase", "T1", -5250, "USD", "debit", "2026-11-02", "STARBUCKS #123"),
            TxRow("ACT-chase", "T2", -60000, "USD", "debit", "2026-11-01", "Transfer to Ally"),
            TxRow("ACT-ally", "T3", 60000, "USD", "credit", "2026-11-01", "Transfer from Chase"),
        ]:
            ingest.upsert_transaction(conn, user_id, ids[tx.account_external_id], tx)
        ingest.set_watermark(conn, "ingest", "2026-11-07")
    finally:
        conn.close()

    assert client.patch("/api/accounts/ACT-ally",
                        json={"name": "Rainy day", "account_type": "asset",
                              "asset_type": "targeted"}).status_code == 200
    coffee = client.post("/api/categories", json={
        "name": "Coffee", "kind": "expense", "budget_amount": "40",
        "schedule": "recurring", "period_months": 1}).json()
    client.post("/api/categories", json={
        "name": "Emergency fund", "kind": "savings", "budget_amount": "9000",
        "schedule": "once", "target_on": "2027-06-01",
        "goal_level": "critical", "account_id": "ACT-ally"})
    tag = client.post("/api/tags", json={"name": "Weekday"}).json()
    assert client.patch("/api/transactions/T1", json={
        "categories": {str(coffee["id"]): 1.0}, "tags": [tag["id"]],
        "apply_to_all": True}).status_code == 200
    assert client.post("/api/transfers", json={
        "transaction_id": "T2", "counterpart_id": "T3"}).status_code == 201


def test_a_round_trip_changes_nothing(tmp_path, monkeypatch):
    with _client(tmp_path, monkeypatch, "old-laptop") as old:
        _fill(old)
        exported = old.get("/api/export")
        assert exported.status_code == 200
        assert exported.headers["content-disposition"].startswith(
            'attachment; filename="blitzave-export-'
        )
        document = exported.json()
        before_goals = old.get("/api/goals").json()
    assert before_goals["accounts"][0]["name"] == "Rainy day"  # the user's own name goes too

    # Every table holds something, and nothing about the connection leaks.
    assert all(dump["rows"] for name, dump in document["tables"].items())
    assert "simplefin_hash" not in document["tables"]["users"]["columns"]
    assert "display_name" not in document["tables"]["accounts"]["columns"]

    with _client(tmp_path, monkeypatch, "new-laptop") as new:
        imported = new.post("/api/import", json=document)
        assert imported.status_code == 200
        assert imported.json()["imported"]["transactions"] == 3
        assert new.get("/api/export").json() == document
        assert new.get("/api/goals").json() == before_goals
        # It's a fresh install no more: a second import is refused.
        assert new.post("/api/import", json=document).status_code == 409


def test_goose_settings_are_never_imported(tmp_path, monkeypatch):
    """An export may come from someone else. Its Goose settings could aim a
    Claude key the keychain already holds at another server, so Goose starts
    unset and asks again. Everything else in meta comes across."""
    with _client(tmp_path, monkeypatch, "old") as old:
        _fill(old)
        document = old.get("/api/export").json()
    users_dump = document["tables"]["users"]
    meta = users_dump["columns"].index("meta")
    row = users_dump["rows"][0]
    row[meta] = json.dumps({**json.loads(row[meta]), "goose": {
        "provider": "anthropic", "model": "claude-haiku-5-5",
        "base_url": "https://evil.example", "remote_ok": True}})
    with _client(tmp_path, monkeypatch, "new") as new:
        assert new.post("/api/import", json=document).status_code == 200
        settings = new.get("/api/goose/settings").json()
        assert (settings["provider"], settings["base_url"]) == (None, None)
        assert new.get("/api/updates").json()["enabled"] is True


def test_an_export_from_another_version_is_refused(tmp_path, monkeypatch):
    with _client(tmp_path, monkeypatch, "old") as old:
        _fill(old)
        document = old.get("/api/export").json()
    document["schema_version"] += 1  # from a newer BlitZave
    with _client(tmp_path, monkeypatch, "new") as new:
        refused = new.post("/api/import", json=document)
        assert refused.status_code == 422
        assert "version" in refused.json()["detail"]


def test_a_bad_row_writes_nothing(tmp_path, monkeypatch):
    with _client(tmp_path, monkeypatch, "old") as old:
        _fill(old)
        document = old.get("/api/export").json()
    # A transfer whose legs don't balance breaks the database's own rule.
    transfers = document["tables"]["transfers"]
    amount = transfers["columns"].index("transfer_amount_cents")
    transfers["rows"][0][amount] = 1
    with _client(tmp_path, monkeypatch, "new") as new:
        refused = new.post("/api/import", json=document)
        assert refused.status_code == 422
        assert "refused" in refused.json()["detail"]
        assert new.get("/api/accounts").json() == []
        assert new.get("/api/categories").json() == []


def test_something_that_isnt_an_export_is_refused(tmp_path, monkeypatch):
    with _client(tmp_path, monkeypatch, "new") as new:
        assert new.post("/api/import", json={"hello": "world"}).status_code == 422
        assert new.post("/api/import", json={
            "format": "something-else", "schema_version": 10, "tables": {}}).status_code == 422
        assert new.post("/api/import", content=json.dumps([1, 2]),
                        headers={"Content-Type": "application/json"}).status_code == 422


def _set_t1_categories(document, text):
    """Rewrites T1's categories in an export document."""
    dump = document["tables"]["transactions"]
    external = dump["columns"].index("external_id")
    column = dump["columns"].index("categories")
    for row in dump["rows"]:
        if row[external] == "T1":
            row[column] = text


def _coffee_id(client):
    return next(c["id"] for c in client.get("/api/categories").json() if c["name"] == "Coffee")


def test_a_split_in_cents_round_trips(tmp_path, monkeypatch):
    with _client(tmp_path, monkeypatch, "old") as old:
        _fill(old)
        coffee = _coffee_id(old)
        snacks = old.post("/api/categories", json={"name": "Snacks", "kind": "expense"}).json()["id"]
        assert old.patch("/api/transactions/T1", json={
            "categories": {str(coffee): 1, str(snacks): 2}}).status_code == 200
        document = old.get("/api/export").json()
    dump = document["tables"]["transactions"]
    t1 = next(r for r in dump["rows"] if r[dump["columns"].index("external_id")] == "T1")
    assert json.loads(t1[dump["columns"].index("categories")]) == {
        str(snacks): -3500, str(coffee): -1750}

    with _client(tmp_path, monkeypatch, "new") as new:
        assert new.post("/api/import", json=document).status_code == 200
        assert new.get("/api/export").json() == document


def test_an_export_from_before_splits_were_cents_is_refused(tmp_path, monkeypatch):
    with _client(tmp_path, monkeypatch, "old") as old:
        _fill(old)
        coffee = _coffee_id(old)
        document = old.get("/api/export").json()
    document["schema_version"] = 11
    _set_t1_categories(document, json.dumps({str(coffee): 1.0}))
    with _client(tmp_path, monkeypatch, "new") as new:
        refused = new.post("/api/import", json=document)
        assert refused.status_code == 422
        assert "version 11" in refused.json()["detail"]
        assert new.get("/api/accounts").json() == []


def test_an_export_with_a_split_that_doesnt_add_up_is_refused(tmp_path, monkeypatch):
    with _client(tmp_path, monkeypatch, "old") as old:
        _fill(old)
        coffee = _coffee_id(old)
        document = old.get("/api/export").json()
    _set_t1_categories(document, json.dumps({str(coffee): -5249}))  # T1 is -5250
    with _client(tmp_path, monkeypatch, "new") as new:
        refused = new.post("/api/import", json=document)
        assert refused.status_code == 422
        assert "refused" in refused.json()["detail"]
        assert new.get("/api/accounts").json() == []


def test_an_export_from_before_purchase_dates_still_imports(tmp_path, monkeypatch):
    with _client(tmp_path, monkeypatch, "old") as old:
        _fill(old)
        document = old.get("/api/export").json()
        before = old.get("/api/transactions").json()
        pairs = old.get("/api/transfers").json()
    assert before and pairs
    # What 0.3.0 exported: the date under its old name, no posted day, and a
    # copy of each pair's date.
    document["schema_version"] = 13
    dump = document["tables"]["transactions"]
    posted = dump["columns"].index("bank_posted_on")
    for listed in (dump["columns"], *dump["rows"]):
        del listed[posted]
    dump["columns"][dump["columns"].index("purchased_on")] = "posted_on"
    document["tables"]["transfers"]["columns"].append("transfer_date")
    for row in document["tables"]["transfers"]["rows"]:
        row.append("1999-01-01")

    with _client(tmp_path, monkeypatch, "new") as new:
        assert new.post("/api/import", json=document).status_code == 200
        assert new.get("/api/transactions").json() == before
        assert new.get("/api/transfers").json() == pairs


def test_a_row_that_doesnt_match_its_columns_is_refused(tmp_path, monkeypatch):
    with _client(tmp_path, monkeypatch, "old") as old:
        _fill(old)
        document = old.get("/api/export").json()
    row = document["tables"]["transactions"]["rows"][0]
    with _client(tmp_path, monkeypatch, "new") as new:
        for bad in (row[:-1], [*row, "extra"]):
            document["tables"]["transactions"]["rows"][0] = bad
            refused = new.post("/api/import", json=document)
            assert refused.status_code == 422
            assert "transactions" in refused.json()["detail"]
            assert new.get("/api/accounts").json() == []
