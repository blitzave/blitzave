import logging
import os
import threading
from collections import defaultdict
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import date, timedelta
from importlib import metadata
from pathlib import Path
from types import ModuleType

from blitzave import backup, demo
from blitzave.refine import sync_health
from blitzave.refine import transfers as match
from blitzave.refine.categorize import is_match, match_key
from blitzave.sources import github, simplefin
from blitzave.sources.base import AccountRow, Fetched
from blitzave.store import (
    accounts,
    categories,
    db,
    ingest,
    settings,
    transactions,
    transfers,
    users,
)

logger = logging.getLogger(__name__)

SYNC_JOB = "ingest"
MATCH_JOB = "match_transfers"  # its watermark only records that the one full pass ran
WATERMARK_OVERLAP_DAYS = 7  # banks post late; re-fetching the overlap is safe, upserts are idempotent
# How far back the very first sync reaches, before any watermark exists: today
# and the 88 days before it. SimpleFIN serves 90 days and adds a "date range was
# capped" note to a request that reaches further, which Home would quote. The
# window starts at midnight UTC, up to half a day before the laptop's, so the
# 89th day back could go over.
INITIAL_LOOKBACK_DAYS = 88

# A sync reaches back to the oldest pending row, so it's seen posting however
# late that is, but no further than this: a pending row older than that may
# never post (a brokerage can keep some for weeks). SimpleFIN adds a "date range"
# note past 45 days, which Home would quote; 43 leaves room for midnight UTC.
PENDING_LOOKBACK_DAYS = 43

DEMO_ONLY = "This demo can't hold your data. Stop it and run `blitzave` instead."


@dataclass(frozen=True)
class Profile:
    """Which data the app is showing: Live, the user's own money, or Demo, a
    made-up household (blitzave.demo). Same engine, same pages; these fields
    are the differences. Demo also starts over every time it opens: see
    open_profile."""

    name: str  # "live" or "demo"
    home: Path  # its data folder; BLITZAVE_HOME points here while it's open
    source: ModuleType | None  # its bank (sources.simplefin); None: nothing to sync


# start() makes the real ones. Until then (in tests, say) Live is showing, in
# whatever folder BLITZAVE_HOME names, and there's no Demo to switch to.
# Nothing moves BLITZAVE_HOME before start(): open_live() does nothing when
# Live is already showing, and there's no DEMO to open.
PROFILE = Profile("live", db.home_path(), simplefin)  # the one showing
LIVE: Profile | None = PROFILE  # None: `blitzave --demo`, which has no Live
DEMO: Profile | None = None


class ConnectError(Exception):
    """Connecting to SimpleFIN failed for a reason the user can fix."""


class SyncError(Exception):
    """Syncing failed for a reason the user can fix (not connected, revoked access, ...).
    `problem` names it when it's the connection itself: "missing" (no token in
    the keychain), "revoked" or "payment". None for anything else (offline, say)."""

    def __init__(self, message: str, problem: str | None = None):
        super().__init__(message)
        self.problem = problem


class SyncRunning(Exception):
    """A sync is already running. Not a SyncError: nothing the user can fix,
    only wait; the API answers 409 rather than 400."""


class UpdateCheckError(Exception):
    """The opt-in update check couldn't get an answer from GitHub."""


class DemoOnlyError(Exception):
    """`blitzave --demo` was asked to become the real setup; it never does."""


# One sync at a time. The startup sync runs behind Home on its own thread, so
# it and the Sync button (or sync_month) could overlap; two syncs would fetch
# and write the same rows. Taken without waiting: the second one is refused
# (SyncRunning), not queued.
_sync_lock = threading.Lock()


def is_syncing() -> bool:
    return _sync_lock.locked()


@contextmanager
def no_sync_meanwhile():
    """Holds the sync lock, so no sync starts until the block ends; refuses
    (SyncRunning) when one is running now. For work that replaces the data."""
    if not _sync_lock.acquire(blocking=False):
        raise SyncRunning("A sync is running. Try again when it has finished.")
    try:
        yield
    finally:
        _sync_lock.release()


