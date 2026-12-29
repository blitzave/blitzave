import base64
import binascii
import hashlib
import re
from datetime import UTC, date, datetime
from urllib.parse import urlsplit, urlunsplit

import httpx
import keyring
from keyring.errors import KeyringError

from blitzave import keychain
from blitzave.api.money import parse_amount
from blitzave.sources.base import AccountRow, BalanceRow, Fetched, SkippedAccount, TxRow

KEYRING_USERNAME = "simplefin_access_url"

# Satisfies sources.base.Source's shape (name + fetch(since)) by convention —
# there's only one source so far, so jobs.py calls this module directly
# rather than through the Protocol. Formalize when a second source exists.
name = "simplefin"

_LAST_FOUR_DIGITS = re.compile(r"(\d{4})(?!.*\d)")

# A SimpleFIN message is shown to the user, so it's cleaned first (the
# protocol asks for it): web addresses and anything shaped like
# user:password@host are taken out, characters that hide, flip or break
# text become spaces, and it's cut to a sentence's length.
_LINK = re.compile(r"[a-z][a-z0-9+.-]*://\S+|\S+:\S+@\S+|www\.\S+", re.IGNORECASE)
_HIDDEN = re.compile(
    "[\x00-\x1f\x7f-\x9f\u00ad\u061c\u180e\u200b-\u200f\u202a-\u202e"
    "\u2060-\u206f\ufeff\U000e0000-\U000e007f]"
)
MESSAGE_MAX = 200


def clean_message(message) -> str | None:
    """One SimpleFIN error string, safe to keep and show. None if it isn't
    text or nothing is left."""
    if not isinstance(message, str):
        return None
    text = _HIDDEN.sub(" ", message)
    text = _LINK.sub("(link removed)", text)
    text = " ".join(text.split())
    if len(text) > MESSAGE_MAX:
        text = text[: MESSAGE_MAX - 1].rstrip() + "…"
    return text or None


class SimpleFinError(Exception):
    """Base error for anything that goes wrong talking to SimpleFIN."""


class ClaimAlreadyUsedError(SimpleFinError):
    """The setup token was already claimed, or was never valid."""


class NotConnectedError(SimpleFinError):
    """No SimpleFIN access URL is stored yet; call connect() first."""


class NotSavedError(SimpleFinError):
    """The token was claimed, but the keychain didn't keep what it bought."""


class AccessRevokedError(SimpleFinError):
    """SimpleFIN access was revoked (403 on /accounts); the user must reconnect."""


class SubscriptionRequiredError(SimpleFinError):
    """The user's SimpleFIN subscription needs payment (402)."""


def _require_https(url: str, error: str) -> None:
    """A setup token is just an address, so a made-up one could point
    anywhere: at a server on the user's own network, or at a fake bank. Only
    an https address is ever called. (Any host is allowed: SimpleFIN is an
    open protocol, and some people run their own bridge.)"""
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        raise SimpleFinError(error)


def claim_access_url(setup_token: str) -> str:
    """Exchange a one-time setup token for a SimpleFIN access URL.

    The setup token is Base64 of the claim URL. Claiming it is a one-time
    action: a second claim with the same token returns 403.
    """
    try:
        claim_url = base64.b64decode(setup_token, validate=True).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError) as e:
        raise SimpleFinError(f"setup token is not valid base64: {e}") from e
    _require_https(claim_url, "This doesn't look like a SimpleFIN setup token. Copy it again from SimpleFIN Bridge.")

    try:
        response = httpx.post(claim_url)
    except httpx.HTTPError as e:
        raise SimpleFinError(f"could not reach SimpleFIN: {e}") from e

    if response.status_code == 403:
        raise ClaimAlreadyUsedError(
            "This setup token was already used or is invalid. Disable it in "
            "SimpleFIN Bridge and create a new one."
        )
    if response.status_code != 200:
        # The status only, never the body: whatever answered is shown no
        # further than this line.
        raise SimpleFinError(f"SimpleFIN claim failed with status {response.status_code}")

    access_url = response.text.strip()
    _require_https(access_url, "SimpleFIN didn't send back a secure (https) address, so nothing was saved.")
    return access_url


def access_url_hash(access_url: str) -> str:
    """A non-secret fingerprint of the access URL, safe to store in the database."""
    return hashlib.sha256(access_url.encode("utf-8")).hexdigest()


def store_access_url(access_url: str) -> None:
    keyring.set_password(keychain.SERVICE, KEYRING_USERNAME, access_url)


def load_access_url() -> str | None:
    return keyring.get_password(keychain.SERVICE, KEYRING_USERNAME)


