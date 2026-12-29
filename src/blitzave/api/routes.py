import re
from calendar import monthrange
from datetime import date, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import (
    BaseModel,
    Field,
    StrictBool,
    StringConstraints,
    field_validator,
    model_validator,
)

from blitzave import assistant, jobs, your_data
from blitzave.api.money import format_cents, parse_amount
from blitzave.refine.budgets import monthly_budget
from blitzave.refine.categorize import is_match, match_key
from blitzave.refine.goals import (
    QUESTION_WINDOW_DAYS,
    goal_questions,
    in_milestone,
    savings_by_account,
)
from blitzave.refine.home import balances, newly_reached, pick
from blitzave.refine.reconcile import reconcile
from blitzave.refine.recurring import find_series, monthly_cents
from blitzave.refine.rounds import category_rounds, monthly_share
from blitzave.refine.savings import (
    account_pace,
    add_months,
    daily_spending,
    goal_trajectories,
    milestone_trajectories,
    month_key,
    monthly_flows,
    pay_yourself_first,
    spending_pace,
)
from blitzave.refine.splits import percents, split_cents, whole_shares
from blitzave.refine.sync_health import label, quiet
from blitzave.refine.totals import (
    largest_first,
    set_aside_by_account,
    total_row,
    with_bars,
)
from blitzave.refine.transfers import kind_of
from blitzave.refine.trends import (
    CHART_MONTHS,
    drawn,
    first_whole_month,
    monthly_trend,
    months_between,
    stack_parts,
)
from blitzave.store import (
    accounts,
    categories,
    db,
    export,
    ingest,
    tags,
    transactions,
    transfers,
    users,
)
from blitzave.words import MONTHS
from blitzave.words.home import home_words
from blitzave.words.reconcile import reconciliation_line
from blitzave.words.recurring import every_words
from blitzave.words.savings import pace_line
from blitzave.words.sync import (
    connection_line,
    connection_reason,
    note_line,
    quiet_line,
)

router = APIRouter(prefix="/api")


# --- request models ---------------------------------------------------------


class ConnectRequest(BaseModel):
    setup_token: str


class ProfileChoice(BaseModel):
    name: Literal["live", "demo"]


class RestoreRequest(BaseModel):
    name: str


class UpdateCheckSetting(BaseModel):
    enabled: StrictBool  # true or false only; "yes" or 1 is a 422, not a guess


class SyncMonthRequest(BaseModel):
    month: str  # "YYYY-MM"

    @field_validator("month")
    @classmethod
    def _past_or_current_month(cls, value: str) -> str:
        if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", value):
            raise ValueError("month must look like 2026-10")
        if date.fromisoformat(f"{value}-01") > date.today().replace(day=1):
            raise ValueError("month must not be in the future")
        return value


AccountName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class AccountUpdate(BaseModel):
    """What the user can change about an account: its name, its type, or both."""

    name: AccountName | None = None  # null: go back to SimpleFIN's name
    account_type: Literal["asset", "liability"] | None = None
    # targeted: a savings account that holds goals (migration 009)
    asset_type: Literal["checking", "savings", "targeted"] | None = None
    liability_type: Literal["credit_card", "loan"] | None = None

    @model_validator(mode="after")
    def _something_to_change(self) -> "AccountUpdate":
        if self.account_type is None:
            if self.asset_type is not None or self.liability_type is not None:
                raise ValueError("asset_type and liability_type need an account_type")
            if "name" not in self.model_fields_set:
                raise ValueError("provide a name, an account_type, or both")
        return self

    @model_validator(mode="after")
    def _subtype_matches_account_type(self) -> "AccountUpdate":
        if self.account_type == "asset" and self.asset_type is None:
            raise ValueError("asset_type is required when account_type is 'asset'")
        if self.account_type == "liability" and self.liability_type is None:
            raise ValueError(
                "liability_type is required when account_type is 'liability'"
            )
        return self


def _validate_budget(value: str | None) -> str | None:
    # parse_amount is the one money parser: it rejects exponents, NaN,
    # Infinity and fractions of a cent, and accepts a display string like
    # "$1,200.00" so the budget editor's pre-filled value round-trips.
    if value is not None:
        try:
            cents = parse_amount(value)
        except ValueError as e:
            raise ValueError("budget must be a decimal amount in whole cents") from e
        if not 0 < cents <= 2**63 - 1:
            raise ValueError("budget must be positive and fit in integer cents")
    return value


# How a category's amount repeats (migration 008). Rounds are
# calendar-aligned, so a period has to divide the year evenly.
Schedule = Literal["once", "recurring"]
PeriodMonths = Literal[1, 2, 3, 4, 6, 12]
SCHEDULE_FIELDS = ("schedule", "period_months", "target_on", "ends_on")
GOAL_REQUEST_FIELDS = ("goal_level", "account_id", "completed_on", "milestone_id")


def _check_plan(model: "CategoryCreate | CategoryUpdate") -> None:
    """A plan is an amount plus its schedule, checked as a whole. An amount
    with no schedule means a monthly one, which is what every budget was
    before schedules existed (and what the budget editor still sends)."""
    if model.budget_amount is None:
        if any(getattr(model, f) is not None for f in SCHEDULE_FIELDS):
            raise ValueError(
                "schedule, period_months, target_on and ends_on need a budget_amount"
            )
        return
    if (model.schedule or "recurring") == "once":
        # target_on may be missing here: a savings goal can go without one
        # (migration 011). The kind isn't always in the request, so
        # _check_dated decides once it's known.
        if model.period_months is not None or model.ends_on is not None:
            raise ValueError("period_months and ends_on are only for recurring amounts")
    elif model.target_on is not None:
        raise ValueError("target_on is only for one-time amounts; use ends_on")


# A goal's level (migration 009). account_id is the public account id.
GoalLevel = Literal["critical", "regular"]


def _check_goal_home(model: "CategoryCreate | CategoryUpdate") -> None:
    if (model.goal_level is None) != (model.account_id is None):
        raise ValueError("a goal needs both goal_level and account_id")


def _check_milestone(model: "CategoryCreate | CategoryUpdate") -> None:
    """A milestone (migration 013) is a target with no account of its own;
    only a critical goal can belong to one."""
    if model.is_milestone and (
        model.goal_level is not None or model.account_id is not None
        or model.milestone_id is not None
    ):
        raise ValueError("a milestone has no account of its own; its accounts are its goals")
    if model.milestone_id is not None and model.goal_level not in (None, "critical"):
        raise ValueError("only a critical goal can belong to a milestone")


def _check_dated(kind: str, plan: dict) -> None:
    """A one-time amount needs its date, unless it's a savings goal: an
    emergency fund is an amount to hold, not one due by a day."""
    if plan["schedule"] == "once" and plan["target_on"] is None and kind != "savings":
        raise HTTPException(
            status_code=422,
            detail="a one-time amount needs a target_on date; only a savings goal can go without",
        )


