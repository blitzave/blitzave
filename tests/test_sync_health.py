"""P0.10: when a bank doesn't update, BlitZave says so, calmly, and a clean
sync takes it back. All data is made up, in the shape of the real fixture."""

import copy
import json
import logging
import time
from datetime import date
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from blitzave import assistant, jobs
from blitzave.__main__ import URL
from blitzave.api import routes
from blitzave.api.app import create_app
from blitzave.refine import sync_health
from blitzave.sources import simplefin
from blitzave.store import accounts, db, users
from blitzave.words import sync as words

FIXTURE = json.loads(
    (Path(__file__).parent / "fixtures" / "simplefin_accounts.json").read_text()
)
CHASE = "ACT-chase-0001"
VENTURE_X = "ACT-a5ec3a62-0c88-4149-88b2-505a923c64fc"
AMEX_PLATINUM = "ACT-6a7c0c03-a7f8-4ca4-aa2d-06b7f44ec3a1"
AMEX_GOLD = "ACT-e8ae7e1e-05a2-4955-b472-74381d28f9b2"

TUESDAY, THURSDAY, FRIDAY = date(2026, 11, 24), date(2026, 11, 26), date(2026, 11, 27)
LINE = "Chase hasn't updated since Tuesday. Reconnecting it at SimpleFIN usually fixes this."


def _with(**changes):
    payload = copy.deepcopy(FIXTURE)
    payload.update(changes)
    return payload


BANK_ERROR = _with(errors=["Connection to Chase may need attention"])
CHASE_GONE = _with(accounts=[a for a in FIXTURE["accounts"] if a["id"] != CHASE])
# Missing while SimpleFIN reports a problem. A clean sync keeps it too.
CHASE_MISSING = _with(accounts=CHASE_GONE["accounts"], errors=["You must reauthenticate."])
AMEX_ERROR = _with(errors=["American Express needs you to sign in again"])
GENERAL_NOTE = _with(errors=["You must reauthenticate."])


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("BLITZAVE_HOME", str(tmp_path))
    with TestClient(create_app(), base_url=URL) as c:
        # After startup, so the startup sync is skipped.
        simplefin.store_access_url("https://u:p@bridge.simplefin.org/simplefin")
        yield c


@pytest.fixture
def day(monkeypatch):
    holder = {"date": TUESDAY}

    class FixedDate(date):
        @classmethod
        def today(cls):
            return holder["date"]

    monkeypatch.setattr(jobs, "date", FixedDate)
    monkeypatch.setattr(routes, "date", FixedDate)
    return holder


def _bank_sends(monkeypatch, payload):
    monkeypatch.setattr(httpx, "get", lambda *a, **k: httpx.Response(200, json=payload))


def _health(client, account_id):
    rows = client.get("/api/accounts").json()
    return next(r for r in rows if r["id"] == account_id)["sync_health"]


def _sync(client, monkeypatch, payload):
    _bank_sends(monkeypatch, payload)
    response = client.post("/api/sync")
    assert response.status_code == 200
    return response.json()


# --- the "Done when" cases -----------------------------------------------------------


def test_a_bank_error_puts_the_line_on_home_and_the_card_and_a_clean_sync_clears_it(
    client, monkeypatch, day
):
    _sync(client, monkeypatch, FIXTURE)
    assert client.get("/api/home").json()["sync_note"] is None

    day["date"] = THURSDAY
    _sync(client, monkeypatch, BANK_ERROR)
    assert client.get("/api/home").json()["sync_note"] == LINE
    assert _health(client, CHASE) == {
        "last_ok_on": "2026-11-24", "problem": "bank_error", "note": LINE
    }
    venture = _health(client, VENTURE_X)
    assert venture["note"] is None
    assert venture["last_ok_on"] == "2026-11-26"

    day["date"] = FRIDAY
    _sync(client, monkeypatch, FIXTURE)
    assert client.get("/api/home").json()["sync_note"] is None
    assert _health(client, CHASE) == {
        "last_ok_on": "2026-11-27", "problem": None, "note": None
    }