def simplefin_connected() -> bool:
    """Whether a SimpleFIN token is saved, whichever profile is showing."""
    return simplefin.is_connected()


# users.meta key: why the last sync couldn't use the connection (a SyncError's
# `problem`). Kept, so Home can say it with Wi-Fi off, and without asking the
# keychain, which can prompt on macOS. A good sync or a new token clears it.
CONNECTION_PROBLEM = "connection_problem"


def connection_problem(connected: bool) -> str | None:
    """What's wrong with the bank connection, or None. `connected` is
    simplefin_connected(), asked once by the caller. A missing token shows here
    before any sync has met it, so the UI never takes a dropped connection for a
    first run; someone who never connected (only imported, say) has no hash."""
    if PROFILE.source is None:
        return None  # Demo has no bank
    conn = db.connect()
    try:
        user_id = users.get_or_create_user(conn)
        if not connected:
            return "missing" if users.get_simplefin_hash(conn, user_id) else None
        problem = users.get_meta(conn, user_id).get(CONNECTION_PROBLEM)
        return None if problem == "missing" else problem  # the token is back
    finally:
        conn.close()


def _remember_problem(conn, user_id: int, problem: str | None) -> None:
    """Keep what a failed sync found. Being offline says nothing about the
    connection, so it leaves what was known alone."""
    if problem is None:
        return
    if problem == "missing" and users.get_simplefin_hash(conn, user_id) is None:
        return  # never connected: nothing was lost
    users.update_meta(conn, user_id, {CONNECTION_PROBLEM: problem})


def start(demo_only: bool = False) -> Profile:
    """Open the profile to show at startup. Live when there's a token or a
    Live database: anyone with real data never sees made-up numbers, even if
    their keychain entry went missing. Demo otherwise, which is a fresh
    install. `blitzave --demo` is Demo in a temporary folder with a keychain
    in memory, and no Live to switch to; it never reads the real keychain."""
    global LIVE, DEMO
    if demo_only:
        LIVE = None
        DEMO = Profile("demo", demo.start_throwaway(), None)
    else:
        home = db.home_path()
        LIVE = Profile("live", home, simplefin)
        DEMO = Profile("demo", home / "demo", None)
    first = LIVE if live_has_data() else DEMO
    open_profile(first)
    if first is LIVE:
        _move_goose_settings_to_the_shared_file()
    return first


def shared_folder() -> Path:
    """Where what Live and Demo share is kept (store/settings.py): Live's
    folder, or the temporary one for `blitzave --demo`. While Live is showing
    that's where BLITZAVE_HOME points, which is also true before start()."""
    if PROFILE is LIVE:
        return db.home_path()
    return LIVE.home if LIVE is not None else DEMO.home


def _move_goose_settings_to_the_shared_file() -> None:
    """Goose's settings used to be in users.meta, inside Live's database.
    Both profiles read them from the shared file now; this moves them once."""
    if "goose" in settings.read(shared_folder()):
        return
    conn = db.connect()
    try:
        user_id = users.get_or_create_user(conn)
        saved = users.get_meta(conn, user_id).get("goose")
        if saved:
            settings.update(shared_folder(), {"goose": saved})
            users.update_meta(conn, user_id, {"goose": None})  # None removes the key
    finally:
        conn.close()


def live_has_data() -> bool:
    """Whether Live has anything to show: a saved token or a database. False
    for `blitzave --demo`, which has no Live and never reads the keychain."""
    if LIVE is None:
        return False
    return (LIVE.home / "blitzave.db").exists() or simplefin.is_connected()


def open_profile(profile: Profile) -> None:
    """Show this profile from now on. Nothing is deleted, except Demo's old
    household: Demo starts over every time it opens, as of today."""
    global PROFILE
    os.environ["BLITZAVE_HOME"] = str(profile.home)  # db reads it on every connect
    PROFILE = profile
    if profile is DEMO:
        start_demo_over(demo.build(date.today()))


