"""Makes tests/upgrades/v<version>.sql and v<version>.json: a database the
way a released BlitZave wrote it, and what that release showed of it.
test_upgrades.py brings each one forward with today's code and checks that
nothing a person sees has changed.

Run it once after each release, from blitzave/:

    uv run python tests/upgrades/make.py 0.3.0

It copies that release's code out of git into a temporary folder and runs
this file again in there, on that release's own packages (uv installs them;
the first time needs the internet). In there, the release syncs the made-up
bank in bank.json through its own code, then files a split and sets goals
through its own API, the way a person would.

Nothing in here can reach a bank, the keychain or a BlitZave folder: the
bank's answer is a file, the keychain is in memory, the data folder is
temporary, and the network is switched off.
"""

import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
BANK = json.loads((HERE / "bank.json").read_text())


# --- outside: copy the release out of git, run the inside on its packages ----


def outside(version: str) -> None:
    release = Path(tempfile.mkdtemp(prefix=f"blitzave-v{version}-"))
    try:
        archive = subprocess.run(
            ["git", "archive", f"v{version}"], check=True, capture_output=True, cwd=REPO
        ).stdout  # from the repo's root: in a subfolder, git archives only that
        subprocess.run(["tar", "-x", "-C", release], input=archive, check=True)
        # The release's own packages, in its own environment, not this repo's.
        env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
        subprocess.run(
            ["uv", "run", "--frozen", "--project", release, "python", __file__, "--inside", version],
            check=True,
            env=env,
        )
    finally:
        shutil.rmtree(release)


# --- inside: the release makes its database --------------------------------------


class _NoNetwork(Exception):
    pass


def _switch_off_the_network() -> None:
    def refuse(*args, **kwargs):
        raise _NoNetwork("the upgrade fixtures never use the network")

    socket.socket.connect = refuse
    socket.socket.connect_ex = refuse
    socket.create_connection = refuse


def _keychain_in_memory() -> None:
    import keyring
    from keyring.backend import KeyringBackend

    class InMemory(KeyringBackend):
        priority = 1

        def __init__(self):
            super().__init__()
            self.passwords = {}

        def get_password(self, service, username):
            return self.passwords.get((service, username))

        def set_password(self, service, username, password):
            self.passwords[(service, username)] = password

        def delete_password(self, service, username):
            self.passwords.pop((service, username), None)

    keyring.set_keyring(InMemory())


def inside(version: str) -> None:
    home = Path(tempfile.mkdtemp(prefix="blitzave-upgrade-"))
    os.environ["BLITZAVE_HOME"] = str(home)  # before blitzave is imported
    _switch_off_the_network()
    _keychain_in_memory()

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from blitzave.api.routes import router
    from blitzave.sources import simplefin

    simplefin.store_access_url("https://user:secret@bank.invalid/simplefin")
    simplefin.fetch = lambda since, until=None: simplefin.parse_fetched(BANK)

    app = FastAPI()  # just the routes: no startup sync, no update check
    app.include_router(router)
    with TestClient(app) as client:
        ok(client.post("/api/sync"))
        use_it(client, version)
        shown = facts(client)

    conn = sqlite3.connect(home / "blitzave.db")
    try:
        schema = conn.execute("PRAGMA user_version").fetchone()[0]
        dump = "\n".join(conn.iterdump())  # leaves out user_version: added below
    finally:
        conn.close()
    shutil.rmtree(home)
    (HERE / f"v{version}.sql").write_text(f"PRAGMA user_version = {schema};\n{dump}\n")
    shown = {"release": version, "schema_version": schema, **shown}
    (HERE / f"v{version}.json").write_text(json.dumps(shown, indent=1) + "\n")


# The transfers in bank.json: to savings three times, the card payment, and
# to rainy-day savings. Its refund is up-tx-026 and up-tx-027.
TRANSFERS = [
    ("up-tx-003", "up-tx-004"),
    ("up-tx-007", "up-tx-008"),
    ("up-tx-011", "up-tx-012"),
    ("up-tx-013", "up-tx-014"),
    ("up-tx-024", "up-tx-025"),
]


