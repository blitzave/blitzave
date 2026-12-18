import sqlite3

import pytest

from blitzave.sources.base import AccountRow
from blitzave.store import accounts, db, ingest, users


@pytest.fixture
def conn(tmp_path):
    connection = sqlite3.connect(tmp_path / "test.db")
    connection.execute("PRAGMA foreign_keys = ON")
    db.migrate(connection)
    yield connection
    connection.close()


@pytest.fixture
def user_id(conn):
    return users.get_or_create_user(conn)


def _make_checking_account(conn, user_id, external_id="ACT-1", account_number="1234"):
    """Returns the internal integer id (for direct SQL assertions in these
    tests) — callers address update_account_type by external_id, since
    that's the public identifier now."""
    return ingest.upsert_account(
        conn,
        user_id,
        AccountRow(
            external_id=external_id,
            account_type="asset",
            account_number=account_number,
            bank_name="Chase",
            asset_type="checking",
            meta={"name": f"Checking ...{account_number}"},
        ),
    )


def test_list_accounts_shows_asset_and_liability_fields(conn, user_id):
    _make_checking_account(conn, user_id)

    rows = accounts.list_accounts(conn)

    assert rows == [
        {
            "id": "ACT-1",  # SimpleFIN's own account id, not an internal sequential one
            "account_type": "asset",
            "account_number": "1234",
            "name": "Checking ...1234",  # SimpleFIN's, until the user gives it one
            "simplefin_name": "Checking ...1234",
            "display_name": "asset-1234",
            "bank_name": "Chase",
            "asset_type": "checking",
            "issuer_name": None,
            "liability_type": None,
            "balance_cents": None,  # no balances synced in this test
            "balance_as_of": None,
            "job_guessed": False,  # this row's meta has no flag
        }
    ]


def test_update_account_type_corrects_subtype_within_same_type(conn, user_id):
    account_id = _make_checking_account(conn, user_id)

    accounts.update_account_type(conn, "ACT-1", "asset", "savings", None)

    row = conn.execute(
        "SELECT a.account_type, assets.asset_type, assets.bank_name "
        "FROM accounts a JOIN assets ON assets.account_id = a.id WHERE a.id = ?",
        (account_id,),
    ).fetchone()
    assert row == ("asset", "savings", "Chase")  # bank_name preserved


def test_update_account_type_flips_asset_to_liability(conn, user_id):
    account_id = _make_checking_account(conn, user_id)

    accounts.update_account_type(conn, "ACT-1", "liability", None, "credit_card")

    account_type = conn.execute(
        "SELECT account_type FROM accounts WHERE id = ?", (account_id,)
    ).fetchone()[0]
    assert account_type == "liability"

    assert conn.execute(
        "SELECT 1 FROM assets WHERE account_id = ?", (account_id,)
    ).fetchone() is None

    liability = conn.execute(
        "SELECT issuer_name, liability_type FROM liabilities WHERE account_id = ?",
        (account_id,),
    ).fetchone()
    # the institution travels with the account: the bank becomes the issuer
    assert liability == ("Chase", "credit_card")


def test_update_account_type_round_trip_keeps_the_institution(conn, user_id):
    account_id = _make_checking_account(conn, user_id)

    accounts.update_account_type(conn, "ACT-1", "liability", None, "credit_card")
    accounts.update_account_type(conn, "ACT-1", "asset", "checking", None)

    bank_name = conn.execute(
        "SELECT bank_name FROM assets WHERE account_id = ?", (account_id,)
    ).fetchone()[0]
    assert bank_name == "Chase"  # not replaced by the account's own name


def test_update_account_type_raises_not_found_for_unknown_id(conn):
    with pytest.raises(accounts.AccountNotFoundError):
        accounts.update_account_type(conn, "ACT-nonexistent", "asset", "checking", None)


def test_update_account_type_raises_conflict_on_display_name_collision(conn, user_id):
    # two accounts that would both become "liability-1234" after the correction
    checking_id = _make_checking_account(conn, user_id, external_id="ACT-1", account_number="1234")
    _ = ingest.upsert_account(
        conn,
        user_id,
        AccountRow(
            external_id="ACT-2",
            account_type="liability",
            account_number="1234",
            issuer_name="Amex",
            liability_type="credit_card",
        ),
    )

    with pytest.raises(accounts.AccountConflictError):
        accounts.update_account_type(conn, "ACT-1", "liability", None, "credit_card")

    # the failed correction must not have partially applied
    account_type = conn.execute(
        "SELECT account_type FROM accounts WHERE id = ?", (checking_id,)
    ).fetchone()[0]
    assert account_type == "asset"


def _names(conn):
    return [(a["name"], a["simplefin_name"]) for a in accounts.list_accounts(conn)]


def test_the_users_own_name_leads_and_simplefins_stays(conn, user_id):
    _make_checking_account(conn, user_id)
    _make_checking_account(conn, user_id, external_id="ACT-2", account_number="5678")

    accounts.rename_account(conn, "ACT-1", "Everyday")
    accounts.rename_account(conn, "ACT-2", "Everyday")  # SimpleFIN's name tells them apart
    assert _names(conn) == [("Everyday", "Checking ...1234"), ("Everyday", "Checking ...5678")]

    accounts.rename_account(conn, "ACT-1", None)
    assert _names(conn)[0] == ("Checking ...1234", "Checking ...1234")


def test_an_account_with_no_name_at_all_can_still_be_named(conn, user_id):
    ingest.upsert_account(conn, user_id, AccountRow(
        external_id="ACT-1", account_type="asset", account_number="1234",
        bank_name="Chase", asset_type="checking"))
    assert _names(conn) == [("asset-1234", "asset-1234")]
    accounts.rename_account(conn, "ACT-1", "Everyday")
    assert _names(conn) == [("Everyday", "asset-1234")]


def test_a_sync_and_a_type_change_leave_the_users_name_alone(conn, user_id):
    account_id = _make_checking_account(conn, user_id)
    accounts.rename_account(conn, "ACT-1", "Everyday")

    _make_checking_account(conn, user_id)  # the next sync sends the same account again
    accounts.set_sync_states(conn, {"ACT-1": {"ok_on": "2026-12-01", "problem": None}})
    accounts.update_account_type(conn, "ACT-1", "liability", None, "credit_card")

    assert _names(conn) == [("Everyday", "Checking ...1234")]
    issuer = conn.execute(
        "SELECT issuer_name FROM liabilities WHERE account_id = ?", (account_id,)
    ).fetchone()[0]
    assert issuer == "Chase"  # the bank, never the user's name


def test_rename_raises_not_found_for_unknown_id(conn):
    for name in ("Everyday", None):
        with pytest.raises(accounts.AccountNotFoundError):
            accounts.rename_account(conn, "ACT-nonexistent", name)


def test_sync_states_are_empty_until_a_sync_records_one(conn, user_id):
    _make_checking_account(conn, user_id)
    assert accounts.sync_states(conn) == {"ACT-1": {}}


def test_set_sync_states_replaces_only_the_sync_state(conn, user_id):
    _make_checking_account(conn, user_id)
    broken = {"ok_on": "2026-11-24", "problem": "bank_error"}
    accounts.set_sync_states(conn, {"ACT-1": broken})
    assert accounts.sync_states(conn) == {"ACT-1": broken}

    clean = {"ok_on": "2026-11-26", "problem": None}
    accounts.set_sync_states(conn, {"ACT-1": clean})
    assert accounts.sync_states(conn) == {"ACT-1": clean}
    assert accounts.list_accounts(conn)[0]["name"] == "Checking ...1234"