def _plan(model: "CategoryCreate | CategoryUpdate") -> dict:
    """The validated request as the five columns the store saves."""
    if model.budget_amount is None:
        return dict(categories.NO_PLAN)
    schedule = model.schedule or "recurring"
    recurring = schedule == "recurring"
    return {
        "budget_cents": parse_amount(model.budget_amount),
        "schedule": schedule,
        "period_months": (model.period_months or 1) if recurring else None,
        "target_on": None if recurring or model.target_on is None else model.target_on.isoformat(),
        "ends_on": model.ends_on.isoformat() if recurring and model.ends_on else None,
    }


class CategoryCreate(BaseModel):
    name: str
    kind: Literal["expense", "income", "savings"]
    budget_amount: str | None = None
    schedule: Schedule | None = None
    period_months: PeriodMonths | None = None
    target_on: date | None = None
    ends_on: date | None = None
    goal_level: GoalLevel | None = None
    account_id: str | None = None
    is_milestone: bool = False
    milestone_id: int | None = None  # the milestone a critical goal belongs to

    _budget = field_validator("budget_amount")(_validate_budget)

    @model_validator(mode="after")
    def _plan_is_whole(self) -> "CategoryCreate":
        _check_plan(self)
        _check_goal_home(self)
        _check_milestone(self)
        if self.milestone_id is not None and self.goal_level is None:
            raise ValueError("only a critical goal can belong to a milestone")
        if self.goal_level is not None or self.is_milestone:
            if self.kind != "savings":
                raise ValueError("only a savings category can be a goal or a milestone")
            # A goal in a milestone may leave its amount to the milestone.
            if self.budget_amount is None and self.milestone_id is None:
                raise ValueError("a goal or milestone needs a budget_amount")
        return self

    @field_validator("name")
    @classmethod
    def _name_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("name must not be empty")
        return value