def use_it(client, version: str) -> None:
    """A few months of use, through the release's own API: the pairs it
    didn't find by itself, categories, the rules "apply to all" teaches, one
    split by hand, and goals where the release has them."""
    if _release(version) < (0, 1, 2):
        # Before 0.1.2 nothing paired itself: the person linked each pair,
        # and a refund had a table of its own (migration 007 merged them).
        for debit, credit in TRANSFERS:
            body = {"transaction_id": debit, "counterpart_id": credit}
            ok(client.post("/api/transfers", json=body))
        body = {"transaction_id": "up-tx-026", "counterpart_id": "up-tx-027"}
        ok(client.post("/api/refunds", json=body))
    else:  # transfers pair themselves; a refund is still linked by hand
        body = {"transaction_id": "up-tx-026", "counterpart_id": "up-tx-027"}
        ok(client.post("/api/transfers", json=body))

    rows = ok(client.get("/api/transactions", params={"limit": 500}))["transactions"]
    first = {}
    for row in sorted(rows, key=lambda r: r["id"]):
        first.setdefault(row["description"], row["id"])

    def category(name, kind, budget=None):
        body = {"name": name, "kind": kind} | ({"budget_amount": budget} if budget else {})
        return ok(client.post("/api/categories", json=body))["id"]

    def file(description, parts, apply_to_all=False):
        body = {"categories": parts, "apply_to_all": apply_to_all}
        ok(client.patch(f"/api/transactions/{first[description]}", json=body))

    file("PAYROLL EXAMPLE EMPLOYER", {category("Paycheck", "income"): 1.0}, apply_to_all=True)
    file("RENT EXAMPLE APARTMENTS", {category("Rent", "expense", "1200"): 1.0}, apply_to_all=True)
    groceries = category("Groceries", "expense", "400")
    file("CORNER GROCER", {groceries: 1.0}, apply_to_all=True)
    file("NOODLE HOUSE", {category("Dining", "expense", "120"): 1.0}, apply_to_all=True)
    file("WAREHOUSE CLUB", {groceries: 0.7, category("Household", "expense"): 0.3})

    if _release(version) < (0, 1, 3):
        return  # goals came in 0.1.3
    for account in ("up-sav-2222", "up-sav-4444"):
        body = {"account_type": "asset", "asset_type": "targeted"}
        ok(client.patch(f"/api/accounts/{account}", json=body))

    def goal(name, amount, **plan):
        body = {"name": name, "kind": "savings", "budget_amount": amount, "schedule": "once"}
        return ok(client.post("/api/categories", json=body | plan))["id"]

    in_milestone = {}
    if _release(version) >= (0, 3, 0):  # milestones came in 0.3.0
        in_milestone = {"milestone_id": goal("Safety net", "5000", is_milestone=True)}
    goal("Emergency fund", "3000", goal_level="critical", account_id="up-sav-4444", **in_milestone)
    goal("New laptop", "1500", goal_level="regular", account_id="up-sav-2222", target_on="2027-06-01")
    goal("Weekend trip", "600", goal_level="regular", account_id="up-sav-2222")


def _in_cents(amount_cents: int, parts: dict) -> dict:
    """A split in cents. Up to 0.2.1 a split was fractions of the amount
    (0.7 and 0.3), and migration 012 turned them into cents: each part rounds
    down, and the cents left over go to the parts that lost the most, so the
    parts add up to the amount. Cents already (0.3.0 on): as they are."""
    if not any(isinstance(share, float) for share in parts.values()):
        return parts
    whole = abs(amount_cents)
    exact = {c: whole * share for c, share in parts.items()}
    cents = {c: int(x) for c, x in exact.items()}
    left = whole - sum(cents.values())
    for c in sorted(exact, key=lambda c: cents[c] - exact[c])[:left]:
        cents[c] += 1
    sign = -1 if amount_cents < 0 else 1
    return {c: sign * part for c, part in cents.items()}


def _release(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def facts(client) -> dict:
    """What a person sees of their money, read from the API: each account's
    balance, how many transactions it holds and what they add up to, each
    category with its budget or goal, how each filed transaction is split,
    and the pairs. The same function reads a release's API (here) and
    today's (test_upgrades.py)."""
    accounts = ok(client.get("/api/accounts"))
    page = ok(client.get("/api/transactions", params={"limit": 500}))
    rows = page["transactions"]
    assert page["total"] == len(rows), "more transactions than one page"
    categories = ok(client.get("/api/categories"))
    names = {c["id"]: c["name"] for c in categories}
    shown = {"accounts": {}, "categories": {}, "filed": {}, "pairs": []}
    for account in accounts:
        its = [r["amount_cents"] for r in rows if r["account_id"] == account["id"]]
        shown["accounts"][account["id"]] = {
            "balance_cents": account["balance_cents"],
            "transactions": len(its),
            "total_cents": sum(its),
        }
    for c in sorted(categories, key=lambda c: c["name"]):
        kept = ("kind", "budget_cents", "goal_level", "account_id", "target_on")
        shown["categories"][c["name"]] = {key: c.get(key) for key in kept} | {
            "is_milestone": bool(c.get("is_milestone")),  # no milestones before 0.3.0
            "milestone": names.get(c.get("milestone_id")),
        }
    for row in sorted(rows, key=lambda r: r["id"]):
        if row["categories"]:
            parts = _in_cents(row["amount_cents"], row["categories"])
            parts = {names[int(c)]: cents for c, cents in parts.items()}
            shown["filed"][row["id"]] = dict(sorted(parts.items()))
    for pair in ok(client.get("/api/transfers")):
        kind = pair.get("kind", "transfer")  # before 0.1.2, every pair here was one
        shown["pairs"].append([pair["debit"]["id"], pair["credit"]["id"], kind])
    refunds = client.get("/api/refunds")  # a list of its own before 0.1.2
    for pair in refunds.json() if refunds.status_code == 200 else []:
        shown["pairs"].append([pair["debit"]["id"], pair["credit"]["id"], "refund"])
    shown["pairs"].sort()
    return shown


def ok(response):
    if response.status_code >= 300:
        raise SystemExit(
            f"{response.request.method} {response.request.url.path}: "
            f"{response.status_code} {response.text}"
        )
    return response.json() if response.content else None


if __name__ == "__main__":
    if sys.argv[1] == "--inside":
        inside(sys.argv[2])
    else:
        outside(sys.argv[1])