def start_demo_over(household: Fetched) -> None:
    """Demo's database, made again: the household, then what a few months of
    use would have taught it (demo.set_up). Only ever Demo's own folder."""
    if PROFILE is not DEMO or (LIVE is not None and DEMO.home == LIVE.home):
        raise RuntimeError("only Demo's own database ever starts over")
    for name in ("blitzave.db", "blitzave.db-wal", "blitzave.db-shm"):
        (DEMO.home / name).unlink(missing_ok=True)
    conn = db.connect()
    try:
        _ingest(conn, users.get_or_create_user(conn), household)
    finally:
        conn.close()
    demo.set_up()


def open_live() -> None:
    """The user is bringing in their own data (a bank, or an export), and it
    belongs in Live. `blitzave --demo` has no Live, so it refuses."""
    if LIVE is None:
        raise DemoOnlyError(DEMO_ONLY)
    if PROFILE is not LIVE:
        open_profile(LIVE)


def connect_simplefin(setup_token: str) -> None:
    """Connect, or reconnect: the new token's access URL replaces the saved one,
    and nothing else in Live changes. A token that's refused leaves the old
    connection as it was."""
    if LIVE is None:
        # Refused before claiming: a setup token works only once.
        raise ConnectError("This demo can't connect a bank. Stop it and run `blitzave` instead.")
    # No sync meanwhile, also settled before claiming: one still running on the
    # old connection would fail after this and record a problem already fixed.
    with no_sync_meanwhile():
        _connect_simplefin(setup_token)


def _connect_simplefin(setup_token: str) -> None:
    try:
        # Claims, then keeps the access URL in the keychain, which Demo and
        # Live share. A bad token raises here, so Demo carries on as it was.
        simplefin_hash = simplefin.connect(setup_token)
    except simplefin.SimpleFinError as e:
        raise ConnectError(str(e)) from e
    open_live()  # the bank's data is Live's

    conn = db.connect()
    try:
        user_id = users.get_or_create_user(conn)
        users.set_simplefin_hash(conn, user_id, simplefin_hash)
        users.update_meta(conn, user_id, {CONNECTION_PROBLEM: None})  # None removes the key
    finally:
        conn.close()


def _sync_since(conn, today: date) -> date:
    watermark = ingest.get_watermark(conn, SYNC_JOB)
    if watermark is None:
        return today - timedelta(days=INITIAL_LOOKBACK_DAYS)
    since = date.fromisoformat(watermark) - timedelta(days=WATERMARK_OVERLAP_DAYS)
    reach = today - timedelta(days=PENDING_LOOKBACK_DAYS)
    pending = ingest.oldest_pending(conn, reach.isoformat())
    return min(since, date.fromisoformat(pending)) if pending else since


def _categorize(conn, user_id: int) -> int:
    """Give each uncategorized, unpaired row a rule's category: the rule with
    exactly the row's key if there is one, otherwise the oldest rule that
    matches (rules come oldest first). No match: it stays uncategorized."""
    rules = categories.list_rules(conn, user_id)
    assignments = {}
    for row in transactions.unpaired_descriptions(conn):
        if row["categories_set_by"] is not None:
            continue  # already decided — by the user, or by an earlier run
        key = match_key(row["description"])
        chosen = None
        for rule in rules:
            if rule["match_key"] == key:
                chosen = rule
                break
        if chosen is None:
            for rule in rules:
                if is_match(key, rule["match_key"]):
                    chosen = rule
                    break
        if chosen is not None:
            assignments[row["id"]] = chosen["category_id"]
    return categories.apply_rules(conn, assignments)