class CategoryUpdate(BaseModel):
    name: str | None = None
    kind: Literal["expense", "income", "savings"] | None = None
    budget_amount: str | None = None
    schedule: Schedule | None = None
    period_months: PeriodMonths | None = None
    target_on: date | None = None
    ends_on: date | None = None
    goal_level: GoalLevel | None = None
    account_id: str | None = None
    completed_on: date | None = None
    is_milestone: bool | None = None
    milestone_id: int | None = None  # null: leave the milestone

    _budget = field_validator("budget_amount")(_validate_budget)

    @field_validator("name")
    @classmethod
    def _name_not_blank(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("name must not be empty")
        return value

    @model_validator(mode="after")
    def _something_to_change(self) -> "CategoryUpdate":
        sent = self.model_fields_set
        if (
            self.name is None
            and self.kind is None
            and not sent & {"budget_amount", "is_milestone", *GOAL_REQUEST_FIELDS}
        ):
            raise ValueError(
                "provide name, kind, budget_amount, goal_level and account_id,"
                " completed_on, is_milestone or milestone_id"
            )
        if "is_milestone" in sent and self.is_milestone is None:
            raise ValueError("is_milestone is true or false")
        _check_milestone(self)
        # Sending any schedule field means "here is the whole plan", so it is
        # checked as one. budget_amount alone keeps the current schedule.
        if sent & set(SCHEDULE_FIELDS):
            _check_plan(self)
        # A goal's home is its level and account together; both null means
        # it's no longer a goal.
        if sent & {"goal_level", "account_id"}:
            if not {"goal_level", "account_id"} <= sent:
                raise ValueError("send goal_level and account_id together")
            _check_goal_home(self)
        return self


class GoalOrder(BaseModel):
    goal_ids: list[int]  # every active goal in the account, top first

    @field_validator("goal_ids")
    @classmethod
    def _each_goal_once(cls, value: list[int]) -> list[int]:
        if not value:
            raise ValueError("goal_ids must list the account's goals")
        if len(set(value)) != len(value):
            raise ValueError("each goal can appear only once")
        return value


class GoalAnswer(BaseModel):
    goal_id: int
    answer: Literal["bought", "other"]  # "Yes, I bought it" / "It was something else"


class ExportTable(BaseModel):
    columns: list[str]
    rows: list[list[int | float | str | None]]


class ExportDocument(BaseModel):
    """What GET /api/export produces. The store checks the version, that the
    database is empty, and every row against the schema's own rules."""

    format: str
    schema_version: int
    tables: dict[str, ExportTable]


class TagCreate(BaseModel):
    name: str

    @field_validator("name")
    @classmethod
    def _name_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("name must not be empty")
        return value


class TransferCreate(BaseModel):
    transaction_id: str  # SimpleFIN ids; either leg may come first
    counterpart_id: str


# A share of a split (refine/splits.py): a JSON number above zero. A
# percentage is a share out of 100; the UI sends whole percentages over 100
# (0.33 for 33%), and 1 and 2 split a third and two thirds.
Share = Annotated[float, Field(strict=True, gt=0, allow_inf_nan=False)]


class TransactionMetadataPatch(BaseModel):
    """Only metadata is editable. Amount, date, description, account and the
    rest of the bank's record are deliberately absent from this model, so a
    request touching them is rejected at the wall."""

    # {category_id: share}, stored as cents split by refine/splits.py.
    categories: dict[int, Share] | None = None
    tags: list[int] | None = None
    # True = "all transactions from this merchant (see refine/categorize.py
    # is_match), now and in future syncs". Only for a single category; a split
    # is too specific to generalize.
    apply_to_all: bool = False

    @model_validator(mode="after")
    def _validate(self) -> "TransactionMetadataPatch":
        if self.categories is None and self.tags is None:
            raise ValueError("provide categories and/or tags")
        if self.apply_to_all and (self.categories is None or len(self.categories) != 1):
            raise ValueError("apply_to_all needs exactly one category")
        return self


class GooseRequest(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class ApplyRequest(BaseModel):
    # Positions in the preview the user left checked; never transaction ids.
    rows: list[int] = Field(min_length=1)


class GooseSettingsUpdate(BaseModel):
    provider: Literal["ollama", "anthropic"]
    model: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    base_url: str | None = None  # Ollama's address; Claude's is fixed
    api_key: str | None = None  # goes to the keychain and never comes back
    remote_ok: StrictBool = False  # sent only after the disclosure was shown


# --- health / connect / sync ------------------------------------------------


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/connect")
def connect_status() -> dict:
    # The UI reads this at boot. `demo`: show the made-up-data banner.
    # `can_connect`: false only in `blitzave --demo`, which never turns real.
    # `problem`: "missing" (connected once, the token is gone), "revoked" or
    # "payment"; None when all's well, and when nothing was ever connected.
    connected = jobs.simplefin_connected()
    return {
        "connected": connected,
        "problem": jobs.connection_problem(connected),
        "demo": jobs.PROFILE is jobs.DEMO,
        "can_connect": jobs.LIVE is not None,
    }


@router.post("/connect")
def connect(request: ConnectRequest) -> dict[str, bool]:
    try:
        jobs.connect_simplefin(request.setup_token)
    except jobs.SyncRunning as e:  # refused before the token was used
        raise HTTPException(status_code=409, detail=str(e)) from e
    except jobs.ConnectError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"connected": True}


def _in_app(request: Request) -> bool:
    # Set by create_app(). An app built from the routes alone (the Demo's
    # set-up, the upgrade test) isn't the BlitZave app.
    return getattr(request.app.state, "in_app", False)


def _profile_status(request: Request) -> dict:
    # Reads the profile that's showing, so a fresh install's Demo never
    # creates Live's database.
    conn = db.connect()
    try:
        last_synced_at = ingest.last_ok_at(conn, jobs.SYNC_JOB)
    finally:
        conn.close()
    return {
        "name": jobs.PROFILE.name,  # what's showing: "live" or "demo"
        "live_available": jobs.live_has_data(),  # can the switch open Live
        "syncs": jobs.PROFILE.source is not None,  # Demo has no bank: no Sync button
        "last_synced_at": last_synced_at,  # unix seconds of the last full sync, or None
        "syncing": jobs.is_syncing(),  # a sync is running now (the startup one, say)
        "in_app": _in_app(request),  # the UI shows "Your data" only inside the app
    }


@router.get("/profile")
def profile_status(request: Request) -> dict:
    return _profile_status(request)


@router.put("/profile")
def choose_profile(choice: ProfileChoice, request: Request) -> dict:
    """Show Live or Demo. Opening Demo starts it over; nothing else changes."""
    if choice.name == "demo":
        jobs.open_profile(jobs.DEMO)
    elif jobs.LIVE is None:
        raise HTTPException(status_code=409, detail=jobs.DEMO_ONLY)
    elif not jobs.live_has_data():
        raise HTTPException(status_code=409, detail="Live opens once your bank is connected.")
    else:
        jobs.open_live()
    return _profile_status(request)


@router.post("/sync", response_model=None)
def sync() -> dict | JSONResponse:
    try:
        result = jobs.sync()
    except jobs.SyncRunning as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except jobs.SyncError as e:
        # `problem` ("missing", "revoked", "payment", or None) is this sync's own
        # answer: what the UI offers next to the words.
        return JSONResponse(
            status_code=400,
            content={"detail": connection_reason(e.problem) or str(e), "problem": e.problem},
        )
    conn = db.connect()
    try:
        return {**result, "last_synced_at": ingest.last_ok_at(conn, jobs.SYNC_JOB)}
    finally:
        conn.close()


@router.post("/sync/month")
def sync_month(body: SyncMonthRequest) -> dict:
    year, month = (int(part) for part in body.month.split("-"))
    try:
        return jobs.sync_month(year, month)
    except jobs.SyncRunning as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except jobs.SyncError as e:
        raise HTTPException(status_code=400, detail=connection_reason(e.problem) or str(e)) from e


# --- updates -----------------------------------------------------------------


@router.get("/updates")
def update_status(request: Request) -> dict:
    # Reads what the last startup check stored; never calls the network.
    return jobs.update_status(in_app=_in_app(request))


@router.put("/updates")
def set_update_check(body: UpdateCheckSetting, request: Request) -> dict:
    if _in_app(request):
        # The app updates itself (DESIGN-app.md, engine change 5).
        raise HTTPException(
            status_code=409, detail="The app keeps itself up to date, so this check stays off."
        )
    jobs.set_update_check(body.enabled)
    return jobs.update_status()


# --- your data (the app only) --------------------------------------------------


def _only_in_app(request: Request) -> None:
    if not _in_app(request):
        raise HTTPException(
            status_code=409,
            detail="Safety copies and deleting your data are in the BlitZave app. "
            "On the command line, the files are in ~/BlitZave.",
        )


@router.get("/data/backups")
def list_safety_copies(request: Request) -> list[dict]:
    _only_in_app(request)
    return your_data.copies()


@router.post("/data/restore")
def restore_safety_copy(body: RestoreRequest, request: Request) -> dict:
    _only_in_app(request)
    try:
        your_data.restore(body.name)
    except your_data.UnknownCopy as e:
        raise HTTPException(status_code=404, detail="There's no safety copy by that name.") from e
    except (your_data.CantDo, jobs.SyncRunning) as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    return _profile_status(request)


@router.post("/data/delete-all")
def delete_all_data(request: Request) -> dict:
    _only_in_app(request)
    try:
        your_data.delete_all()
    except (your_data.CantDo, jobs.SyncRunning) as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    return _profile_status(request)


# --- accounts ----------------------------------------------------------------


def _reconciliation(account: dict, facts: dict | None) -> dict | None:
    """Does the account's balance add up (refine/reconcile.py)? Only what the
    page uses: status, the gap, and the sentence. None until a sync has started the check."""
    if facts is None or account["balance_cents"] is None:
        return None
    latest = {"as_of": account["balance_as_of"], "balance_cents": account["balance_cents"]}
    result = reconcile(facts["start"], latest, facts["arrived"])
    return {
        "status": result["status"],
        "gap_cents": result["gap_cents"],
        "gap_display": format_cents(result["gap_cents"]),
        "sentence": reconciliation_line(account["name"], result),
    }


def _with_sync_health(row: dict, state: dict, today: date) -> dict:
    """One account's sync health (P0.10), in the engine's words."""
    problem = state.get("problem")
    row["sync_health"] = {
        "last_ok_on": state.get("ok_on"),
        "problem": problem,
        "note": quiet_line([label(row)], state.get("ok_on"), today) if problem else None,
    }
    return row


def _sync_note(conn, today: date, problem: str | None) -> str | None:
    """Home's one line about the last sync, when it needs one: the connection
    itself, since no bank can update without it; then the banks that didn't
    update, or else SimpleFIN's note about the connection."""
    if problem:
        return connection_line(problem)
    facts = quiet(accounts.list_accounts(conn), accounts.sync_states(conn))
    if facts:
        return quiet_line(facts["names"], facts["ok_on"], today)
    notes = users.get_meta(conn, users.get_or_create_user(conn)).get("sync_notes")
    return note_line(notes[0]) if notes else None


@router.get("/accounts")
def list_accounts() -> list[dict]:
    today = date.today()
    conn = db.connect()
    try:
        rows = accounts.list_accounts(conn)
        checks = accounts.reconciliation_facts(conn)
        states = accounts.sync_states(conn)
        untracked = jobs.untracked_accounts(conn)
    finally:
        conn.close()
    for row in rows:
        # SimpleFIN left it out of the last sync; only these can be removed.
        row["tracked"] = row["id"] not in untracked
        row["balance_display"] = (
            format_cents(row["balance_cents"])
            if row["balance_cents"] is not None
            else None
        )
        row["reconciliation"] = _reconciliation(row, checks.get(row["id"]))
        _with_sync_health(row, states.get(row["id"], {}), today)
    return rows


@router.get("/accounts/skipped")
def skipped_accounts() -> dict:
    """Accounts the last sync left out because BlitZave doesn't track their
    kind (an IRA, a mortgage): names only. A separate answer because
    /accounts is a list, and a list can't carry a side note."""
    conn = db.connect()
    try:
        return {"skipped": jobs.skipped_accounts(conn)}
    finally:
        conn.close()


@router.patch("/accounts/{account_id}")
def update_account(account_id: str, update: AccountUpdate) -> dict:
    conn = db.connect()
    try:
        try:
            # The type goes first: it can be refused, and then the name is
            # left as it was too.
            if update.account_type is not None:
                accounts.update_account_type(
                    conn,
                    account_id,
                    update.account_type,
                    update.asset_type,
                    update.liability_type,
                )
            if "name" in update.model_fields_set:
                accounts.rename_account(conn, account_id, update.name)
        except accounts.AccountNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e
        except (accounts.AccountConflictError, accounts.AccountHoldsGoalsError) as e:
            raise HTTPException(status_code=409, detail=str(e)) from e
        # Return the full updated row, same shape as GET /api/accounts,
        # so the UI can refresh the card from the response alone.
        row = next(r for r in accounts.list_accounts(conn) if r["id"] == account_id)
        checks = accounts.reconciliation_facts(conn)
        state = accounts.sync_states(conn).get(account_id, {})
        row["tracked"] = account_id not in jobs.untracked_accounts(conn)
    finally:
        conn.close()
    row["balance_display"] = (
        format_cents(row["balance_cents"]) if row["balance_cents"] is not None else None
    )
    row["reconciliation"] = _reconciliation(row, checks.get(row["id"]))
    _with_sync_health(row, state, date.today())
    return row


@router.delete("/accounts/{account_id}", status_code=204)
def remove_account(account_id: str) -> None:
    """Remove an account SimpleFIN no longer returns, and everything on it."""
    try:
        jobs.remove_account(account_id)
    except accounts.AccountNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except (accounts.AccountStillTrackedError, accounts.AccountHoldsGoalsError) as e:
        raise HTTPException(status_code=409, detail=str(e)) from e


# --- categories ---------------------------------------------------------------


def _category_with_display(category: dict) -> dict:
    budget = category["budget_cents"]
    category["budget_display"] = None if budget is None else format_cents(budget)
    return category


@router.get("/categories")
def list_categories() -> list[dict]:
    conn = db.connect()
    try:
        return [_category_with_display(row) for row in categories.list_categories(conn)]
    finally:
        conn.close()


@router.post("/categories", status_code=201)
def create_category(request: CategoryCreate) -> dict:
    conn = db.connect()
    try:
        user_id = users.get_or_create_user(conn)
        goal = (
            None
            if request.account_id is None
            else {
                "goal_level": request.goal_level,
                "account_id": request.account_id,
                "milestone_id": request.milestone_id,
            }
        )
        plan = _plan(request)
        _check_dated(request.kind, plan)
        try:
            return _category_with_display(
                categories.create_category(
                    conn, user_id, request.name, request.kind, plan, goal, request.is_milestone
                )
            )
        except categories.UnknownAccountError as e:
            raise HTTPException(status_code=422, detail=str(e)) from e
        except (categories.DuplicateCategoryError, categories.GoalRuleError) as e:
            raise HTTPException(status_code=409, detail=str(e)) from e
    finally:
        conn.close()


@router.get("/categories/summary")
def category_summary(start: date | None = None, end: date | None = None) -> dict:
    today = date.today()
    start = start or today.replace(day=1)
    end = end or today
    if end < start:
        raise HTTPException(status_code=422, detail="end must be on or after start")
    conn = db.connect()
    try:
        category_totals, uncategorized_cents = categories.summary(
            conn, start.isoformat(), end.isoformat()
        )
        # Rounds always start in January, so this year's months hold them all.
        year_totals = categories.monthly_totals(
            conn, date(today.year, 1, 1).isoformat(), today.isoformat()
        )
    finally:
        conn.close()
    for row in category_totals:
        _category_with_display(row)
        row["total_display"] = format_cents(row["total_cents"])
        if row["kind"] == "expense":
            row.update(
                monthly_budget(
                    row["total_cents"],
                    # Only a monthly amount is measured against a month;
                    # longer rounds get their own facts in "rounds" below.
                    row["budget_cents"] if row["period_months"] == 1 else None,
                    start,
                    end,
                    today,
                )
            )
            row["spent_display"] = format_cents(row["spent_cents"])
            remaining = row["remaining_cents"]
            row["remaining_display"] = (
                None if remaining is None else format_cents(remaining)
            )
            row["remaining_magnitude_display"] = (
                None if remaining is None else format_cents(abs(remaining))
            )
            projected = row["projected_cents"]
            row["projected_display"] = (
                None if projected is None else format_cents(projected)
            )
            rounds = category_rounds(row, year_totals.get(row["id"], {}), today)
            row["rounds"] = None if rounds is None else _rounds_with_display(rounds)
    return {
        "start": start,
        "end": end,
        "categories": category_totals,
        "uncategorized_cents": uncategorized_cents,
        "uncategorized_display": format_cents(uncategorized_cents),
    }


@router.get("/recurring")
def recurring() -> dict:
    """Charges that repeat evenly at a steady amount (refine/recurring.py),
    computed on every request. history_from lets the page say how far back
    the data goes: too little to show yearly charges."""
    conn = db.connect()
    try:
        rows = transactions.recurring_rows(conn)
        history_from = transactions.first_purchased_on(conn)
    finally:
        conn.close()
    series = find_series(rows, date.today())
    for s in series:
        s["amount_display"] = format_cents(s["amount_cents"])
        s["every_display"] = every_words(s["every_days"])
        for charge in s["charges"]:
            charge["amount_display"] = format_cents(charge["amount_cents"])
        change = s["price_change"]
        if change is not None:
            change["from_display"] = format_cents(change["from_cents"])
            change["to_display"] = format_cents(change["to_cents"])
    monthly = monthly_cents(series)
    return {
        "series": series,
        "monthly_cents": monthly,
        "monthly_display": format_cents(monthly),
        "history_from": history_from,
    }


def _totals_with_display(rows: list[dict]) -> list[dict]:
    for row in rows:
        row["total_display"] = format_cents(row["total_cents"])
        for month in row["months"]:
            month["total_display"] = format_cents(month["total_cents"])
        for part in row.get("categories", []) + row.get("tags", []):
            part["total_display"] = format_cents(part["total_cents"])
    return rows


@router.get("/categories/totals")
def category_totals(start: date, end: date) -> dict:
    """What everything adds up to from start to end: goals first, then where
    the rest went, then what came in. Goals and spending share one scale for
    their bars (refine/totals.py). A spending or income category carries the
    `tags` inside it: only the part filed there, in these dates."""
    if end < start:
        raise HTTPException(status_code=422, detail="end must be on or after start")
    first, last = start.isoformat(), end.isoformat()
    conn = db.connect()
    try:
        kinds = {c["id"]: c for c in categories.list_categories(conn)}
        by_month = categories.monthly_totals(conn, first, last)
        elsewhere = categories.saved_elsewhere(conn, first, last)
        inside = tags.in_categories(conn, first, last)
        loose_out, loose_in = categories.uncategorized_by_month(conn, first, last)
        deposits = set_aside_by_account(transactions.goal_account_rows(conn, first), last)
        names = {a["id"]: a["name"] for a in accounts.list_accounts(conn)}
    finally:
        conn.close()
    goals = [total_row(names[id], months, account_id=id) for id, months in deposits.items()]
    goals += [total_row(kinds[id]["name"], months, category_id=id) for id, months in elsewhere.items()]
    spending = [total_row("Not sorted yet", loose_out)]
    income = [total_row("Not sorted yet", loose_in)]
    for id, months in by_month.items():
        kind, name = kinds[id]["kind"], kinds[id]["name"]
        if kind == "expense":
            out = {month: -cents for month, cents in months.items()}
            tagged = [{**t, "total_cents": -t["total_cents"]} for t in inside.get(id, [])]
            spending.append(total_row(name, out, category_id=id, tags=largest_first(tagged)))
        elif kind == "income":
            tagged = largest_first(inside.get(id, []))
            income.append(total_row(name, months, category_id=id, tags=tagged))
    for rows, group in ((goals, "goals"), (spending, "spending")):
        for row in rows:
            row["group"] = group
    went = _totals_with_display(with_bars(goals + spending))
    came_in = _totals_with_display(with_bars(income))

    def of(group: str) -> dict:
        rows = [r for r in went if r["group"] == group]
        return {"total_display": format_cents(sum(r["total_cents"] for r in rows)), "rows": rows}

    return {
        "start": start,
        "end": end,
        "goals": of("goals"),
        "spending": of("spending"),
        "income": {
            "total_display": format_cents(sum(r["total_cents"] for r in came_in)),
            "rows": came_in,
        },
    }


def _trend_with_display(chart: dict) -> dict:
    for month in chart["months"]:
        month["total_display"] = format_cents(month["total_cents"])
    for line in chart["scale"]:
        line["display"] = format_cents(line["cents"]).removesuffix(".00")
    if chart["budget"]:
        chart["budget"]["monthly_display"] = format_cents(chart["budget"]["monthly_cents"])
    for pace in chart["paces"]:
        for usual in filter(None, pace["usual"]):
            usual["display"] = format_cents(usual["cents"])
    for part in chart["parts"]:
        for month in part["months"]:
            month["total_display"] = format_cents(month["total_cents"])
    return chart


@router.get("/categories/{category_id}/trend")
def category_trend(category_id: int) -> dict:
    """A spending or income category's last 12 months, beside its budget and
    its usual pace (refine/trends.py). It starts at the first whole month of
    data, and `months` is empty until there are two to draw."""
    today = date.today()
    conn = db.connect()
    try:
        try:
            category = categories.get_category(conn, category_id)
        except categories.CategoryNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e
        first = transactions.first_purchased_on(conn)
        by_month = categories.monthly_totals(conn, first or "", today.isoformat())
    finally:
        conn.close()
    if category["kind"] == "savings":
        raise HTTPException(status_code=409, detail="Savings has its own page for this")
    sign = -1 if category["kind"] == "expense" else 1
    amounts = {month: sign * cents for month, cents in by_month.get(category_id, {}).items()}
    this_month = month_key(today)
    since = first_whole_month(date.fromisoformat(first)) if first else this_month
    months = months_between(since, this_month)[-CHART_MONTHS:]
    if len(months) < 2:
        months = []
    return _trend(category["name"], amounts, months, since, monthly_share(category, today))


@router.get("/tags/{tag_id}/trend")
def tag_trend(tag_id: int) -> dict:
    """A tag's months, first to last, with the categories they're made of
    stacked in `parts` (refine/trends.py). Like its total, it runs over the
    tag's own dates; `months` is empty for a tag inside one month."""
    conn = db.connect()
    try:
        try:
            name, parts = tags.months_by_category(conn, tag_id)
        except tags.TagNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e
    finally:
        conn.close()
    amounts: dict[str, int] = {}
    for part in parts:
        for month, cents in part["amounts"].items():
            amounts[month] = amounts.get(month, 0) + cents
    # The same order as the tag's `categories` in /tags/summary.
    parts = largest_first([{**p, "total_cents": sum(p["amounts"].values())} for p in parts])
    months = months_between(min(amounts), max(amounts)) if len(amounts) > 1 else []
    since = months[0] if months else ""
    return _trend(name, amounts, months, since, None, stack_parts(parts))


def _trend(
    name: str,
    amounts: dict[str, int],
    months: list[str],
    since: str,
    budget_cents: int | None,
    parts: list[dict] | None = None,
) -> dict:
    if not months:
        return {"name": name, "months": [], "scale": [], "budget": None, "paces": [], "parts": []}
    facts = monthly_trend(amounts, months, since, date.today())
    return {"name": name, **_trend_with_display(drawn(facts, budget_cents, parts))}


def _signed(cents: int) -> str:
    """A round's result: "+$80.00" when money was left, "-$60.00" when it ran over."""
    return f"+{format_cents(cents)}" if cents > 0 else format_cents(cents)


def _rounds_with_display(rounds: dict) -> dict:
    current = rounds["current_round"]
    if current is not None:
        current["spent_display"] = format_cents(current["spent_cents"])
        current["remaining_display"] = format_cents(current["remaining_cents"])
        current["remaining_magnitude_display"] = format_cents(abs(current["remaining_cents"]))
        current["projected_display"] = format_cents(current["projected_cents"])
    for closed in rounds["closed_rounds"]:
        closed["spent_display"] = format_cents(closed["spent_cents"])
        closed["result_display"] = _signed(closed["result_cents"])
    rounds["closed_this_year_display"] = _signed(rounds["closed_this_year_cents"])
    return rounds


def _updated_plan(conn, category_id: int, request: CategoryUpdate) -> dict | None:
    """None leaves the amount and schedule alone. Any schedule field sends a
    whole new plan. budget_amount on its own changes only the amount (or,
    when null, removes the plan), keeping the schedule the category had."""
    sent = request.model_fields_set
    if sent & set(SCHEDULE_FIELDS):
        return _plan(request)
    if "budget_amount" not in sent:
        return None
    if request.budget_amount is None:
        return dict(categories.NO_PLAN)
    current = categories.get_category(conn, category_id)
    if current["schedule"] is None:
        return _plan(request)  # a first amount: monthly
    kept = {f: current[f] for f in categories.PLAN_FIELDS}
    return {**kept, "budget_cents": parse_amount(request.budget_amount)}


def _updated_goal(conn, category_id: int, request: CategoryUpdate) -> dict | None:
    """None leaves the goal alone. Otherwise the whole goal as it should be:
    the current one with what the request sent laid over it."""
    sent = request.model_fields_set
    if not sent & set(GOAL_REQUEST_FIELDS):
        return None
    current = categories.get_category(conn, category_id)
    goal = {f: current[f] for f in GOAL_REQUEST_FIELDS}
    if "account_id" in sent:  # goal_level always comes with it
        goal["goal_level"] = request.goal_level
        goal["account_id"] = request.account_id
        if request.account_id is None:
            goal["completed_on"] = None  # no longer a goal, so nothing to complete
        # Maintainer default (2026-12-02, unconfirmed): a goal that stops
        # being critical leaves its milestone, since only critical goals
        # belong to one. Without an amount of its own, it's asked for one.
        if request.goal_level != "critical":
            goal["milestone_id"] = None
    if "milestone_id" in sent:
        if goal["goal_level"] != "critical":
            raise HTTPException(
                status_code=422, detail="only a critical goal can belong to a milestone"
            )
        goal["milestone_id"] = request.milestone_id
    if "completed_on" in sent:
        goal["completed_on"] = (
            None if request.completed_on is None else request.completed_on.isoformat()
        )
    return goal


@router.patch("/categories/{category_id}")
def update_category(category_id: int, request: CategoryUpdate) -> dict:
    conn = db.connect()
    try:
        try:
            plan = _updated_plan(conn, category_id, request)
            current = categories.get_category(conn, category_id)
            plan_after = (
                plan if plan is not None else {f: current[f] for f in categories.PLAN_FIELDS}
            )
            _check_dated(request.kind or current["kind"], plan_after)
            goal = _updated_goal(conn, category_id, request)
            # Leaving a milestone (or switching to regular) needs an amount
            # of its own: only a goal in a milestone can go without.
            if (
                request.model_fields_set & {"milestone_id", "goal_level", "account_id"}
                and goal["account_id"] is not None
                and goal["milestone_id"] is None
                and plan_after["budget_cents"] is None
            ):
                raise HTTPException(
                    status_code=422,
                    detail="a goal outside a milestone needs an amount; send a budget_amount",
                )
            return _category_with_display(
                categories.update_category(
                    conn,
                    category_id,
                    request.name,
                    request.kind,
                    plan=plan,
                    goal=goal,
                    is_milestone=request.is_milestone,
                )
            )
        except categories.CategoryNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e
        except categories.UnknownAccountError as e:
            raise HTTPException(status_code=422, detail=str(e)) from e
        except (categories.DuplicateCategoryError, categories.GoalRuleError) as e:
            raise HTTPException(status_code=409, detail=str(e)) from e
    finally:
        conn.close()


@router.delete("/categories/{category_id}", status_code=204)
def delete_category(category_id: int) -> None:
    conn = db.connect()
    try:
        try:
            categories.delete_category(conn, category_id)
        except categories.CategoryNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e
        except categories.CategoryInUseError as e:
            raise HTTPException(status_code=409, detail=str(e)) from e
    finally:
        conn.close()


# --- goals --------------------------------------------------------------------


def _arc(conn, today: date) -> dict:
    """The rows the Savings arc is computed from: six whole months back,
    plus this one."""
    since = f"{add_months(month_key(today), -6)}-01"
    first = transactions.first_purchased_on(conn)
    return {
        "first_day": date.fromisoformat(first) if first else None,
        "flows": monthly_flows(transactions.goal_account_rows(conn, since)),
        "spending": transactions.spending_rows(conn, since),
        "history": accounts.goal_balance_history(
            conn, (today - timedelta(days=60)).isoformat()
        ),
    }


def _trajectories(view: dict, arc: dict, today: date) -> dict[int, dict]:
    """Each goal's and each milestone's trajectory, by category id."""
    trajectories = {}
    paces = {}
    for home in view["accounts"]:
        pace = account_pace(arc["flows"], home["id"], today, arc["first_day"])
        paces[home["id"]] = pace
        trajectories.update(goal_trajectories(home, pace, today))
    trajectories.update(milestone_trajectories(view["milestones"], paces, today))
    return trajectories


def _display(cents: int | None) -> str | None:
    return None if cents is None else format_cents(cents)


def _savings(conn) -> dict:
    """Every targeted savings account with its goals filled in line, and the
    completed goals, with display strings added at the edge."""
    view, _arc_facts, _trajectory = _savings_with_arc(conn, date.today())
    return view


def _savings_with_arc(conn, today: date) -> tuple[dict, dict, dict[int, dict]]:
    """The Savings view, plus the arc's rows and each goal's trajectory, so
    Home can reuse them without asking the database twice."""
    view = savings_by_account(accounts.list_accounts(conn), categories.list_categories(conn))
    arc = _arc(conn, today)
    trajectories = _trajectories(view, arc, today)
    view["total_display"] = format_cents(view["total_cents"])
    for home in view["accounts"]:
        balance = home["balance_cents"]
        home["balance_display"] = None if balance is None else format_cents(balance)
        home["unassigned_display"] = format_cents(home["unassigned_cents"])
        for goal in home["goals"]:
            _category_with_display(goal)
            goal["saved_display"] = format_cents(goal["saved_cents"])
            # None for a goal in a milestone that has no amount of its own.
            goal["to_go_display"] = _display(goal["to_go_cents"])
            goal["pace_line"] = pace_line(goal, trajectories.get(goal["id"]), today)
    for milestone in view["milestones"]:
        _category_with_display(milestone)
        milestone["saved_display"] = format_cents(milestone["saved_cents"])
        milestone["to_go_display"] = format_cents(milestone["to_go_cents"])
        # An empty milestone has no accounts to have a pace yet.
        milestone["pace_line"] = (
            pace_line(milestone, trajectories.get(milestone["id"]), today)
            if milestone["accounts"]
            else None
        )
        for account in milestone["accounts"]:
            account["balance_display"] = _display(account["balance_cents"])
            account["saved_display"] = format_cents(account["saved_cents"])
            account["budget_display"] = _display(account["budget_cents"])
            account["to_go_display"] = _display(account["to_go_cents"])
    for goal in view["completed"]:
        _category_with_display(goal)
    since = (today - timedelta(days=QUESTION_WINDOW_DAYS)).isoformat()
    view["questions"] = goal_questions(view["accounts"], categories.goal_withdrawals(conn, since))
    for question in view["questions"]:
        question["amount_display"] = format_cents(question["amount_cents"])
    return view, arc, trajectories


# --- home -------------------------------------------------------------------------


@router.get("/home")
def home() -> dict:
    """Home's one card: the first rule that matches (refine/home.py), in fixed
    words (words/home.py), with the month ring, and beneath it the overview:
    cash, what's owed on cards, what's saved for goals, and this month so far.
    Read-only: opening Home never changes anything."""
    today = date.today()
    conn = db.connect()
    try:
        view, arc, trajectories = _savings_with_arc(conn, today)
        money = balances(accounts.list_accounts(conn))
        meta = users.get_meta(conn, users.get_or_create_user(conn))
        connection_problem = meta.get(jobs.CONNECTION_PROBLEM)
        sync_note = _sync_note(conn, today, connection_problem)
        last_synced_at = ingest.last_ok_at(conn, jobs.SYNC_JOB)
    finally:
        conn.close()
    # Says "Everything's synced" only when it's so.
    synced = (
        sync_note is None
        and last_synced_at is not None
        and date.fromtimestamp(last_synced_at) == today
    )
    pay_first = pay_yourself_first(arc["flows"], arc["spending"], today, arc["first_day"])
    spending = spending_pace(arc["spending"], today, arc["first_day"])
    card = pick(
        today=today,
        first_purchased_on=arc["first_day"].isoformat() if arc["first_day"] else None,
        reached=newly_reached(view["accounts"], arc["history"], today, view["milestones"]),
        spending=spending,
        homes=view["accounts"],
        trajectories=trajectories,
        pay_first=pay_first,
        synced=synced,
        milestones=view["milestones"],
    )
    headline, support = home_words(card, today)
    return {
        "date": today.isoformat(),
        "month_label": MONTHS[today.month - 1],
        "day": today.day,
        "days_in_month": monthrange(today.year, today.month)[1],
        "rule": card["rule"],
        "headline": headline,
        "support": support,
        "spent_display": format_cents(spending["spent_cents"]),
        "daily_spending": [
            {**day, "spent_display": format_cents(day["spent_cents"])}
            for day in daily_spending(arc["spending"], today, arc["first_day"])
        ],
        "set_aside_display": format_cents(pay_first["in_cents"]),
        # The overview beneath the one answer (CLAUDE.md, 2026-12-18). None
        # where there is no account of that kind.
        "cash_display": _display(money["cash_cents"]),
        "owed_display": _display(money["owed_cents"]),
        "saved_for_goals_display": view["total_display"] if view["accounts"] else None,
        # A milestone is one goal, however many accounts it owns.
        "goals_underway": sum(
            1 for h in view["accounts"] for g in h["goals"] if not in_milestone(g)
        ) + len(view["milestones"]),
        "sync_note": sync_note,
        # Set when the line is about the connection: "missing", "revoked" or
        # "payment". The UI offers Reconnect for the first two.
        "connection_problem": connection_problem,
    }


@router.get("/goals")
def list_goals() -> dict:
    conn = db.connect()
    try:
        return _savings(conn)
    finally:
        conn.close()


@router.put("/accounts/{account_id}/goal-order")
def reorder_goals(account_id: str, request: GoalOrder) -> dict:
    """Returns the account as GET /api/goals shows it, so the page can redraw
    the line, and the money's new split, from the response alone."""
    conn = db.connect()
    try:
        try:
            categories.reorder_goals(conn, account_id, request.goal_ids)
        except categories.UnknownAccountError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e
        except categories.GoalOrderError as e:
            raise HTTPException(status_code=409, detail=str(e)) from e
        return next(a for a in _savings(conn)["accounts"] if a["id"] == account_id)
    finally:
        conn.close()


@router.post("/goals/questions/{transaction_id}")
def answer_goal_question(transaction_id: str, request: GoalAnswer) -> dict:
    """Answers "was that the goal?" for one withdrawal. "bought" completes the
    goal on the day the money left; "other" only records the answer. Either
    way it's never asked again. Returns the whole of GET /api/goals."""
    conn = db.connect()
    try:
        try:
            categories.answer_goal_question(
                conn, transaction_id, request.goal_id, request.answer == "bought"
            )
        except categories.CategoryNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e
        except categories.GoalQuestionError as e:
            raise HTTPException(status_code=409, detail=str(e)) from e
        return _savings(conn)
    finally:
        conn.close()


# --- export and import ----------------------------------------------------------


@router.get("/export")
def export_data() -> JSONResponse:
    """Every table, as one JSON file the browser saves. Holds no credential."""
    conn = db.connect()
    try:
        document = export.export_all(conn)
    finally:
        conn.close()
    filename = f"blitzave-export-{date.today().isoformat()}.json"
    return JSONResponse(
        document, headers={"Content-Disposition": f'attachment; filename="{filename}"'}
    )


@router.post("/import")
def import_data(document: ExportDocument) -> dict:
    """Loads an export into a fresh install, all of it or none of it. A fresh
    install is showing Demo, so this opens Live first: the export goes to
    the real data folder, never Demo's."""
    try:
        jobs.open_live()
    except jobs.DemoOnlyError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    conn = db.connect()
    try:
        try:
            counts = export.import_all(conn, document.model_dump())
        except export.NotEmptyError as e:
            raise HTTPException(status_code=409, detail=str(e)) from e
        except export.ImportRefusedError as e:
            raise HTTPException(status_code=422, detail=str(e)) from e
        return {"imported": counts}
    finally:
        conn.close()


# --- tags ---------------------------------------------------------------------


@router.get("/tags")
def list_tags() -> list[dict]:
    conn = db.connect()
    try:
        return tags.list_tags(conn)
    finally:
        conn.close()


@router.get("/tags/summary")
def tag_summary() -> list[dict]:
    """What each tag adds up to over its own dates, largest first, and the
    `categories` that total is made of."""
    conn = db.connect()
    try:
        found = {t["id"]: t for t in tags.summary(conn)}
        filed = tags.by_category(conn)
    finally:
        conn.close()
    rows = with_bars([
        total_row(t["name"], t["months"], tag_id=id, categories=largest_first(filed.get(id, [])))
        for id, t in found.items()
    ])
    for row in _totals_with_display(rows):
        row.update({k: found[row["tag_id"]][k] for k in ("count", "first_on", "last_on")})
    return rows


@router.post("/tags", status_code=201)
def create_tag(request: TagCreate) -> dict:
    conn = db.connect()
    try:
        user_id = users.get_or_create_user(conn)
        try:
            return tags.create_tag(conn, user_id, request.name)
        except tags.DuplicateTagError as e:
            raise HTTPException(status_code=409, detail=str(e)) from e
    finally:
        conn.close()


@router.delete("/tags/{tag_id}", status_code=204)
def delete_tag(tag_id: int) -> None:
    conn = db.connect()
    try:
        try:
            tags.delete_tag(conn, tag_id)
        except tags.TagNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e
    finally:
        conn.close()


# --- transactions -------------------------------------------------------------


def _filed_parts(amount_cents: int, patch: TransactionMetadataPatch) -> dict[int, int] | None:
    """What a PATCH files, in cents: its shares split by the rule
    (refine/splits.py). None when the PATCH doesn't touch categories."""
    if patch.categories is None:
        return None
    if not patch.categories:
        return {}
    return split_cents(amount_cents, whole_shares(patch.categories))


def _transaction_out(row: dict) -> dict:
    """A transaction row with its display strings: the amount, and its split
    as parts, largest first, each in cents, for display, and as the whole
    percentage the editor starts from (refine/splits.percents)."""
    row["amount_display"] = format_cents(row["amount_cents"])
    parts = {int(c): cents for c, cents in row["categories"].items()}
    whole = percents(parts)
    row["splits"] = [
        {
            "category_id": c,
            "amount_cents": cents,
            "amount_display": format_cents(cents),
            "percent": whole[c],
        }
        for c, cents in sorted(parts.items(), key=lambda part: (-abs(part[1]), part[0]))
    ]
    return row


@router.get("/transactions")
def list_transactions(
    account_id: str | None = None,
    start: str | None = None,
    end: str | None = None,
    q: str | None = None,
    category_id: int | None = None,
    tag_id: int | None = None,
    sort: Literal["date", "amount", "description"] = "date",
    order: Literal["asc", "desc"] = "desc",
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    kind: Literal["transaction", "transfer", "refund", "credit"] | None = None,
    group_pairs: bool = False,
) -> dict:
    """The ledger. With a `start`, `earlier_on` is the date of the newest row
    before it that matches the same filters (null when there's none), so a
    page can scroll on into an earlier month without trying empty ones."""
    filters = {
        "account_external_ids": [account_id] if account_id else [],
        "q": q,
        "category_ids": [] if category_id is None else [category_id],
        "tag_id": tag_id,
    }
    conn = db.connect()
    try:
        total, rows = transactions.list_transactions(
            conn,
            **filters,
            start=start,
            end=end,
            sort=sort,
            order=order,
            limit=limit,
            offset=offset,
            kind=kind,
            group_pairs=group_pairs,
        )
        earlier = []
        if start:
            _, earlier = transactions.list_transactions(
                conn, **filters, before=start, kind=kind, limit=1
            )
    finally:
        conn.close()
    for row in rows:
        if "legs" in row:  # a grouped pair: its legs are the transactions
            row["amount_display"] = format_cents(row["amount_cents"])
            for leg in row["legs"]:
                _transaction_out(leg)
        else:
            _transaction_out(row)
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "transactions": rows,
        "earlier_on": earlier[0]["purchased_on"] if earlier else None,
    }