def test_an_account_missing_while_simplefin_reports_a_problem_gets_the_same_line_until_it_returns(
    client, monkeypatch, day
):
    _sync(client, monkeypatch, FIXTURE)

    day["date"] = THURSDAY
    _sync(client, monkeypatch, CHASE_MISSING)
    assert client.get("/api/home").json()["sync_note"] == LINE
    assert _health(client, CHASE)["problem"] == "missing"
    row = next(r for r in client.get("/api/accounts").json() if r["id"] == CHASE)
    assert row["balance_display"] == "$2,543.10"  # what came back before is kept

    day["date"] = FRIDAY
    _sync(client, monkeypatch, FIXTURE)
    assert client.get("/api/home").json()["sync_note"] is None
    assert _health(client, CHASE)["problem"] is None


def test_an_account_a_clean_sync_no_longer_returns_is_kept_and_shows_the_line(
    client, monkeypatch, day
):
    _sync(client, monkeypatch, FIXTURE)

    day["date"] = THURSDAY
    _sync(client, monkeypatch, CHASE_GONE)
    assert CHASE in {r["id"] for r in client.get("/api/accounts").json()}
    assert client.get("/api/home").json()["sync_note"] == LINE
    assert _health(client, CHASE)["problem"] == "missing"


def test_the_wider_fetch_for_a_new_account_leaves_no_note(client, monkeypatch, day):
    _sync(client, monkeypatch, CHASE_GONE)

    # Chase appears, so the sync fetches again from the first-sync window. A
    # note on that answer is about the wider request, not a bank.
    day["date"] = THURSDAY
    answers = iter([FIXTURE, _with(errors=["The date range was capped."])])
    monkeypatch.setattr(httpx, "get", lambda *a, **k: httpx.Response(200, json=next(answers)))
    assert client.post("/api/sync").status_code == 200
    assert next(answers, None) is None  # both fetches happened
    assert client.get("/api/home").json()["sync_note"] is None


# --- edge cases ----------------------------------------------------------------------


def test_a_message_naming_two_accounts_names_their_bank_once(client, monkeypatch, day):
    _sync(client, monkeypatch, FIXTURE)

    day["date"] = THURSDAY
    _sync(client, monkeypatch, AMEX_ERROR)
    assert client.get("/api/home").json()["sync_note"] == (
        "American Express hasn't updated since Tuesday. "
        "Reconnecting it at SimpleFIN usually fixes this."
    )
    assert _health(client, AMEX_PLATINUM)["problem"] == "bank_error"
    assert _health(client, AMEX_GOLD)["problem"] == "bank_error"
    assert _health(client, CHASE)["note"] is None
    assert _health(client, VENTURE_X)["note"] is None


def test_a_message_that_names_no_account_is_quoted_on_home_and_cleared_by_a_clean_sync(
    client, monkeypatch, day
):
    day["date"] = THURSDAY
    _sync(client, monkeypatch, GENERAL_NOTE)
    for row in client.get("/api/accounts").json():
        assert row["sync_health"]["note"] is None
        assert row["sync_health"]["last_ok_on"] == "2026-11-26"
    assert client.get("/api/home").json()["sync_note"] == (
        "SimpleFIN left a note on the last sync: “You must reauthenticate.”"
    )

    day["date"] = FRIDAY
    _sync(client, monkeypatch, FIXTURE)
    assert client.get("/api/home").json()["sync_note"] is None
    conn = db.connect()
    try:
        assert "sync_notes" not in users.get_meta(conn, users.get_or_create_user(conn))
    finally:
        conn.close()


def test_a_sync_that_fails_outright_changes_no_account_and_not_last_synced(
    client, monkeypatch, day
):
    _sync(client, monkeypatch, FIXTURE)
    last = client.get("/api/profile").json()["last_synced_at"]
    assert isinstance(last, int)

    day["date"] = THURSDAY
    monkeypatch.setattr(httpx, "get", lambda *a, **k: httpx.Response(403))
    assert client.post("/api/sync").status_code == 400
    assert client.get("/api/profile").json()["last_synced_at"] == last
    chase = _health(client, CHASE)
    assert chase["last_ok_on"] == "2026-11-24"
    assert chase["problem"] is None