def _match_pairs(conn, user_id: int, fetched: Fetched) -> dict:
    """Link the other side of each new transaction. Every pair is one
    `transfers` row, whatever it's called when shown: two accounts make a
    transfer, one account a refund or credit.

    The first run looks at all history once. After that, only the fetched
    range matters, widened by two windows: a fetched row's candidate can sit
    one window earlier, and that candidate's own rivals one window before it."""
    if ingest.get_watermark(conn, MATCH_JOB) is None:
        start = None
    elif fetched.transactions:
        earliest = min(date.fromisoformat(t.purchased_on) for t in fetched.transactions)
        start = (earliest - timedelta(days=2 * match.WINDOW_DAYS)).isoformat()
    else:
        return {"transfers_matched": 0, "refunds_matched": 0}

    legs = [match.Leg(**row) for row in transfers.unlinked_legs(conn, start)]
    transfer_pairs, same_account_pairs = match.find_pairs(legs)
    transfers.create_rule_pairs(conn, user_id, transfer_pairs + same_account_pairs)
    ingest.set_watermark(conn, MATCH_JOB, date.today().isoformat())
    return {
        "transfers_matched": len(transfer_pairs),
        "refunds_matched": len(same_account_pairs),  # refunds and credits
    }


def _fetch(profile: Profile, since: date, until: date | None = None) -> Fetched:
    source = profile.source
    if source is None:
        raise SyncError("The demo has no bank to sync.")
    if not source.is_connected():
        raise SyncError("no SimpleFIN connection in the keychain", problem="missing")
    try:
        return source.fetch(since, until)
    except simplefin.AccessRevokedError as e:
        raise SyncError(str(e), problem="revoked") from e
    except simplefin.SubscriptionRequiredError as e:
        raise SyncError(str(e), problem="payment") from e
    except simplefin.SimpleFinError as e:
        raise SyncError(str(e)) from e


def _ingest(conn, user_id: int, fetched: Fetched) -> dict:
    """Upsert what SimpleFIN returned, link matched pairs, then
    categorize what's left. Idempotent, so
    fetching an overlapping range again never duplicates anything."""
    account_ids_by_external_id = {}
    for account_row in fetched.accounts:
        account_ids_by_external_id[account_row.external_id] = ingest.upsert_account(
            conn, user_id, account_row
        )

    for tx_row in fetched.transactions:
        account_id = account_ids_by_external_id.get(tx_row.account_external_id)
        if account_id is None:
            continue  # the account itself didn't parse into a row; skip its transactions too
        ingest.upsert_transaction(conn, user_id, account_id, tx_row)

    balanced = set()
    for balance_row in fetched.balances:
        account_id = account_ids_by_external_id.get(balance_row.account_external_id)
        if account_id is None:
            continue
        ingest.upsert_balance(conn, account_id, balance_row)
        balanced.add(account_id)
    # An account that just got a balance starts its balance check here, if it
    # hasn't (TODOS.md P0.11). After the transactions, so the start holds them.
    ingest.start_reconciling(conn, balanced)

    # Before categorize, so linked legs never get a category.
    matched = _match_pairs(conn, user_id, fetched)
    categorized = _categorize(conn, user_id)

    return {
        "accounts": len(fetched.accounts),
        "transactions": len(fetched.transactions),
        "balances": len(fetched.balances),
        **matched,
        "categorized": categorized,
    }


def _remove_vanished_pending(
    conn, fetched: Fetched, since: date, until: date | None = None
) -> int:
    """A pending row bought inside the window that the bank didn't send was
    canceled, or posted under another id: delete it (maintainer call,
    2026-12-11). Only from an account that came back with no problem, and
    from none at all when SimpleFIN reports one without saying whose it is:
    then a missing row may only mean a broken connection."""
    states, notes = sync_health.after_sync(
        accounts.list_accounts(conn), {}, {row.external_id for row in fetched.accounts},
        fetched.errors, date.today(),
    )
    if notes:
        return 0
    sent = defaultdict(set)
    for row in fetched.transactions:
        sent[row.account_external_id].add(row.external_id)
    return sum(
        ingest.remove_vanished_pending(
            conn, account_id, sent[account_id], since.isoformat(), until and until.isoformat()
        )
        for account_id, state in states.items()
        if state["problem"] is None
    )


