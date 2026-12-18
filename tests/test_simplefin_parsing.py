import json
import time
from datetime import date
from pathlib import Path

import pytest

from blitzave.sources import simplefin

FIXTURE = json.loads(
    (Path(__file__).parent / "fixtures" / "simplefin_accounts.json").read_text()
)

CHASE_CHECKING = "ACT-chase-0001"
AMEX_PLATINUM = "ACT-6a7c0c03-a7f8-4ca4-aa2d-06b7f44ec3a1"
AMEX_GOLD = "ACT-e8ae7e1e-05a2-4955-b472-74381d28f9b2"
CAPITAL_ONE_VENTURE_X = "ACT-a5ec3a62-0c88-4149-88b2-505a923c64fc"
FIDELITY_401K = "ACT-fidelity-401k"


def test_investment_accounts_are_skipped_entirely():
    fetched = simplefin.parse_fetched(FIXTURE)
    external_ids = {a.external_id for a in fetched.accounts}
    assert FIDELITY_401K not in external_ids
    assert all(b.account_external_id != FIDELITY_401K for b in fetched.balances)
    assert all(t.account_external_id != FIDELITY_401K for t in fetched.transactions)


def test_checking_account_classified_as_asset():
    fetched = simplefin.parse_fetched(FIXTURE)
    checking = next(a for a in fetched.accounts if a.external_id == CHASE_CHECKING)
    assert checking.account_type == "asset"
    assert checking.asset_type == "checking"
    assert checking.bank_name == "Chase"


def test_branded_card_without_card_keywords_still_classified_as_liability():
    # Regression: "Venture X" contains no "card"/"credit"/issuer keyword at
    # all — the old keyword-matching approach misclassified this as asset/
    # checking. Real cards are branded too unpredictably to keyword-match.
    fetched = simplefin.parse_fetched(FIXTURE)
    card = next(a for a in fetched.accounts if a.external_id == CAPITAL_ONE_VENTURE_X)
    assert card.account_type == "liability"
    assert card.liability_type == "credit_card"
    assert card.issuer_name == "Capital One"


def test_account_number_extracted_from_parenthesized_digits_in_name():
    fetched = simplefin.parse_fetched(FIXTURE)
    card = next(a for a in fetched.accounts if a.external_id == CAPITAL_ONE_VENTURE_X)
    assert card.account_number == "1863"
    assert card.meta["account_number_source"] == "name"


def test_a_pending_transaction_comes_in_as_pending():
    fetched = simplefin.parse_fetched(FIXTURE)
    pending = [t for t in fetched.transactions if t.status == "pending"]
    assert [t.external_id for t in pending] == ["TXN-chase-0003"]
    # chase: 3, one of them pending; amex platinum: 2; amex gold: 3; capital one: 3
    assert len(fetched.transactions) == 11


def test_transaction_amounts_and_sign_derived_type():
    fetched = simplefin.parse_fetched(FIXTURE)
    coffee = next(t for t in fetched.transactions if t.external_id == "TXN-chase-0001")
    assert coffee.amount_cents == -450
    assert coffee.transaction_type == "debit"

    payroll = next(t for t in fetched.transactions if t.external_id == "TXN-chase-0002")
    assert payroll.amount_cents == 150000
    assert payroll.transaction_type == "credit"


def test_refund_on_a_card_parses_as_a_credit():
    # real captured pair: a Walmart+ charge, then a statement credit for it
    fetched = simplefin.parse_fetched(FIXTURE)
    charge = next(t for t in fetched.transactions if t.external_id == "TRN-0981051b-e32e-48d0-a444-aecfeb0e099d")
    credit = next(t for t in fetched.transactions if t.external_id == "TRN-9bf55edc-dfed-4509-bbf5-6ab68a24f652")
    assert charge.amount_cents == -1402
    assert charge.transaction_type == "debit"
    assert credit.amount_cents == 1402
    assert credit.transaction_type == "credit"


def test_a_transaction_is_dated_by_its_purchase_and_keeps_the_posted_day():
    # the Walmart+ credit: bought 2026-10-20, posted by Amex the next day
    fetched = simplefin.parse_fetched(FIXTURE)
    credit = next(t for t in fetched.transactions if t.external_id == "TRN-9bf55edc-dfed-4509-bbf5-6ab68a24f652")
    assert credit.purchased_on == "2026-10-20"
    assert credit.bank_posted_on == "2026-10-21"


def test_without_a_purchase_date_the_posted_day_stands_in():
    fetched = simplefin.parse_fetched(FIXTURE)
    coffee = next(t for t in fetched.transactions if t.external_id == "TXN-chase-0001")
    assert coffee.purchased_on == coffee.bank_posted_on == "2025-09-30"