def test_last_synced_comes_from_the_engine(client, monkeypatch):
    assert client.get("/api/profile").json()["last_synced_at"] is None
    before = int(time.time())
    body = _sync(client, monkeypatch, FIXTURE)
    after = int(time.time()) + 1
    assert isinstance(body["last_synced_at"], int)
    assert before <= body["last_synced_at"] <= after
    assert client.get("/api/profile").json()["last_synced_at"] == body["last_synced_at"]


def test_syncing_an_old_month_leaves_sync_health_alone(client, monkeypatch, day):
    _sync(client, monkeypatch, FIXTURE)

    day["date"] = THURSDAY
    _bank_sends(monkeypatch, BANK_ERROR)
    assert client.post("/api/sync/month", json={"month": "2026-10"}).status_code == 200
    assert _health(client, CHASE)["problem"] is None


def test_a_bank_message_never_reaches_the_api_with_a_password_in_it(client, monkeypatch, day):
    payload = _with(errors=[
        ("Connection to Chase may need attention. "
         "Sign in at https://user:secret@bridge.simplefin.org/connect\u0007 now")
    ])
    _sync(client, monkeypatch, payload)

    assert "secret" not in client.get("/api/accounts").text
    assert "secret" not in client.get("/api/export").text


def test_home_claims_everything_is_synced_only_when_it_is(client, monkeypatch):
    seen = []
    real_pick = routes.pick
    monkeypatch.setattr(routes, "pick", lambda **f: seen.append(f["synced"]) or real_pick(**f))

    client.get("/api/home")
    _sync(client, monkeypatch, FIXTURE)
    client.get("/api/home")
    _sync(client, monkeypatch, BANK_ERROR)
    client.get("/api/home")
    assert seen == [False, True, False]


def test_a_sync_records_who_updated_and_keeps_unnamed_messages_on_the_user(
    tmp_path, monkeypatch, caplog
):
    monkeypatch.setenv("BLITZAVE_HOME", str(tmp_path))
    simplefin.store_access_url("https://u:p@bridge.simplefin.org/simplefin")
    caplog.set_level(logging.WARNING)

    _bank_sends(monkeypatch, _with(errors=[
        "Connection to Chase may need attention", "You must reauthenticate."
    ]))
    jobs.sync()
    conn = db.connect()
    try:
        states = accounts.sync_states(conn)
        meta = users.get_meta(conn, users.get_or_create_user(conn))
        assert states[CHASE] == {"ok_on": None, "problem": "bank_error"}
        assert states[VENTURE_X] == {"ok_on": date.today().isoformat(), "problem": None}
        assert meta["sync_notes"] == ["You must reauthenticate."]
        assert "SimpleFIN said: You must reauthenticate." in caplog.text

        _bank_sends(monkeypatch, FIXTURE)
        jobs.sync()
        assert accounts.sync_states(conn)[CHASE] == {
            "ok_on": date.today().isoformat(), "problem": None
        }
        assert "sync_notes" not in users.get_meta(conn, users.get_or_create_user(conn))
    finally:
        conn.close()


# --- refine: pure ---------------------------------------------------------------------


def _account(id, bank=None, issuer=None, name="Checking ...1234"):
    return {"id": id, "simplefin_name": name, "bank_name": bank, "issuer_name": issuer}


def test_after_sync_keeps_the_last_good_day_for_an_account_that_did_not_update():
    a, b = _account("A", bank="Chase"), _account("B", issuer="Harbor Bank")
    previous = {"A": {"ok_on": "2026-11-20"}, "B": {"ok_on": "2026-11-20"}}
    message = "Connection to Chase may need attention"
    states, notes = sync_health.after_sync([a, b], previous, {"A", "B"}, [message], THURSDAY)
    assert states["A"] == {"ok_on": "2026-11-20", "problem": "bank_error"}
    assert states["B"] == {"ok_on": "2026-11-26", "problem": None}
    assert notes == []


def test_an_account_left_out_of_the_answer_is_missing():
    a, b = _account("A", bank="Chase"), _account("B", issuer="Harbor Bank")
    previous = {"A": {"ok_on": "2026-11-20"}, "B": {"ok_on": "2026-11-20"}}
    states, _ = sync_health.after_sync([a, b], previous, {"B"}, [], THURSDAY)
    assert states["A"] == {"ok_on": "2026-11-20", "problem": "missing"}