@router.patch("/transactions/{transaction_id}")
def update_transaction_metadata(
    transaction_id: str, patch: TransactionMetadataPatch
) -> dict:
    conn = db.connect()
    try:
        try:
            current = transactions.get_transaction(conn, transaction_id)
            # A paired leg (transfer, refund or credit) never gets a category
            # (AGENTS.md) — it isn't spending or income. Tags are still fine.
            if patch.categories is not None and current["transfer_id"] is not None:
                raise HTTPException(
                    status_code=409,
                    detail=f"this is part of a {current['transfer_kind']}, "
                    "so it doesn't take a category",
                )
            parts = _filed_parts(current["amount_cents"], patch)
            rule_key = None
            matching_ids = None
            if patch.apply_to_all:
                rule_key = match_key(current["description"])
                if not rule_key:
                    raise HTTPException(
                        status_code=422,
                        detail="this description has no words to match on",
                    )
                matching_ids = [
                    r["id"]
                    for r in transactions.unpaired_descriptions(conn)
                    if is_match(match_key(r["description"]), rule_key)
                ]
            applied_to_count = transactions.update_metadata(
                conn,
                transaction_id,
                categories=parts,
                tags=patch.tags,
                rule_key=rule_key,
                matching_ids=matching_ids,
            )
            row = transactions.get_transaction(conn, transaction_id)
        except transactions.TransactionNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e
        except transactions.AmbiguousTransactionError as e:
            raise HTTPException(status_code=409, detail=str(e)) from e
        except (transactions.UnknownCategoryError, transactions.UnknownTagError) as e:
            raise HTTPException(status_code=422, detail=str(e)) from e
    finally:
        conn.close()
    _transaction_out(row)
    if patch.apply_to_all:
        row["applied_to_count"] = applied_to_count
    return row