def _record_sync_health(conn, user_id: int, fetched: Fetched, today: date) -> None:
    """Which accounts came back from this sync, and what SimpleFIN said
    (TODOS.md P0.10). Messages that name no account are kept on the user."""
    for message in fetched.errors:
        logger.warning("SimpleFIN said: %s", message)  # cleaned in sources/
    states, notes = sync_health.after_sync(
        accounts.list_accounts(conn),
        accounts.sync_states(conn),
        {row.external_id for row in fetched.accounts},
        fetched.errors,
        today,
    )
    accounts.set_sync_states(conn, states)
    users.update_meta(conn, user_id, {"sync_notes": notes or None})  # None removes the key


def sync() -> dict:
    """Run the pipeline steps that exist so far: ingest, match_transfers,
    categorize. detect joins when the detectors are built (see AGENTS.md
    "Refinement: the sync pipeline")."""
    if not _sync_lock.acquire(blocking=False):
        raise SyncRunning("A sync is already running.")
    try:
        return _sync()
    finally:
        _sync_lock.release()


def _sync() -> dict:
    # The profile and its database are read once: if the user opens Demo while
    # this runs, the rest of the sync still talks to Live's bank and writes
    # Live's database (db.connect() with no path would read BLITZAVE_HOME
    # again, which open_profile has moved).
    profile = PROFILE
    path = db.db_path()
    conn = db.connect(path)
    try:
        user_id = users.get_or_create_user(conn)
        today = date.today()
        since = usual_since = _sync_since(conn, today)
        fetched = usual = _fetch(profile, since)
        stored = ingest.simplefin_accounts(conn)
        returned = {row.external_id for row in fetched.accounts}

        # A bank linked again comes back under new ids: carry its stored account
        # over to them before ingest (same type and last four, so the same
        # display_name). "New" is judged on the ids stored before this join, so
        # a joined account still gets the wider fetch below to fill the gap.
        joined = _join_relinked_accounts(conn, usual.accounts, stored)

        # A new account (a bank added, or reconnected under new ids) gets the
        # same history a first-ever sync would, not just the days since the
        # last sync. Ingest is idempotent, so the wider fetch is used for all.
        first_window = today - timedelta(days=INITIAL_LOOKBACK_DAYS)
        if returned - stored.keys() and since > first_window:
            since = first_window
            fetched = _fetch(profile, since)
        _join_overlapping_rows(conn, fetched, joined)

        result = _ingest(conn, user_id, fetched)
        _record_sync_health(conn, user_id, usual, today)  # the fetch the pending cleanup uses
        result["pending_removed"] = _remove_vanished_pending(conn, usual, usual_since)
        if returned:  # an empty answer is a glitch, not every account leaving
            untracked = sorted(ingest.simplefin_accounts(conn).keys() - returned)
            users.update_meta(conn, user_id, {UNTRACKED_ACCOUNTS: untracked or None})
        if returned or usual.skipped:  # an answer of only an IRA still names it
            left_out = [{"name": a.name, "bank_name": a.bank_name} for a in usual.skipped]
            users.update_meta(conn, user_id, {SKIPPED_ACCOUNTS: left_out or None})
        ingest.set_watermark(conn, SYNC_JOB, today.isoformat())
        users.update_meta(conn, user_id, {CONNECTION_PROBLEM: None})
        return {**result, "accounts_joined": len(joined), "since": since.isoformat()}
    except SyncError as e:
        _remember_problem(conn, user_id, e.problem)
        raise
    finally:
        conn.close()


# users.meta key: stored accounts SimpleFIN left out of the last sync's answer
# (a sync never deletes an account; only the Remove button does).
UNTRACKED_ACCOUNTS = "untracked_accounts"


# users.meta key: the accounts the last sync's answer held that BlitZave doesn't
# track (names only), so the Accounts page can say they were left out.
SKIPPED_ACCOUNTS = "skipped_accounts"


def skipped_accounts(conn) -> list[dict]:
    user_id = users.get_or_create_user(conn)
    return users.get_meta(conn, user_id).get(SKIPPED_ACCOUNTS, [])


