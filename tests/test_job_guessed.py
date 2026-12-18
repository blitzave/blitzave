"""A new account's job is a guess, so the Accounts page asks about it until
the user answers (TODOS.md P1.13, part 2). meta.job_guessed is that question:
set when a sync first inserts the account, removed by any answer."""

import copy
import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from blitzave import demo, jobs
from blitzave.__main__ import URL
from blitzave.api.app import create_app
from blitzave.sources import simplefin
from blitzave.store import db

FIXTURE = json.loads(
    (Path(__file__).parent / "fixtures" / "simplefin_accounts.json").read_text()
)
DRAFT = "ACT-share-draft"
CHECKING = {"account_type": "asset", "asset_type": "checking"}


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    monkeypatch.setenv("BLITZAVE_HOME", str(tmp_path))


@pytest.fixture
def client():
    with TestClient(create_app(), base_url=URL) as c:
        yield c


def _sync(monkeypatch):
    payload = copy.deepcopy(FIXTURE)
    payload["accounts"].append(
        {
            "org": {"name": "Juniper Credit Union", "domain": "juniper.example"},
            "id": DRAFT,
            "name": "Share Draft",
            "currency": "USD",
            "balance": "100.00",
            "balance-date": 1759276800,
            "transactions": [],
        }
    )
    simplefin.store_access_url("https://u:p@bridge.simplefin.org/simplefin")
    monkeypatch.setattr(httpx, "get", lambda *a, **k: httpx.Response(200, json=payload))
    jobs.sync()


def _account(client, account_id=DRAFT):
    return next(a for a in client.get("/api/accounts").json() if a["id"] == account_id)


def test_a_first_sync_asks_about_every_new_account_share_draft_too(client, monkeypatch):
    _sync(monkeypatch)
    rows = client.get("/api/accounts").json()
    assert DRAFT in {a["id"] for a in rows}
    assert all(a["job_guessed"] for a in rows)


def test_a_second_sync_does_not_ask_again(client, monkeypatch):
    _sync(monkeypatch)
    client.patch(f"/api/accounts/{DRAFT}", json=CHECKING)
    _sync(monkeypatch)
    assert _account(client)["job_guessed"] is False


def test_an_account_from_before_the_question_is_never_flagged(client, monkeypatch):
    _sync(monkeypatch)
    conn = db.connect()
    conn.execute("UPDATE accounts SET meta = json_remove(meta, '$.job_guessed')")
    conn.commit()
    conn.close()
    _sync(monkeypatch)
    assert not any(a["job_guessed"] for a in client.get("/api/accounts").json())


def test_answering_with_another_job_clears_the_question(client, monkeypatch):
    _sync(monkeypatch)
    changed = client.patch(
        f"/api/accounts/{DRAFT}", json={"account_type": "asset", "asset_type": "savings"}
    )
    assert changed.status_code == 200
    assert changed.json()["job_guessed"] is False
    assert _account(client)["job_guessed"] is False


def test_the_same_job_answers_too_and_changes_nothing_else(client, monkeypatch):
    _sync(monkeypatch)
    before = _account(client)
    answered = client.patch(f"/api/accounts/{DRAFT}", json=CHECKING)
    assert answered.status_code == 200
    after = _account(client)
    assert after["job_guessed"] is False
    assert {**after, "job_guessed": True} == before


def test_a_rename_alone_does_not_answer(client, monkeypatch):
    _sync(monkeypatch)
    renamed = client.patch(f"/api/accounts/{DRAFT}", json={"name": "Joint"})
    assert renamed.status_code == 200
    assert renamed.json()["job_guessed"] is True
    assert _account(client)["job_guessed"] is True


def test_demo_asks_about_nothing():
    assert not any("job_guessed" in a.meta for a in demo.ACCOUNTS)


def test_a_bank_linked_again_is_not_asked_about_again(client, monkeypatch):
    # #65: the same type and last four under a new SimpleFIN id carries on as the
    # same stored account, so an answered question stays answered.
    _sync(monkeypatch)
    assert client.patch("/api/accounts/ACT-chase-0001", json=CHECKING).status_code == 200
    assert _account(client, "ACT-chase-0001")["job_guessed"] is False

    relinked = copy.deepcopy(FIXTURE)
    for account in relinked["accounts"]:
        if account["id"] == "ACT-chase-0001":
            account["id"] = "ACT-chase-0002"
            for txn in account.get("transactions", []):
                txn["id"] = "NEW-" + txn["id"]
    monkeypatch.setattr(httpx, "get", lambda *a, **k: httpx.Response(200, json=relinked))
    assert jobs.sync()["accounts_joined"] == 1
    assert _account(client, "ACT-chase-0002")["job_guessed"] is False