def is_connected() -> bool:
    return load_access_url() is not None


def connect(setup_token: str) -> str:
    """Claim a setup token, store the access URL in the keychain, and return
    its hash (the only part of this that's safe to persist elsewhere)."""
    access_url = claim_access_url(setup_token)
    try:
        store_access_url(access_url)
    except (KeyringError, OSError) as e:  # OSError: the file, with no keychain
        # The token is spent, so trying it again can't work. Never e's words:
        # they can name the store.
        raise NotSavedError(
            "This device's keychain didn't save the connection. That setup token is "
            "used up now, so make a new one at SimpleFIN and try again."
        ) from e
    return access_url_hash(access_url)


def _split_credentials(access_url: str) -> tuple[str, str, str]:
    """Pull HTTP Basic credentials out of the access URL so the request URL
    itself (which might end up in an error message or a log line) never
    carries them — only the Authorization header does."""
    parts = urlsplit(access_url)
    netloc = parts.hostname or ""
    if parts.port:
        netloc = f"{netloc}:{parts.port}"
    base_url = urlunsplit((parts.scheme, netloc, parts.path.rstrip("/"), "", ""))
    return base_url, parts.username or "", parts.password or ""


# Names of accounts BlitZave doesn't track yet (investment, retirement, loans),
# matched as whole words. A bare substring test dropped "Admiral Checking" and
# "Miranda's Savings" because both hold "ira". \b won't do: it can't see the
# end of "401(k)" (a ")" is not a word character), so the edges are spelled
# out: not preceded or followed by a letter or digit. "invest" is the start of
# a word (investment, investing, investor), so it has no right edge.
_SKIPPED = re.compile(
    r"(?<![a-z0-9])(?:ira|roth|401k|401\(k\)|brokerage|retirement|mortgage|loans?"
    r"|invest[a-z]*)(?![a-z0-9])",
    re.IGNORECASE,
)
_SHARE = re.compile(r"\bshare\b", re.IGNORECASE)


def _is_skipped(name: str) -> bool:
    """True for a name BlitZave doesn't track yet (TODOS.md P1.15 for the
    retirement ones)."""
    return _SKIPPED.search(name) is not None


def _guess_account_kind(name: str) -> tuple[str, str] | None:
    """SimpleFIN gives an account name, not a type. This is a guess; the user
    corrects it with PATCH /api/accounts/{id}. Returns None for accounts that
    aren't supported in the MVP (investment, loan), which get no accounts row
    at all, per AGENTS.md's "Supported accounts only" note.

    Real card products are branded unpredictably ("Venture X", "Platinum
    Card", "Sapphire Reserve") so matching credit-card keywords misses most
    of them. Cash accounts are easier to name: "checking" and "saving", plus
    a credit union's "share draft" (its checking), "money market" and plain
    "share" (its savings). Everything else is a liability credit card."""
    if _is_skipped(name):
        return None
    lowered = name.lower()
    if "checking" in lowered or "share draft" in lowered:
        return "asset", "checking"
    if "saving" in lowered or "money market" in lowered or _SHARE.search(lowered):
        return "asset", "savings"
    return "liability", "credit_card"


def _account_number(external_id: str, name: str) -> tuple[str, str]:
    """SimpleFIN doesn't expose an account number field at all — only an
    opaque id and a human name. Most banks' names happen to end in the real
    last 4 digits (e.g. "Checking ...1234"); fall back to the id's last 4
    characters when the name doesn't have them, so display_name stays
    unique. The fallback is flagged in meta so it's never mistaken for a
    real account number later."""
    match = _LAST_FOUR_DIGITS.search(name)
    if match:
        return match.group(1), "name"
    return external_id[-4:], "simplefin_id_fallback"


def _local_date(epoch_seconds: int) -> str:
    """A real moment (a balance's `balance-date`) as the laptop's day."""
    return datetime.fromtimestamp(epoch_seconds).date().isoformat()


def _bank_date(epoch_seconds: int) -> str:
    """The day a bank's stamp names: its date in UTC, never in the laptop's
    time zone. Banks send a day, not a moment: Amex and Capital One stamp
    noon UTC, Fidelity and Bread midnight Eastern, and Chase its own Eastern
    clock written as if it were UTC. In UTC each one lands on the bank's day
    (checked on 90 days of real rows, TODOS.md P1.17); west of Eastern,
    local time puts some a day early. So there's no time of day to keep."""
    return datetime.fromtimestamp(epoch_seconds, UTC).date().isoformat()