def untracked_accounts(conn) -> set[str]:
    user_id = users.get_or_create_user(conn)
    return set(users.get_meta(conn, user_id).get(UNTRACKED_ACCOUNTS, []))


def remove_account(external_id: str) -> None:
    """The Remove button: delete an account SimpleFIN no longer returns, and
    everything on it. An account SimpleFIN still tracks is refused, as is one
    that is home to a goal. Snapshot first: this is the only way an account
    and its history go."""
    conn = db.connect()
    try:
        user_id = users.get_or_create_user(conn)
        account_id = ingest.simplefin_accounts(conn).get(external_id)
        if account_id is None:
            raise accounts.AccountNotFoundError(f"no account with id {external_id}")
        untracked = untracked_accounts(conn)
        if external_id not in untracked:
            raise accounts.AccountStillTrackedError(
                "SimpleFIN still returns this account; remove it there first"
            )
        if ingest.holds_goals(conn, account_id):
            raise accounts.AccountHoldsGoalsError(
                "this account is home to goals; move or delete them first"
            )
        backup.snapshot_before_removal(conn, db.home_dir() / "backups")
        ingest.remove_account(conn, account_id)
        users.update_meta(conn, user_id, {UNTRACKED_ACCOUNTS: sorted(untracked - {external_id}) or None})
    finally:
        conn.close()


def _join_relinked_accounts(
    conn, answer_accounts: list[AccountRow], stored: dict[str, int]
) -> set[str]:
    """Keep an account's history when its bank is linked again (maintainer
    call, 2026-12-17, reversing 2026-11-30's removal). SimpleFIN then gives
    every account a new id. For each account in this answer whose id isn't
    stored, a stored account that isn't in the answer and has the same type and
    last four (the schema's own identity, `display_name`) is that account: it
    takes the new id and keeps its row id, so its name, job, goals, categories,
    splits and history stay. An account that IS in the answer is never taken:
    two live accounts are never merged. The schema allows one stored account
    per identity, so two candidates can't happen; if they somehow did, none is
    joined and the insert reports the clash as it always did. Returns the new
    ids it joined."""
    returned = {row.external_id for row in answer_accounts}
    joined = set()
    for row in answer_accounts:
        if row.external_id in stored:
            continue
        candidates = [
            (account_id, external_id)
            for account_id, external_id in conn.execute(
                "SELECT id, external_id FROM accounts WHERE source = 'simplefin' "
                "AND account_type = ? AND account_number = ?",
                (row.account_type, row.account_number),
            )
            if external_id not in returned
        ]
        if len(candidates) != 1:
            if candidates:
                logger.warning(
                    "%s stored accounts match a new SimpleFIN account; none joined", len(candidates)
                )
            continue
        conn.execute(
            "UPDATE accounts SET external_id = ? WHERE id = ?", (row.external_id, candidates[0][0])
        )
        conn.commit()
        logger.info("account id=%s carried over to its new SimpleFIN id", candidates[0][0])
        joined.add(row.external_id)
    return joined


def _join_overlapping_rows(conn, fetched: Fetched, joined: set[str]) -> None:
    """A relinked bank resends about 90 days the old link already stored, under
    new transaction ids. For an account joined in this sync, an incoming row
    whose id isn't stored takes over a stored row of the same amount and day
    that this answer doesn't send (the old link's copy), lowest id first so two
    same-day, same-amount rows pair one to one. Then the normal upsert sees a
    known row, and a pending one updates as usual. With no such row, the
    incoming one is a late post the old link never saw: it's inserted."""
    for external_id in joined:
        account_id = conn.execute(
            "SELECT id FROM accounts WHERE source = 'simplefin' AND external_id = ?", (external_id,)
        ).fetchone()[0]
        incoming = [t for t in fetched.transactions if t.account_external_id == external_id]
        sent = {t.external_id for t in incoming}
        stored_ids = {
            row[0]
            for row in conn.execute(
                "SELECT external_id FROM transactions WHERE account_id = ?", (account_id,)
            )
        }
        for tx in incoming:
            if tx.external_id in stored_ids:
                continue
            old = conn.execute(
                "SELECT id, external_id FROM transactions WHERE account_id = ? AND amount_cents = ? "
                "AND purchased_on = ? ORDER BY id",
                (account_id, tx.amount_cents, tx.purchased_on),
            ).fetchall()
            claim = next((row for row in old if row[1] not in sent), None)
            if claim is not None:
                conn.execute(
                    "UPDATE transactions SET external_id = ? WHERE id = ?",
                    (tx.external_id, claim[0]),
                )
                sent.add(tx.external_id)
        conn.commit()