# --- goose ------------------------------------------------------------------------
# A question in, cards out. Each card is already in the engine's words; see
# assistant.py for what a model may see and say.


@router.post("/goose")
def goose(request: GooseRequest) -> dict:
    try:
        return {"cards": assistant.ask(request.question)}
    except assistant.NotSetUpError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except assistant.ModelError as e:
        raise HTTPException(status_code=502, detail=str(e)) from e


@router.post("/goose/proposals/{proposal_id}/apply")
def apply_proposal(proposal_id: str, request: ApplyRequest) -> dict:
    try:
        return assistant.apply(proposal_id, request.rows)
    except assistant.ProposalGoneError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except assistant.NotInPreviewError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


@router.post("/goose/proposals/{proposal_id}/undo")
def undo_proposal(proposal_id: str) -> dict:
    # No body, but the id is an unguessable one-time token, so a blind
    # cross-site POST has nothing to aim at.
    try:
        return assistant.undo(proposal_id)
    except assistant.ProposalGoneError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.get("/goose/settings")
def goose_settings() -> dict:
    return assistant.settings()


@router.get("/goose/models")
def goose_models(provider: Literal["ollama", "anthropic"], base_url: str | None = None) -> dict:
    # Only ever asks an Ollama on this laptop, at the fixed /api/tags path.
    return {"models": assistant.model_names(provider, base_url)}