@pytest.fixture
def central_time(monkeypatch):
    """The laptop on US Central time, where midnight Eastern is 11 pm the day before."""
    if not hasattr(time, "tzset"):
        pytest.skip("Windows can't change its time zone for one process")
    monkeypatch.setenv("TZ", "America/Chicago")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def test_a_bank_that_stamps_midnight_eastern_keeps_its_day_on_central_time(central_time):
    # Fidelity and Bread send 05:00 UTC in winter (04:00 in summer): midnight
    # Eastern. Read in the laptop's time zone it was a day early (P1.17).
    payload = {"accounts": [{
        "id": "ACT-cash", "name": "Cash Management (6867)", "org": {"name": "Fidelity"},
        "currency": "USD", "transactions": [
            {"id": "T-winter", "amount": "962.00", "description": "DIRECT DEPOSIT",
             "posted": 1796187600, "transacted_at": 1796187600},  # 2026-12-02 05:00 UTC
            {"id": "T-summer", "amount": "962.00", "description": "DIRECT DEPOSIT",
             "posted": 1783396800, "transacted_at": 1783396800},  # 2026-07-07 04:00 UTC
        ],
    }]}
    dates = {t.external_id: t.purchased_on for t in simplefin.parse_fetched(payload).transactions}
    assert dates == {"T-winter": "2026-12-02", "T-summer": "2026-07-07"}


def test_a_window_holds_exactly_the_days_it_names(central_time):
    # Midnight Eastern on Dec 2 is 11 pm on Dec 1 in Central: asked for in
    # local time, a window starting Dec 2 would leave this Dec 2 row out.
    stamp = 1796187600
    assert simplefin._bank_date(stamp) == "2026-12-02"
    assert simplefin._utc_midnight(date(2026, 12, 2)) <= stamp < simplefin._utc_midnight(date(2026, 12, 3))


def test_balances_parsed_for_real_and_synthetic_accounts():
    fetched = simplefin.parse_fetched(FIXTURE)
    by_id = {b.account_external_id: b for b in fetched.balances}
    assert by_id[CHASE_CHECKING].balance_cents == 254310
    assert by_id[CAPITAL_ONE_VENTURE_X].balance_cents == -838788


def test_errors_come_through_cleaned():
    payload = {
        "accounts": [],
        "errors": [
            "Connection to Chase may need attention",
            "Sign in at https://u:secret@bridge.simplefin.org/connect now",
            "Write to u:secret@bridge.example for help",
            "Line one\nline\ttwo\u202e",
            "x" * 500,
            42,
            "   ",
            "Connection to Chase may need attention",
        ],
    }
    assert simplefin.parse_fetched(payload).errors == [
        "Connection to Chase may need attention",
        "Sign in at (link removed) now",
        "Write to (link removed) for help",
        "Line one line two",
        "x" * 199 + "…",
    ]


def test_the_fixture_has_no_errors():
    assert simplefin.parse_fetched(FIXTURE).errors == []


def test_no_errors_key_reads_as_none():
    assert simplefin.parse_fetched({"accounts": []}).errors == []


def test_more_hidden_characters_and_bare_www_links_are_taken_out():
    payload = {
        "accounts": [],
        "errors": ["a\ufeffb\u2060c\u061cd\u00ade\U000e0041f", "Visit www.example.com/login now"],
    }
    assert simplefin.parse_fetched(payload).errors == [
        "a b c d e f",
        "Visit (link removed) now",
    ]


def test_skipped_accounts_are_named_with_their_bank_and_bring_in_nothing():
    payload = {
        "accounts": [
            {
                "id": "ACT-roth",
                "name": "Roth IRA",
                "org": {"name": "Fidelity"},
                "balance": "100.00",
                "balance-date": 1766000000,
                "transactions": [
                    {"id": "T1", "posted": 1766000000, "amount": "-5.00", "description": "Fee"}
                ],
            },
            {"id": "ACT-mortgage", "name": "Mortgage", "currency": "USD"},
            {"id": "ACT-ok", "name": "Admiral Checking", "org": {"name": "Admiral CU"}},
        ]
    }
    fetched = simplefin.parse_fetched(payload)

    assert [(s.name, s.bank_name) for s in fetched.skipped] == [
        ("Roth IRA", "Fidelity"),
        ("Mortgage", None),  # no bank: the line names it alone
    ]
    assert [a.external_id for a in fetched.accounts] == ["ACT-ok"]
    assert fetched.transactions == [] and fetched.balances == []


def test_the_fixtures_401k_is_the_one_skipped_account():
    fetched = simplefin.parse_fetched(FIXTURE)
    assert [(s.name, s.bank_name) for s in fetched.skipped] == [("401k Rollover IRA", "Fidelity")]