def test_an_account_seen_for_the_first_time_with_a_message_has_no_good_day_yet():
    a = _account("A", bank="Chase")
    states, _ = sync_health.after_sync(
        [a], {}, {"A"}, ["Connection to Chase may need attention"], THURSDAY
    )
    assert states["A"]["ok_on"] is None
    assert states["A"]["problem"] == "bank_error"


def test_messages_that_name_no_account_come_back_as_notes():
    a = _account("A", bank="Chase")
    _, notes = sync_health.after_sync(
        [a], {}, {"A"},
        ["You must reauthenticate.", "Connection to Chase may need attention"], THURSDAY,
    )
    assert notes == ["You must reauthenticate."]


def test_a_bank_is_named_only_as_whole_words():
    assert sync_health.names("Ally needs you to sign in", "Ally")
    assert sync_health.names("connection to CHASE needs attention", "Chase")
    assert sync_health.names("H&R Block is down", "H&R Block")
    assert not sync_health.names("Totally routine maintenance", "Ally")
    assert not sync_health.names("anything", "")


def test_an_unknown_bank_is_called_by_simplefins_name_for_the_account():
    # Not the user's own name: SimpleFIN's messages don't know that one.
    unknown = {"bank_name": "Unknown", "issuer_name": None, "name": "Travel card",
               "simplefin_name": "Venture X (1863)"}
    assert sync_health.label(unknown) == "Venture X (1863)"
    assert sync_health.label(unknown | {"issuer_name": "Capital One"}) == "Capital One"


def test_quiet_names_each_bank_once_with_the_latest_good_day():
    accts = [
        _account("A", bank="Chase"), _account("B", bank="Chase"),
        _account("C", issuer="Harbor Bank"), _account("D", issuer="Cedar Financial"),
    ]
    states = {
        "A": {"ok_on": "2026-11-20", "problem": "missing"},
        "B": {"ok_on": "2026-11-24", "problem": "bank_error"},
        "C": {"ok_on": None, "problem": "bank_error"},
        "D": {"ok_on": "2026-11-26", "problem": None},
    }
    assert sync_health.quiet(accts, states) == {
        "names": ["Chase", "Harbor Bank"], "ok_on": "2026-11-24"
    }
    assert sync_health.quiet(accts, {"D": states["D"]}) is None
    assert sync_health.quiet(accts, {}) is None
    assert sync_health.quiet(accts, {"C": states["C"]}) == {
        "names": ["Harbor Bank"], "ok_on": None
    }


# --- words ----------------------------------------------------------------------------


def test_since_says_today_yesterday_a_weekday_then_a_date():
    assert words.since("2026-11-26", THURSDAY) == "earlier today"
    assert words.since("2026-11-27", THURSDAY) == "earlier today"
    assert words.since("2026-11-25", THURSDAY) == "yesterday"
    assert words.since("2026-11-24", THURSDAY) == "Tuesday"
    assert words.since("2026-11-20", THURSDAY) == "Friday"
    assert words.since("2026-11-19", THURSDAY) == "November 19"
    assert words.since("2025-12-30", THURSDAY) == "December 30, 2025"


def test_the_line_is_the_spec_line_and_reads_as_an_ally():
    lines = [
        words.quiet_line(["Chase"], "2026-11-24", THURSDAY),
        words.quiet_line(["Chase", "Harbor Bank"], "2026-11-25", THURSDAY),
        words.quiet_line(["Chase", "Harbor Bank", "Cedar Financial"], "2026-11-25", THURSDAY),
        words.quiet_line(["Chase"], None, THURSDAY),
    ]
    assert lines[0] == LINE
    assert lines[1] == (
        "Chase and Harbor Bank haven't updated since yesterday. "
        "Reconnecting them at SimpleFIN usually fixes this."
    )
    assert lines[2].startswith("Chase, Harbor Bank and Cedar Financial haven't")
    assert lines[3] == (
        "Chase isn't updating right now. Reconnecting it at SimpleFIN usually fixes this."
    )
    note = words.note_line("You must reauthenticate.")
    assert note == "SimpleFIN left a note on the last sync: “You must reauthenticate.”"
    for line in lines:
        assert not assistant.NOT_ALLY.search(line)
        assert "!" not in line
        assert "error" not in line.lower()
        assert "fail" not in line.lower()