@router.put("/goose/settings")
def save_goose_settings(request: GooseSettingsUpdate) -> dict:
    try:
        return assistant.save_settings(**request.model_dump())
    except assistant.SettingsError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


# --- transfers: every matched pair --------------------------------------------
# One table, one set of endpoints. What a pair is called (transfer, refund,
# credit) is worked out for display by kind_of, never stored.

PairKind = Literal["transfer", "refund", "credit"]


def _transfer_with_display(transfer: dict) -> dict:
    same_account = transfer.pop("same_account")
    transfer["kind"] = kind_of(
        same_account, transfer["debit"]["description"], transfer["credit"]["description"]
    )
    transfer["amount_display"] = format_cents(transfer["amount_cents"])
    for leg in (transfer["debit"], transfer["credit"]):
        leg["amount_display"] = format_cents(leg["amount_cents"])
    return transfer


@router.get("/transactions/{transaction_id}/transfer-candidates")
def list_transfer_candidates(transaction_id: str) -> list[dict]:
    """The exact opposite amount, in any account. Each candidate's `kind` is
    what linking it would make."""
    conn = db.connect()
    try:
        try:
            current = transactions.get_transaction(conn, transaction_id)
            rows = transfers.list_candidates(conn, transaction_id)
        except transactions.TransactionNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e
        except (
            transactions.AmbiguousTransactionError,
            transfers.AlreadyTransferLegError,
            transfers.PendingTransactionError,
        ) as e:
            raise HTTPException(status_code=409, detail=str(e)) from e
    finally:
        conn.close()
    for row in rows:
        row["kind"] = kind_of(row.pop("same_account"), current["description"], row["description"])
        row["amount_display"] = format_cents(row["amount_cents"])
    return rows