def sync_month(year: int, month: int) -> dict:
    """Re-fetch one calendar month: the "Sync October 2026" button. Safe to
    repeat, since ingest is idempotent. Leaves the watermark alone: it marks
    how far the recent sync has reached, and an old month says nothing about
    that."""
    if not _sync_lock.acquire(blocking=False):
        raise SyncRunning("A sync is already running.")
    try:
        return _sync_month(year, month)
    finally:
        _sync_lock.release()


def _sync_month(year: int, month: int) -> dict:
    profile = PROFILE  # once, with its database, as in _sync
    path = db.db_path()
    first_day = date(year, month, 1)
    next_first_day = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)

    fetched = _fetch(profile, first_day, next_first_day)
    # One month's answer carries today's balance, but not every row since the
    # last sync, so the balance check (TODOS.md P0.11) would see a gap that
    # isn't there. The next sync records today's balance.
    fetched = replace(fetched, balances=[])
    conn = db.connect(path)
    try:
        user_id = users.get_or_create_user(conn)
        result = _ingest(conn, user_id, fetched)
        result["pending_removed"] = _remove_vanished_pending(conn, fetched, first_day, next_first_day)
        return {**result, "month": f"{year:04d}-{month:02d}"}
    finally:
        conn.close()


def check_for_update(today: date) -> None:
    """The opt-in update check: at most once a day, ask GitHub for the latest
    release and remember it. Off until the user says yes, so a fresh install
    never touches the network for this. The day is recorded before asking,
    so even a failed attempt counts as that day's one request."""
    conn = db.connect()
    try:
        user_id = users.get_or_create_user(conn)
        meta = users.get_meta(conn, user_id)
        if meta.get("update_check") is not True:
            return
        if meta.get("update_checked_on") == today.isoformat():
            return
        users.update_meta(conn, user_id, {"update_checked_on": today.isoformat()})
        try:
            latest = github.fetch_latest_version()
        except github.UpdateCheckError as e:
            raise UpdateCheckError(str(e)) from e
        users.update_meta(conn, user_id, {"latest_version": latest})
    finally:
        conn.close()


def set_update_check(enabled: bool) -> None:
    conn = db.connect()
    try:
        user_id = users.get_or_create_user(conn)
        users.update_meta(conn, user_id, {"update_check": enabled})
    finally:
        conn.close()


def update_status(in_app: bool = False) -> dict:
    """What the UI needs: whether the user has answered (None until then),
    the running version, and a newer release if one is known. A newer
    release only counts while checks are on. In the app, which updates
    itself, this check never runs: there's never a newer release to show,
    and handled_by_app tells the UI to offer no check of its own."""
    conn = db.connect()
    try:
        meta = users.get_meta(conn, users.get_or_create_user(conn))
    finally:
        conn.close()

    enabled = meta.get("update_check")
    installed = metadata.version("blitzave")
    latest = meta.get("latest_version")
    newer = (
        not in_app and enabled is True and latest is not None and github.is_newer(latest, installed)
    )
    return {
        "handled_by_app": in_app,
        "enabled": enabled,
        "installed_version": installed,
        "available_version": latest if newer else None,
        # The release's notes page, so the UI can say what changed.
        "release_url": github.RELEASE_PAGE_URL.format(version=latest) if newer else None,
    }