def parse_fetched(payload: dict) -> Fetched:
    account_rows: list[AccountRow] = []
    tx_rows: list[TxRow] = []
    balance_rows: list[BalanceRow] = []
    skipped: list[SkippedAccount] = []

    for account in payload.get("accounts", []):
        external_id = account["id"]
        name = account.get("name", "")
        org_name = (account.get("org") or {}).get("name") or "Unknown"
        kind = _guess_account_kind(name)
        if kind is None:
            # Investment or loan: not ingested in the MVP, but named to the user.
            bank = (account.get("org") or {}).get("name")  # no "Unknown": the line omits it
            skipped.append(SkippedAccount(name=name, bank_name=bank))
            continue
        account_type, subtype = kind
        account_number, account_number_source = _account_number(external_id, name)

        account_rows.append(
            AccountRow(
                external_id=external_id,
                account_type=account_type,
                account_number=account_number,
                bank_name=org_name if account_type == "asset" else None,
                asset_type=subtype if account_type == "asset" else None,
                issuer_name=org_name if account_type == "liability" else None,
                liability_type=subtype if account_type == "liability" else None,
                # job_guessed: the job is our guess, so the Accounts page asks about
                # it. parse_fetched only builds rows; the flag lands on first insert.
                meta={
                    "name": name,
                    "account_number_source": account_number_source,
                    "job_guessed": True,
                },
            )
        )

        currency = account.get("currency") or "USD"
        for txn in account.get("transactions", []):
            amount_cents = parse_amount(txn["amount"])
            if amount_cents == 0:
                continue  # transactions table requires a nonzero signed amount
            # A pending row has no posted day: SimpleFIN sends 0 for it.
            pending = bool(txn.get("pending")) or not txn["posted"]
            # transacted_at is optional in SimpleFIN; the day the bank
            # posted it stands in.
            purchased_at = txn.get("transacted_at") or txn["posted"]
            if not purchased_at:
                continue  # pending with no day at all: it comes in once it posts
            tx_rows.append(
                TxRow(
                    account_external_id=external_id,
                    external_id=txn["id"],
                    amount_cents=amount_cents,
                    currency=currency,
                    transaction_type="debit" if amount_cents < 0 else "credit",
                    purchased_on=_bank_date(purchased_at),
                    bank_posted_on=None if pending else _bank_date(txn["posted"]),
                    status="pending" if pending else "posted",
                    description=txn.get("description") or "",
                    merchant_name=txn.get("payee"),
                )
            )

        if "balance" in account and "balance-date" in account:
            balance_rows.append(
                BalanceRow(
                    account_external_id=external_id,
                    as_of=_local_date(account["balance-date"]),
                    balance_cents=parse_amount(account["balance"]),
                )
            )

    raw = payload.get("errors")
    cleaned = (clean_message(m) for m in (raw if isinstance(raw, list) else []))
    errors = list(dict.fromkeys(m for m in cleaned if m))  # once each, in order
    return Fetched(
        accounts=account_rows, transactions=tx_rows, balances=balance_rows, errors=errors,
        skipped=skipped,
    )


def _utc_midnight(day: date) -> int:
    """Where a day starts on the banks' stamps (_bank_date), so a window holds
    exactly the rows dated inside it. SimpleFIN picks rows by purchase date."""
    return int(datetime(day.year, day.month, day.day, tzinfo=UTC).timestamp())


def fetch(since: date, until: date | None = None) -> Fetched:
    """Transactions, posted and pending, bought from `since` up to, but not
    including, `until` (no `until`: up to now)."""
    access_url = load_access_url()
    if access_url is None:
        raise NotConnectedError("not connected to SimpleFIN yet")

    _require_https(access_url, "The saved SimpleFIN connection isn't https. Reconnect with a new setup token.")
    base_url, username, password = _split_credentials(access_url)
    params = {"start-date": _utc_midnight(since), "pending": 1}
    if until is not None:
        params["end-date"] = _utc_midnight(until)

    try:
        response = httpx.get(
            f"{base_url}/accounts",
            params=params,
            auth=(username, password),
        )
    except httpx.HTTPError as e:
        raise SimpleFinError(f"could not reach SimpleFIN: {e}") from e

    if response.status_code == 403:
        raise AccessRevokedError(
            "SimpleFIN access was revoked. Reconnect with a new setup token."
        )
    if response.status_code == 402:
        raise SubscriptionRequiredError(
            "Your SimpleFIN subscription needs payment."
        )
    if response.status_code != 200:
        raise SimpleFinError(f"SimpleFIN fetch failed with status {response.status_code}")

    return parse_fetched(response.json())