@router.get("/transfers")
def list_transfers(kind: PairKind | None = None) -> list[dict]:
    """Every pair, newest first; `kind` narrows it to one kind."""
    conn = db.connect()
    try:
        rows = transfers.list_transfers(conn)
    finally:
        conn.close()
    pairs = [_transfer_with_display(row) for row in rows]
    return [p for p in pairs if kind is None or p["kind"] == kind]


@router.get("/transfers/{transfer_id}")
def get_transfer(transfer_id: int) -> dict:
    """One pair with both legs: what the transaction editor shows as "linked to"."""
    conn = db.connect()
    try:
        try:
            row = transfers.get_transfer(conn, transfer_id)
        except transfers.TransferNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e
    finally:
        conn.close()
    return _transfer_with_display(row)


@router.post("/transfers", status_code=201)
def create_transfer(request: TransferCreate) -> dict:
    conn = db.connect()
    try:
        user_id = users.get_or_create_user(conn)
        try:
            transfer = transfers.create_transfer(
                conn, user_id, request.transaction_id, request.counterpart_id
            )
        except transactions.TransactionNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e
        except (
            transactions.AmbiguousTransactionError,
            transfers.AlreadyTransferLegError,
            transfers.PendingTransactionError,
        ) as e:
            raise HTTPException(status_code=409, detail=str(e)) from e
        except transfers.InvalidTransferPairError as e:
            raise HTTPException(status_code=422, detail=str(e)) from e
    finally:
        conn.close()
    return _transfer_with_display(transfer)


@router.delete("/transfers/{transfer_id}", status_code=204)
def delete_transfer(transfer_id: int) -> None:
    conn = db.connect()
    try:
        try:
            transfers.delete_transfer(conn, transfer_id)
        except transfers.TransferNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e
    finally:
        conn.close()
