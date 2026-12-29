# How BlitZave is built

BlitZave is one Python process on your device. It keeps one SQLite file and serves one
web page. This document maps the pieces and follows the data through them. The tables
themselves are in [SCHEMA.md](SCHEMA.md).

Current as of 2026-11-29, schema version 12.

- [The whole system](#the-whole-system)
- [Layers and their rules](#layers-and-their-rules)
- [Module map](#module-map)
- [Starting up](#starting-up)
- [The sync pipeline](#the-sync-pipeline)
- [A request, end to end](#a-request-end-to-end)
- [Goals: from a balance to the Savings page](#goals-from-a-balance-to-the-savings-page)
- [Does the balance add up?](#does-the-balance-add-up)
- [Goose](#goose)
- [The UI](#the-ui)
- [API endpoints](#api-endpoints)
- [Safety rails](#safety-rails)
- [Files on disk](#files-on-disk)

## The whole system

```mermaid
flowchart LR
  subgraph device["Your device"]
    browser["Browser tab<br/>http://127.0.0.1:8742"]
    subgraph engine["blitzave process: FastAPI on uvicorn"]
      web["web/<br/>the UI, static files served at /"]
      api["api/<br/>routes.py, money.py<br/>/api/*"]
      jobs["jobs.py<br/>sync pipeline, update check"]
      assistant["assistant.py<br/>Goose: plan, lanes, Apply"]
      refine["refine/<br/>pure analysis"]
      store["store/<br/>every SQL statement"]
      sources["sources/<br/>network clients"]
    end
    db[("~/BlitZave/blitzave.db<br/>SQLite, WAL")]
    backups[("~/BlitZave/backups/<br/>copies taken before a migration")]
    keychain[["OS keychain<br/>SimpleFIN access URL,<br/>Claude API key if added"]]
    ollama(["Ollama<br/>127.0.0.1:11434, if you use it"])
  end
  simplefin(["SimpleFIN Bridge<br/>read-only bank data"])
  github(["GitHub Releases<br/>opt-in, at most once a day"])
  claude(["Claude API<br/>opt-in, after a disclosure"])

  browser -->|"GET / (HTML, JS, CSS)"| web
  browser -->|"JSON over /api"| api
  api --> store
  api --> refine
  api -->|"POST /api/sync"| jobs
  api -->|"POST /api/goose"| assistant
  jobs --> sources
  jobs --> store
  jobs --> refine
  assistant --> sources
  assistant --> store
  assistant --> refine
  store --> db
  store -.->|"before a pending migration"| backups
  sources --> keychain
  sources -->|"HTTPS"| simplefin
  sources -.->|"HTTPS, only if turned on"| github
  sources -.->|"question and labels only"| ollama
  sources -.->|"HTTPS, only if chosen"| claude
```

Everything inside the device box works with Wi-Fi off. Only three calls leave the machine:

- the sync with SimpleFIN;
- the update check, which is off until you turn it on;
- Goose's model, only if you choose Claude (or an Ollama on another machine), and only
  after a screen lists what it gets. It never gets a transaction or an amount.

The UI and the API share one origin, so there's no CORS and no second server.

## Layers and their rules

| Layer | May | May not |
|---|---|---|
| `sources/` | call the network (SimpleFIN; GitHub for the opt-in update check; the model Goose uses) | touch SQLite. It returns normalized rows (`sources/base.py`) |
| `store/` | read and write SQLite | call the network, or hold business logic |
| `refine/` | compute: facts in, facts out | do any I/O |
| `api/` | validate requests (Pydantic), call `store/` and `refine/`, format money for display | contain SQL, or call `sources/` directly |
| `jobs.py` | orchestrate a sync: `sources/` → `store/` → `refine/` → `store/` | — |
| `demo.py` | build the made-up household, then teach it through the API | call the network or sync; `--demo` touches nothing real |
| `assistant.py` | orchestrate Goose: a plan from `sources/models.py`, then lanes over `store/` and `refine/` | contain SQL, or give a model a row, a count or a result |
| `web/` | show what the API returns | compute or format money, or call anything but `/api/*` |

The engine (everything but `web/`) is built in small reviewed steps. The UI is
generated quickly, which is safe because the API is a wall: the UI can only show what
the engine already decided.

```mermaid
flowchart TB
  web["web/ (vibecoded)"] -->|"fetch /api/* via js/api.js"| api["api/routes.py"]
  api --> refine["refine/ (pure)"]
  api --> store["store/ (SQL)"]
  api -->|"format_cents()"| money["api/money.py"]
  jobs["jobs.py"] --> sources["sources/"]
  jobs --> store
  jobs --> refine
  store --> sqlite[("SQLite")]
  sources --> net(["network"])
```

## Module map

### Engine (`src/blitzave/`)

| File | Job |
|---|---|
| `__main__.py` | The `blitzave` command. Serves `api/app.py` with uvicorn on `127.0.0.1:8742` and opens the browser. `jobs.start()` picks the profile first: Live when there's a token or a database, Demo on a fresh install. `--demo` is Demo alone, on `8791`, deleted on exit. |
| `host.py` | The engine inside the app, with no server and no port. `start(folder, service, *, keychain_in_folder=False)` opens a data folder the way `blitzave` opens `~/BlitZave` (private files, secrets filed under `service`, the app's own ID, in the keychain or a file, or only in the folder's file with `keychain_in_folder`; Live or Demo; the startup sync); before anything opens Live's database, a first open by this version of BlitZave copies it to `backups/blitzave-before-<version>.db` (and a failed copy means `start()` raises with the data untouched); `start()` also starts the error log (`errorlog.py`) and `stop()` ends it; `handle()` answers one `blitzave://` request by calling `api/app.py`'s app directly, on one event loop of its own; `stop()` runs the shutdown. Loads no web server. |
| `errorlog.py` | The app's error log, `logs/blitzave.log` (only the app starts it; the CLI logs to its console). `start(folder)` puts a handler on the root logger for WARNING and up, from every logger; `stop()` removes it. The format keeps the money out: each record is the time, level, logger name and the message's template (`record.msg`, never filled in with its arguments), and an exception is its type and its `file:line in function` frames, never its message. A message that isn't text is written as its type name. About 1 MB in all: 512 KiB each for `blitzave.log` and one old `blitzave.log.1`. No file or `logs/` folder until the first warning. |
| `jobs.py` | The sync pipeline (`sync`, `sync_month`; a sync never deletes an account, and a bank linked again under new ids hands its stored account and its overlapping rows over to the new ids, so history stays), category-rule application, pair matching, and the opt-in daily update check. Profiles: `Profile` is a name, a data folder and a bank. `LIVE` is `~/BlitZave` with SimpleFIN; `DEMO` is `~/BlitZave/demo` with no bank, so it never syncs. `PROFILE` is the one showing; `open_profile` points `BLITZAVE_HOME` at it, and opening Demo starts it over (`start_demo_over`). Connecting a bank or importing opens Live; nothing else is deleted. `shared_folder()` is where the settings both share are kept. |
| `demo.py` | The Demo profile's made-up household (`build()`), taught through the API in-process (`set_up()`, its own small app, so no startup sync). `start_throwaway()` is `--demo`: a temporary folder and a keychain held in memory (`MemoryKeyring`). |
| `assistant.py` | Goose (see [Goose](#goose)): the plan grammar, the planner prompt with one repair, the Show, Change and Summarize lanes, previews held in memory with Apply and Undo, `fill()` for a model's wording, and the model settings. |
| `backup.py` | Copies the database before a migration and keeps the last three copies. For the app, also `safety_copy_before_version()`: one whole copy (written under a temporary name, then renamed) the first time each version opens the data, keeping the last three by when they were made, never by name. |
| `traces.py` | Goose's dev-mode trace: a `Turn` notes each model call in memory (prompt, raw reply, seconds, the server's usage, the engine's verdict), and `write()` appends it to `traces/` when `BLITZAVE_DEV=1`. Nothing is written otherwise. |
| `api/app.py` | `create_app()`: the FastAPI app and its page rules. It refuses any `Host` but `127.0.0.1` or `localhost` and any write from another page, sets the security headers, mounts `web/` at `/` (and `dev/` at `/dev` when it exists), and starts the startup sync on its own thread. It loads no web server, so the app can use it as well as the CLI. |
| `api/routes.py` | Every `/api/*` endpoint and its Pydantic request models. Maps store errors to 404, 409 and 422. |
| `api/money.py` | `parse_amount()` (text → integer cents) and `format_cents()` (cents → "$1,200.00"). The only money conversions. |
| `sources/base.py` | Normalized row types: `AccountRow`, `TxRow`, `BalanceRow`, `Fetched` (which also carries the cleaned `errors` SimpleFIN sent). |
| `keychain.py` | Where secrets live. The OS keychain when it answers; when it doesn't (a Linux server, WSL), `FileKeyring` keeps them in `credentials.json` (0600) in the data folder. `main()` decides once, at startup; everything else calls `keyring` as usual. `SERVICE` is the name every secret is filed under: `blitzave` for the CLI; the app keeps its own, under its app ID. |
| `sources/simplefin.py` | Claims a setup token, keeps the access URL in the keychain, and fetches accounts, balances and transactions. Guesses each account's type from its name (whole words, so "Admiral Checking" stays; a credit union's "Share Draft" is checking and "Money Market" is savings), and returns the accounts it leaves out (an IRA, a mortgage) as `Fetched.skipped`, names only; `jobs.sync` keeps the latest list in `users.meta` (`skipped_accounts`) and `GET /api/accounts/skipped` serves it, so the Accounts page can name them. Sets `job_guessed` in each new account's `meta` (only a first insert writes meta, so existing accounts never have it). Cleans every message in SimpleFIN's `errors` before anything else sees it: web addresses, `user:pass@host` and hidden characters come out, and it's cut short. |
| `sources/github.py` | One bare GET for the latest release, when the update check is on. |
| `sources/models.py` | Goose's model adapters: `Ollama` and `Claude`, each one `chat(system, messages, schema)` returning a `Reply`: the text, and the usage the response already carries (tokens in and out; Ollama's load, prompt and output seconds; the model that answered). `make_model()` picks one from `ADAPTERS`. `is_remote()` decides by host. The Claude API key lives in the keychain. An Ollama model that can think (Ollama's `/api/show` lists the capability; asked once per model) is sent `think: false`: qwen3 thinks by default, which only costs time on a short JSON plan, and takes no level in between. |
| `store/db.py` | Connects to the database (WAL, foreign keys on, SQLite's scratch space in memory so it never spills to the system's temp folder), runs pending migrations (each file in one transaction with its version bump), and then denies schema changes for the rest of the connection. |
| `store/ingest.py` | Upserts accounts, transactions and balances from a sync, and keeps sync watermarks. Updates a pending row in place until it posts, and deletes one the bank stops sending. `start_reconciling` starts an account's balance check at its first recorded balance. |
| `store/accounts.py` | Lists accounts with their names, job and latest balance; renames one (`meta.nickname`, beside SimpleFIN's `meta.name`); corrects an account's type or job (any such answer, even the same job, removes `meta.job_guessed`; the Accounts page asks about accounts that still have it, under "Not sorted yet", and `GET /api/accounts` serves it as `job_guessed`); reads and writes each account's sync state (`meta.sync`). `reconciliation_facts` gathers what each balance check needs: its start, and every posted row that arrived since. |
| `store/categories.py` | Categories, their plans (amount and schedule), goals (level, home, place in line, milestone), milestones (completing one completes its goals), goal reordering, and "apply to all" rules. |
| `store/transactions.py` | The transaction list (filters, sort, paging), split categories, tags, and the category summary. `list_transactions()` is the one place a filter becomes SQL, for the Transactions page and for Goose: dates, text, tag, any of several accounts or categories, all but some categories, how big, and which way the money went. Goose's category Apply and Undo (`set_category`, `restore_categories`). |
| `store/transfers.py` | Matched pairs: list, link, unlink, and the unlinked legs the matcher looks at. |
| `store/export.py` | Export every table to one JSON document; import one into an empty database, all or nothing. Leaves out the connection hash and generated columns. |
| `store/settings.py` | `settings.json` in Live's folder (0600): what Live and Demo share, today Goose's model. Never a secret, and not in exports. A file, not a table, since every table lives in one profile's database (maintainer call, 2026-11-20). |
| `store/tags.py`, `store/users.py` | Tags (with Goose's additive `tag_transactions`, its undo, a tag's monthly totals, every tag's total over its own dates, the categories each is made of, and the tags inside each category), and the single local user (with its `meta` settings). |
| `store/migrations/` | `001` … `013`, numbered SQL files. The only way the schema changes. |
| `refine/splits.py` | Splits one transaction across categories in whole cents: shares in, parts out, signed like the amount and adding up to it. `whole_shares` turns the API's numbers into whole shares; `percents` gives the editor's percentages back. |
| `refine/categorize.py` | `match_key()` normalizes a description; `is_match()` compares keys. |
| `refine/transfers.py` | Finds exactly opposite debit/credit legs and decides what a pair is called (transfer, refund, credit) when it's shown. |
| `refine/budgets.py` | Monthly budget facts: spent, remaining, pace. |
| `refine/savings.py` | The Savings arc's facts: money set aside per month (into goal accounts, minus out, interest left out), pay-yourself-first (did it go before the spending, under one switchable rule), spending pace against the usual, each day's spending this month with how long Home's bar for it is (`daily_spending`), and each goal's arrival as a range (3- vs 6-month pace; shared accounts fill in order). A milestone's arrival uses the pace of all its accounts together; its goals have none of their own. More than 50 years away is no date (`FARTHEST_ARRIVAL_MONTHS`). |
| `refine/sync_health.py` | Which accounts didn't update on the last sync: left out of SimpleFIN's answer (and kept: a sync never deletes an account), or named by one of its messages. Keeps each one's last good day, and the messages that named no bank. Each account is called by its bank or issuer name, else SimpleFIN's name for it: never the user's, since SimpleFIN is where it gets reconnected. |
| `refine/home.py` | Which one thing Home says: the design's seven rules, plus progress, top to bottom, first match wins (getting started, goal reached, progress, heavier month, goal close, saved first, not yet, steady). A one-time goal's progress marks are 25, 50, 75 and 100% of its amount; each is news for a week after a recorded balance first reached it, and only the highest it's at shows. 100% is "goal reached". A dip is never news. A milestone counts as one goal (its accounts' balances added up); its own goals never make moments of their own. `balances()` gives the overview's cash (checking and savings, goal accounts aside) and what's owed on cards, each None when there's no account of its kind. |
| `words/` | The fixed words: `words/home.py` (Home's headline and sentence per rule, with variants so every sentence is true), `words/savings.py` (each goal's pace line), `words/reconcile.py` (the balance check's one line), `words/sync.py` (the one calm line when a bank hasn't updated, and SimpleFIN's note) and `words/goose.py` (every word on a Goose card, the summary sentence, and the disclosure). Numbers come in as engine figures and go out through `format_cents()`. |
| `refine/totals.py` | What each goal, category and tag adds up to, largest first, and how long its bar is. Goals and spending share one scale, so their bars compare. |
| `refine/recurring.py` | Charges that repeat: `find_series()` and `monthly_cents()`. Pure; the rules are below, under [Recurring charges](#recurring-charges). |
| `refine/trends.py` | A category's or tag's months beside its usual pace: the average month over the 3, 6, 12 and 60 before it. `monthly_trend()` is the facts in cents; `drawn()` gives every line and band a height, so the page only draws. The first piece of trend analytics. |
| `refine/spending.py` | One scope's money by whole month, for Goose's summaries: total, average, highest and lowest month, and how the latest compares. A month the data starts partway through is left out. |
| `refine/rounds.py` | Rounds for a recurring amount: the calendar-aligned stretch it covers (Oct–Dec for every 3 months), spending and pace in the current round, and what each closed round of the year came to. |
| `refine/goals.py` | Splits a goal account's balance across its goals, top first, and gives each goal its state; adds up each milestone from its accounts, with how far each one is toward its own amount and its part of the whole. |
| `refine/reconcile.py` | Does an account's balance add up? Its starting balance plus every row that arrived since, against the latest balance, in cents. Pure; the facts come in as arguments. |

### UI (`src/blitzave/web/`)

| File | Job |
|---|---|
| `index.html`, `css/*.css` | The shell and the design system: `tokens.css` (light and dark), `base.css` (shared parts), `shell.css` (sidebar, title bar, tabs), one stylesheet per page, and `sizes.css` (narrow windows, phones, reduced motion). Rules in `DESIGN.md`. |
| `js/main.js` | The sidebar (with "Export your data"; it folds to icons, remembered in this browser), the page titles, Sync button (its "Synced 2h ago" hint comes from `/profile`, not the browser), update note, and the onboarding gate. |
| `js/theme.js` | Light, dark, or like the device, set before the first paint. |
| `js/ui.js`, `js/sheet.js` | What every page is drawn with: icons, figures whose digits slide, folds, menus, the "what just happened" pill with its Undo, and the sheet that forms open in. Nothing in them knows about money. |
| `js/links.js` | The public site's pages the app links to: the guide, and the feedback form (Web3Forms, on the site only). They open in the browser; the app sends nothing. |
| `js/router.js` | Hash routes → page modules. Each visit gets an element of its own, so a page left while it loads can't paint over the next one. |
| `js/api.js` | The only file that knows API URLs. Passes `*_display` strings through untouched. Pages that use calls added after a release import it as `api.js?v=…`, so a tab left open across an update loads the new one (LESSONS.md 13). |
| `js/pages/*.js` | One module per page: `onboarding`, `home`, `savings`, `goal-form`, `accounts`, `account-detail`, `transactions`, `categories`, `recurring`, `settings`. `goal-form` hands a milestone to `milestone-detail` (its page) or `milestone-form`. |
| `js/components/*.js` | The shared list of transactions (`transactions-list`, with `transaction-more` for an opened row, `linked-pairs` and `months`), `account-job` (what an account is for), Goose (`goose-bar`: small in the bottom right corner of every page until it opens into an input bar, the answer in a layer over the page; it calls `/goose`, `/goose/proposals/{id}/apply` and `/undo`, `/goose/settings`; `goose` draws the goose and moves it), `category-totals` (the Totals and Tags views of Categories), `trend-chart` (the chart in an opened row), `account-name` (how every page says an account's names) and `goal-parts` (the bars, chips and rows goals are drawn with). |

### Outside the package

| Path | Job |
|---|---|
| `dev/` | A throwaway debug page at `/dev`, served only from a source checkout. |
| `evals/` | Goose's planner eval: `planner.toml` (made-up questions and labels, and the plan each should get), `prompts.toml` (a name for each prompt hash), `run.py` (asks a real model, scores, reports, compares) and `runs/` (one JSON line per case per run). Run by hand, never in CI, and never shipped: it's outside `src/`. |
| `docs/` | The website on GitHub Pages: `index.html`, the setup guide at `guide/`, and their images and video in `assets/`. |

## Starting up

```mermaid
sequenceDiagram
  autonumber
  actor You
  participant CLI as blitzave (__main__.py)
  participant DB as store/db.py
  participant Jobs as jobs.py
  participant SF as SimpleFIN
  participant Browser

  You->>CLI: run blitzave
  CLI->>DB: connect()
  DB->>DB: pending migrations? copy the file to backups/, then migrate
  DB->>DB: set_authorizer(deny_schema_changes)
  CLI->>Jobs: start sync on its own thread (Live only)
  Note over CLI,Jobs: startup doesn't wait for it
  CLI->>Jobs: check_for_update() (only if turned on, at most daily)
  CLI->>CLI: bind 127.0.0.1:8742
  CLI->>Browser: open http://127.0.0.1:8742
  alt connected (access URL in keychain)
    Jobs->>SF: fetch accounts, balances, transactions since the watermark
    SF-->>Jobs: normalized rows
    Jobs->>DB: ingest, match pairs, apply category rules
  else not connected yet
    Jobs-->>CLI: skipped (logged, never fatal)
  end
```

Home opens at once, on what's stored; the sync runs behind it. The startup sync is on a
daemon thread (Live only; Demo has no bank), so Home never waits on the bank: the app's
launch budget is 1.5 s and SimpleFIN can take many seconds. While it runs,
`GET /api/profile` says `"syncing": true`; the page checks it every 1.5 s and redraws
when it's false. One sync runs at a time: a lock in `jobs.py`, taken without waiting, so
`POST /api/sync` and `POST /api/sync/month` get a 409 ("A sync is already running.")
instead of queueing. A sync fetches before it writes, and each write commits at once, so
saving a category during one never waits on it. A sync reads the profile once, so
opening Demo while it runs can't send Live's rows to Demo. A failed or skipped sync only
logs; the API still starts. A daemon thread is fine at exit: SQLite rolls back a write
that wasn't finished.

## The sync pipeline

```mermaid
flowchart TD
  start(["startup, or POST /api/sync"]) --> since["since = last watermark minus 7 days, or the oldest<br/>pending row up to 43 days back (first run: 88 days)"]
  since --> fetch["sources/simplefin.fetch(since)<br/>accounts, balances, transactions (pending too)"]
  fetch --> acc["store/ingest.upsert_account<br/>new account: store the guessed job<br/>known account: keep your correction"]
  acc --> tx["store/ingest.upsert_transaction<br/>unique per (account, SimpleFIN id), so re-fetching never duplicates<br/>pending: updated in place; posted: final"]
  tx --> bal["store/ingest.upsert_balance<br/>one row per account per day"]
  bal --> recon["store/ingest.start_reconciling<br/>an account's first balance on this version:<br/>where its balance check starts"]
  recon --> match["refine/transfers.find_pairs<br/>exactly opposite legs, 2-day window<br/>skips legs you unlinked"]
  match --> pairs["store/transfers.create_rule_pairs<br/>matched_by = 'rule'"]
  pairs --> cat["refine/categorize + category_rules<br/>only rows nobody has categorized yet"]
  cat --> health["refine/sync_health.after_sync → store/accounts.set_sync_states<br/>missing from the answer, or named in a message: didn't update"]
  health --> gone["store/ingest.remove_vanished_pending<br/>pending rows in the window the bank no longer sends"]
  gone --> wm["store/ingest.set_watermark"]
```

Every step is safe to run again, and your corrections survive it:

- an account type you corrected;
- a category you chose;
- a pair you unlinked.

**Pending rows** come in under the id they'll post with, so there's no matching one row
to another. They're listed and marked, and take a category and tags, but `activity`
leaves them out, so no total counts one until it posts. A pending row that was bought
inside the window and isn't in the answer was canceled (or posted under another id), so
it's deleted. Only from an account that came back with no problem, and from none when
SimpleFIN reports a problem without naming a bank: then a missing row may only mean a
broken connection. A sync reaches back to the oldest pending row so it's seen posting,
however late; 43 days at most, since SimpleFIN warns past 45.

`POST /api/sync/month` runs the same steps for one calendar month, but records no
balance. It leaves the watermark and sync health alone: re-fetching a month says
nothing about whether the banks are up to date.

## A request, end to end

```mermaid
flowchart LR
  ui["page module"] -->|"js/api.js"| route["api/routes.py"]
  route --> pyd{"Pydantic model<br/>valid?"}
  pyd -->|no| e422["422<br/>(nothing written)"]
  pyd -->|yes| st["store/ function"]
  st --> sql[("SQLite<br/>CHECKs, UNIQUE, FKs, triggers")]
  sql -->|"refused"| e409["409 with the rule's message"]
  sql -->|ok| rf["refine/ (if the answer needs analysis)"]
  rf --> fmt["format_cents() adds *_display"]
  fmt --> ui
```

- **Bad shape** (a half-filled goal, a malformed amount) stops at Pydantic with a
  422.
- **A rule broken against existing data** (a second goal in a critical goal's
  account) is refused by a database trigger and comes back as a 409.

The UI is built so you rarely reach either: it disables what it knows the engine would
refuse, and says why.

**Splits.** A split is kept in cents (`{category_id: cents}`) and adds up to the
transaction exactly. The UI sends shares; `refine/splits.py` turns them into cents.
It goes from the largest share to the smallest: each part is rounded to the cent, half
up, and the smallest takes what's left. $10.01 in half is $5.01 and $5.00. Totals are
plain sums of those parts.

## Goals: from a balance to the Savings page

A goal is a `savings` category with an amount, a level and a home. The home is an asset
account whose job is `targeted`, shown in the UI as **Goal account**. The money on the
page comes from that account's latest synced balance, not from adding up deposits.

```mermaid
sequenceDiagram
  participant Page as web: savings.js
  participant API as api/routes.py
  participant Store as store/
  participant Refine as refine/goals.py

  Page->>API: GET /api/goals
  API->>Store: accounts.list_accounts() (job and latest balance)
  API->>Store: categories.list_categories() (plans and goal fields)
  API->>Refine: savings_by_account(accounts, categories)
  Refine->>Refine: each goal account: fill(balance, goals in fill_order)
  Refine-->>API: per goal: saved, to go, percent, state<br/>per account: unassigned · overall: total
  API-->>Page: the same, plus *_display strings
  Note over Page: Page draws rings and bars from the engine's numbers. It never adds or subtracts money.

  Page->>API: PUT /api/accounts/{id}/goal-order {goal_ids}
  API->>Store: categories.reorder_goals() (every active goal, once, or 409)
  API->>Refine: savings_by_account(...)
  API-->>Page: that account with its new split
```

**The split** (`refine/goals.fill`):

- **Regular goals:** the balance fills them in `fill_order`, top first, each up to its
  amount. Whatever is left is `unassigned_cents`.
  - $500 with a $300 PS5 first and a $12,000 Japan trip second: the PS5 gets $300 and
    Japan $200.
  - Reverse the order: Japan gets $500 and the PS5 $0.
- **Critical goals:** a critical goal has its account to itself, so it gets the whole
  balance, even past its amount. $10,000 toward $9,000 shows as 111.1%.
- **State:** `backlog` (nothing yet), `in_progress`, `done`, or `completed` (bought;
  stored as `completed_on`, and no longer shares the money).
- **Withdrawals:** money that leaves the account lowers the balance, so it comes off
  the bottom of the line.

**Milestones** (`refine/goals.milestones`, migration 013): one target, like Retirement
$1.2M, that owns whole goal accounts (a 401k, an IRA). Each account holds one critical
goal with `milestone_id` set, its child, so the critical rule is unchanged.

- **Its progress** is what its children hold together, each child its account's
  whole balance, against the milestone's own amount. It can pass 100%.
- **A child's own amount is optional** ("your aim" in the UI). It's there to help balance
  the accounts. Without one, the child has no `to_go_cents` or `saved_percent`, and its
  state is `backlog` (nothing there) or `in_progress`.
- **`GET /api/goals` adds `milestones`**: each open one with its figures, its pace line
  and its `accounts`. Each account has its names, its balance, how far its child is toward
  its own amount (what's there, to go, percent, state), and `share_percent`, its part of
  what the milestone holds (whole percents that add up to 100). An empty milestone is
  listed too. Its children still appear in the page's `accounts`, one per account.
- **Counted once.** Home, trajectories and "goals underway" count a milestone as one
  goal and skip its children. A child with no amount is never asked "was that the goal?".
- **Joining and leaving.** `PATCH /api/categories/{id}` with `milestone_id` attaches a
  critical goal or (null) detaches it. Switching a child to regular takes it out of
  its milestone. Either way it needs an amount of its own, or it's a 422.
- **Completing a milestone** completes its open goals the same day. **Deleting one** is
  refused while any goal belongs to it.

**"Was that the PS5?"** (`refine/goals.goal_questions`):

- **When it asks.** Money left a goal account in the last 30 days, and the amount is
  within 10% of what a goal in that account needed (`QUESTION_NEAR_SHARE`), so sales tax
  or a sale price still matches. The goal must also have been funded just before the
  money left: the split is worked out with that withdrawal added back. If more than one
  goal is near, the closest is asked about (a tie goes to the one higher in line).
- **How often.** One question per goal, about the newest such withdrawal.
- **Yes.** Completes the goal on the day the money left.
- **Either answer.** It's stored on the transaction (`meta.goal_question`), so it's
  never asked again. Answering checks the amount with the same rule as asking
  (`refine/goals.is_near`), so anything asked about can be answered.
- **When nothing matches.** A withdrawal that matches no funded goal just lowers the
  balance. No question.

## Recurring charges

`refine/recurring.py` is pure: `store.transactions.recurring_rows()` hands it every debit in
`activity` (posted, never a transfer leg or a credit), and `today` is passed in. A merchant is
the `match_key()` of the description; the whole group must form one series, so a one-off
purchase under the same key hides it. The rules (maintainer, 2026-12-18), as constants:

- At least 3 charges, evenly spaced by `purchased_on`: the usual gap is the median gap, and
  every gap is within 2 days or 15% of it, whichever is more. The usual gap is at least 7 days
  (a daily latte isn't a subscription).
- Steady amount: every charge within 5% of the median, in integer cents.
- One price change is kept: an older run of at least 2 charges and a newer run of at least 1,
  each steady, more than 5% apart. The series carries on at the newer price and reports
  what it was, what it is, and the date the new price first appeared. Two changes, or a
  one-off, is no series.
- Active until the last charge plus the usual gap plus its slack; after that, lapsed.
- The monthly figure adds each active series: a monthly one (a usual gap of 28 to 31 days)
  counts once, any other rhythm as `amount * 365.25 / 12 / every_days`.

Annual charges need three years of history, so the page says how far the data goes
(`history_from`). Home shows only the next few charges, from `next_on`, as one quiet "Coming up" list (maintainer call, 2026-12-18). Nothing here is a badge or a nudge.

## Does the balance add up?

An account's page says whether the transactions BlitZave has add up to what the bank
reports. It is one calm line under the balance, never on Home, and a gap is never a
failure state.

**The rule** (`refine/reconcile.py`), in integer cents with no tolerance:

    latest balance == starting balance + every posted row that arrived since

- **The start** is the first balance a sync records for the account, kept in
  `accounts.meta.reconciliation_start` with the account's newest posted transaction id
  at that moment, and the ids of any rows still pending.
  It is set once, by `store/ingest.start_reconciling`, and never moved. No result is
  stored: it is worked out on every read, so a late row or an import shows at once.
- **Arrival, not date.** A SimpleFIN answer carries the balance and its transactions
  from the same refresh, so a balance already holds every row BlitZave had when it came
  in. "Arrived since" means a higher transaction `id` than the start's, or a row that was
  pending then and has posted. Dates can't say:
  a balance is a moment and a row is only a day, and a bank may date a row earlier than
  the day it sends it.
- **The week guard.** A row that arrives later but is dated more than 7 days before the
  start is an old month filled in (the month's Sync button), already in the starting
  balance, so it doesn't count.
- **Late rows heal.** The start never moves, so a row that comes through late closes
  its own gap at the sync that brings it.
- **`POST /sync/month` records no balance.** Its answer's balance is today's, but its
  rows are one month's, so the check would see a gap that isn't there.

| Case | Result |
|---|---|
| Start $1,000.00; a $20.00 charge dated 3 days back arrives after it | Counted. Matches once the balance has it. |
| Two syncs on one day; the second overwrites the day's balance | Matches. The start is in `accounts.meta`, so it is never overwritten. |
| A September row arrives, dated over a week before the start | Not counted: matches. |
| The bank counts a $40.00 row that hasn't come yet | Off by $40.00 until it arrives, then matches. |

`GET /accounts` and `PATCH /accounts/{id}` give each account a `reconciliation` object
(`status` `matches` or `off`, the gap as `gap_cents` and `gap_display`, and the engine's
`sentence`). It is null until a sync starts
the check. The page shows only the sentence: "Savings matches what the bank reports." or
"Savings is $42.10 off from what the bank reports; some transactions may not have come
through yet." Pending rows don't count here, so one a bank counts early closes the gap
when it posts.

## Goose

Goose is BlitZave's persona: the calm ally that has your back, never a scorekeeper.
In the app, Goose is where you ask about your own money. A question becomes a plan,
and the engine runs it. The model plans; it never reads your data, and nothing comes
back to it.

```mermaid
flowchart LR
  you(["You"]) -->|"question"| planner["Planner<br/>your model"]
  planner -->|"Plan: 1–3 intents"| engine["Engine<br/>assistant.py lanes"]
  engine -->|"cards"| you
  engine -->|"slot names only, never values"| writer["Writer<br/>same model, optional"]
  writer -->|"a sentence with {slots}"| fill["fill()"]
  fill -->|"engine's figures, or its own sentence"| you
  engine -. "rows, counts, results: never" .-x planner
```

1. **Plan.** The planner gets the question, today's date and your labels: category and
   tag names, and accounts as aliases like `A1 (checking)`, never their names or
   numbers. It answers with one JSON plan. Ollama holds it to the schema with a
   grammar, Claude with structured outputs, and Pydantic validates it against your
   labels. A plan that doesn't fit gets one repair, which quotes the model's own reply.
   After a second miss, the card says so in fixed words.
2. **Run.** Each intent goes to its lane:
   - **Show** (`show_transactions`) lists the rows, each with its account. Its filter is
     whatever `list_transactions()` can narrow by, and every field is checked before it
     runs: labels must be yours, and amounts go through `parse_amount()`. "Money in",
     "money out" and "everything except rent" leave out card payments and transfers, and
     say so, unless the question is about one account.
   - **Change** (`propose_tag`, `propose_category`) shows a preview with a box per row.
     It writes nothing until Apply, and Apply takes only rows the preview showed (422
     otherwise), once, in one commit. Undo takes back exactly what it wrote. Pair legs
     are left out, so a trip's tag never catches the card payment.
   - **Summarize** (`spending_summary`) works out one category's, one tag's, or all
     spending's whole months.
   - `clarify` and `decline` get fixed words from `words/goose.py`.
3. **Word.** For a summary, the model may suggest a sentence. It gets the question and
   the fixed list of slot names with what each means (`words/goose.SLOTS`), never a
   value, so its request is the same whatever your figures are. It writes `{slots}`
   instead of numbers. `fill()` swaps in the engine's display strings, or throws the
   sentence out (a typed digit, month or number word, a comparison it couldn't have
   seen, a slot this summary doesn't have, a scorekeeper word, or more than two
   sentences) and shows the engine's own.

No memory: each question stands alone. A preview lives 15 minutes in memory, and a
restart forgets it.

| Guarantee | Enforced by | Proven by (`tests/test_goose.py`) |
|---|---|---|
| G1. No row or result reaches a model | The planner's prompt is built from labels only; the writer gets slot names only (`words/goose.SLOTS`) | Every description, merchant and account name carries `CANARY`, and no request holds it, an amount or a month; the writer's request is identical after every figure changes |
| G2. Nothing flows back to the planner | No conversation memory; a lane's result goes only to the API response | The same question sends an identical request after a show, a preview, an Apply and a summary |
| G3. No number or comparison a model typed is shown | `fill()` | Typed figures, typed comparisons, unknown slots and scorekeeper words fall back |
| G4. Nothing changes without your click | Previews write nothing; Apply checks the rows; one commit; Undo | Apply outside the preview is a 422; a second Apply is a 404; Undo restores |
| G5. Remote is decided by the host | `models.is_remote()`; saving a remote model needs `remote_ok`, sent after the disclosure | An Ollama at 192.168.1.5 needs consent; the key never reaches the database, its WAL, a backup or an export |

### Watching Goose: the dev trace and the eval

The guarantees say what a model can't do. These two say how well it does its job.

- **The dev trace.** Start with `BLITZAVE_DEV=1 uv run blitzave` and every question
  becomes one line in `~/BlitZave/traces/YYYY-MM-DD.jsonl`: each call's step (`plan`,
  `repair`, `write`), the prompt, the model's raw reply, the seconds, and the
  engine's verdict (`fits`, what didn't fit, `kept`, or which `fill()` rule refused
  the sentence). It holds only what crossed to the model and back, so it's no more
  private than the requests themselves, and grepping it for your own amounts is a way
  to check G1 in real use. It's never read back into a prompt (G2) and isn't in a
  backup or an export. Off by default, installs included.
- **The eval.** `uv run python evals/run.py ollama qwen3:8b` puts every case in
  `evals/planner.toml` through the same `_plan()`, repair included, and scores the
  plan strictly: same intents, same order, every field as expected, and a filter the
  question didn't ask for is a miss. Summary cases also go to the writer, and its
  sentence is scored by `fill()`'s rules. A run is kept in `evals/runs/`, and every
  line carries its stamp: hashes of the answer key and the prompts, the git commit and
  whether the tree was dirty, the model (and for Ollama its digest, its version, and
  whether thinking was off), the settings sent, and the machine. Each call keeps the
  server's usage: tokens, and Ollama's load, prompt and output seconds. A run is
  written as `.jsonl.partial` until every case is in, so an unfinished one is never
  charted. A case whose every reply was empty is the server's failure, not the
  model's: it's an error, and three in a row stop the run.
- **The privacy proof.** `tests/test_privacy_wire.py` checks the bytes, not the
  arguments to `chat()`: it taps httpx's transports, so every request the process
  sends is recorded as it went out, and runs every intent through every adapter in
  `models.ADAPTERS` against a canary household (CANARY in every description,
  merchant, bank and account; odd account numbers and amounts; a fake SimpleFIN URL
  and API key). Only the configured host is contacted, the key appears only in its
  auth header, and no canary, account number or amount is in any URL, header or body.
  A leaky test adapter must be caught, so a pass means something. The same check runs
  on real models with `evals/run.py --privacy`: `privacy.toml`'s adversarial
  questions and every planner question, end to end through `assistant.ask()` in a
  throwaway `BLITZAVE_HOME`, with the tap passing each request on. One hit fails the
  run. Runs go to `evals/runs/privacy/`, every byte kept except the API key.
  `evals/privacy_charts.py` draws four figures from those runs and searches every
  recorded request again for the household's data, so a figure can show only what the
  bytes hold; it refuses to draw if the leaky control wasn't caught.
- **Reading runs.** A run keeps every plan and writer sentence, so `--report` and
  `--compare` score them again against today's `planner.toml` and `fill()`, without
  a model, and say which cases score differently from what was recorded. `--report`
  prints a row per run (pass rate, median, p90 and slowest seconds, median tokens).
  `--compare OLD NEW` lines two runs up case by case: what differs in their stamps,
  and which cases the change fixed, broke, or still gets wrong for another reason.
  `evals/prompts.toml` names each prompt hash, and CI fails until today's has an entry.
  `evals/charts.py` (the `eval` dependency group, installed in CI) draws a run's
  figures with pandas and matplotlib, after checking its counts against `run.py`'s
  own: outcomes, pass rate by group, kinds of miss, seconds per case, and, for runs
  that kept usage, where a question's seconds went by stage, with median tokens.
  `--compare OLD NEW` draws one square per case, colored where it was fixed or broke. `tests/test_evals.py` checks in CI that every case is a valid plan and that a
  planner answering as expected passes them all.

A real question worth keeping goes from the trace into `planner.toml` only after it's
rewritten with made-up names: the repo is public.

## The UI

| Route | Page | Endpoints it calls |
|---|---|---|
| `#/onboarding` | Bring in an export (optional), connect SimpleFIN, first sync, accounts, update-check choice, an optional first goal | `/import`, `/connect`, `/sync`, `/accounts`, `/updates` |
| `#/settings` | The profile row above the sidebar footer opens it. Demo or Live (Live greyed until a bank is connected), and Goose's model: provider, model list, key with Save and Reset, the disclosure | `/profile`, `/connect`, `/goose/settings`, `/goose/models` |
| `#/home` (default) | The ring: how far through the month, one headline and sentence. "Show the details" adds four figures (in checking and savings, set aside for goals, on your cards, spent this month), then cards for this month's budgets, the goals and the next few charges; every row is a link to its page. The cards fill in after the ring, and a card with nothing to show is left out. When a bank hasn't updated, one quiet line under the sentence links to Accounts. | `GET /home`; the cards: `GET /categories/summary` (this month), `GET /goals`, `GET /recurring` |
| `#/savings` | The total in goal accounts; "was that the goal?" questions; milestones with each account's progress, critical goals, shared lines, free goal accounts, completed this year; reorder | `GET /goals`, `PUT /accounts/{id}/goal-order`, `POST /goals/questions/{id}` |
| `#/savings/new`, `#/savings/:id` | Goal form: name and amount, level, home, when; mark as bought; delete. `new?kind=milestone` makes a milestone; `new?milestone=ID` adds an account to one | `GET /goals`, `POST/PATCH/DELETE /categories` |
| `#/savings/:id` (a milestone) | Its page: one bar made of its accounts, then each account's progress, and the ones already completed. `?edit=1` is its form | `GET /goals`, `PATCH/DELETE /categories` |
| `#/accounts` | Accounts grouped by job; rename one; job picker; goal accounts locked while they hold goals. A card whose bank hasn't updated says so in one line | `GET /accounts`, `GET /goals`, `PATCH /accounts/{id}` |
| `#/accounts/:id` | One account, its names (and Rename), whether its balance adds up, and its transactions. Says when its bank hasn't updated | `/accounts`, `PATCH /accounts/{id}`, `/transactions` |
| `#/transactions` | The ledger: months that run on as you scroll, filters, categorize, tag, link pairs | `/transactions`, `/categories`, `/tags`, `/transfers`, `/sync/month` |
| `#/categories` | Goals and savings first, then expenses: budgets every 1–12 months, pace for the month or round, and this year's closed rounds | `/categories`, `/categories/summary`, `/categories/totals`, `/tags/summary` |

The UI holds no money logic. Amounts are typed as text and sent as typed; the engine
parses them. Everything shown is a `*_display` string. Raw cents are used only for
geometry, such as how far a bar or ring is filled.

## API endpoints

All under `/api`. `http://127.0.0.1:8742/openapi.json` describes them while BlitZave runs. FastAPI's
`/docs` pages are off: they run a script from another site, beside the money data.

| Method | Path | What it does |
|---|---|---|
| GET | `/health` | Liveness. |
| GET | `/connect` | Whether a SimpleFIN access URL is in the keychain, whether Demo is showing, and whether this run can connect (not `--demo`). `problem` is `missing` (connected once, but the token is gone), `revoked`, `payment` or null. |
| POST | `/connect` | Exchanges a setup token for an access URL and stores it in the keychain. Connected already, it replaces the saved one and changes nothing else; a refused token leaves the old one working. 409 while a sync runs, before the token is used. |
| GET | `/profile` | Which profile is showing (`live` or `demo`), whether Live can open, whether it has a bank to sync, `last_synced_at` (unix seconds of the last full sync, or null), and `in_app` (true only inside the app: the UI's one signal for showing Settings' "Your data"). |
| PUT | `/profile` | Opens Live or Demo. Demo starts over; Live is 409 until there's a token or a database, and always in `--demo`. |
| POST | `/sync` | Runs the sync pipeline now. 400 in Demo, which has no bank. Also returns `last_synced_at`. A 400 carries `problem` beside `detail`: `missing`, `revoked` or `payment` when it's the connection, else null. |
| POST | `/sync/month` | Re-fetches one calendar month. |
| GET | `/updates` | What the update check last stored. Never goes online. Inside the app, `handled_by_app` is true and there's never a newer version: the app updates itself. |
| PUT | `/updates` | Turns the daily update check on or off. 409 inside the app, where the check stays off. |
| GET | `/data/backups` | The safety copies in `backups/`, newest first: `name`, `kind` (`version`, `layout`, `removal` or `restore`), `version` (for `version` copies), `made_at` (unix seconds) and `size_bytes`. Only those four file-name patterns. App only: 409 on the command line. |
| POST | `/data/restore` | Replaces the data with a listed copy (`name`; anything else is 404). Today's data is kept first as `backups/blitzave-before-restore-<day>-<time>.db` (last three kept, never the copy being restored); the copy goes in through SQLite's backup API, then the normal open migrates it forward. 409 while a sync runs, for a damaged copy or one from a newer BlitZave (nothing changes), and on the command line. Answers with the profile. |
| POST | `/data/delete-all` | Deletes the app's keychain entries (under its own service name, never the CLI's `blitzave`) and everything in the app's folder, then starts over at a first run (Demo). 409 while a sync runs, and on the command line. Answers with the profile. |
| GET | `/accounts` | Accounts with `name` (the user's, or SimpleFIN's until there is one), `simplefin_name`, type, job and latest balance; `sync_health`: `last_ok_on`, `problem` (`missing`, `bank_error` or null) and `note` (the line, when there's a problem); and `reconciliation` (null until a sync starts the check). |
| PATCH | `/accounts/{id}` | Renames it (`name`; null goes back to SimpleFIN's), corrects its type and job, or both. 409 when the type or job can't change (it holds goals), and the name is then left as it was too. Returns the account in the same shape as `GET`. |
| GET | `/categories` | Every category with its plan and goal fields. |
| POST | `/categories` | Creates a category; with `goal_level` and `account_id`, a goal (with `milestone_id`, one that belongs to a milestone and may have no amount); with `is_milestone: true`, a milestone. |
| GET | `/categories/summary` | Totals per category for a date range, with monthly pace, and `rounds` for recurring expense budgets (the current round and this year's closed results). |
| GET | `/categories/totals` | What each goal, category and income adds up to from `start` to `end`, with its months. A spending or income category carries its `tags`: only the part filed there, in those dates, so they needn't add up to it. |
| GET | `/categories/{id}/trend` | A spending or income category's last 12 months, ready to draw: heights from 0 to 1, the scale, its budget as a monthly amount, and its usual pace over 3, 6, 12 and 60 months (`ready` once there's that much history). 409 for a savings category. |
| PATCH | `/categories/{id}` | Edits name, kind, plan, goal home, `completed_on`, `is_milestone`, or `milestone_id` (a critical goal joins a milestone; null leaves it). Completing a milestone completes its goals. |
| DELETE | `/categories/{id}` | Deletes it. 409 while transactions use it, or while goals belong to a milestone. |
| GET | `/home` | Home's one card: `rule`, `headline`, `support`, the month ring (`day`, `days_in_month`), three figures (spent so far, set aside this month, goals underway), the overview's `cash_display`, `owed_display` and `saved_for_goals_display` (null when there's no account of that kind), plus `sync_note`: the one line about the connection when SimpleFIN can't be used, else about banks that didn't update, or SimpleFIN's note when it named no bank, or null. `connection_problem` says when it's the connection (`missing`, `revoked`, `payment`). Read-only. |
| GET | `/recurring` | The series found among debits in `activity` (merchant, `every_days`, `every_display`, amount, any one `price_change`, first and last charge, `active`, `next_on` (when the next charge is due: the same day next month for a monthly bill, else the usual gap after the last; null once lapsed), and `charges`: every charge in it, newest first, as id, date and amount), the monthly cost of the active ones, and `history_from`, the date the data starts. Computed on every request; no table. |
| GET | `/goals` | Goal accounts with their goals filled in line (each with a `pace_line`), the total, open `milestones` with their accounts, completed goals and milestones, and any "was that the goal?" questions. |
| PUT | `/accounts/{id}/goal-order` | Reorders an account's goals; returns the new split. |
| POST | `/goals/questions/{transaction_id}` | Answers a question: `bought` completes the goal on the day the money left; `other` only records it. Never asked again. |
| GET | `/export` | Every table as one JSON file (a download). No credential, no connection hash. |
| POST | `/import` | Loads an export into a fresh install, all or nothing. 409 if the install has data; 422 for another schema version or a row the database refuses. |
| GET / POST / DELETE | `/tags`, `/tags/{id}` | Tags. |
| GET | `/tags/summary` | What each tag adds up to over its own dates: count, first and last day, months, and the `categories` it was filed under, which add up to its total to the cent. |
| GET | `/tags/{id}/trend` | The same for a tag, over its own months, with its categories stacked in `parts` (the largest five and the rest). `months` is empty for a tag inside one month. |
| GET | `/transactions` | The ledger: account, dates, search, category, tag, kind, sort, paging, pair grouping. With a `start`, `earlier_on` is the date of the newest earlier row that matches the same filters. Each row's `splits` (category, cents, percent). |
| PATCH | `/transactions/{id}` | Sets split categories as shares (`categories`), stored as cents; sets tags; `apply_to_all` saves a rule. |
| GET | `/transactions/{id}/transfer-candidates` | Exactly opposite legs that could pair with it. |
| GET | `/transfers` | Matched pairs; `?kind=transfer\|refund\|credit`. |
| GET | `/transfers/{id}` | One pair. |
| POST | `/transfers` | Links a pair by hand. |
| DELETE | `/transfers/{id}` | Unlinks a pair. It stays unlinked through later syncs. |
| POST | `/goose` | A question in, cards out, in plan order. 409 until a model is chosen; 502 if the model can't be reached. |
| POST | `/goose/proposals/{id}/apply` | Writes a preview's change to the rows still checked, sent as their positions. 404 if used or expired; 422 for a row the preview didn't show. |
| POST | `/goose/proposals/{id}/undo` | Takes back exactly what that Apply wrote. |
| GET | `/goose/settings` | The chosen model, whether it's remote, whether a key is saved (never the key), and the disclosure. |
| PUT | `/goose/settings` | Chooses the model, for Live and Demo both (`settings.json`). A remote one needs `remote_ok: true`; a Claude key goes to the keychain. |
| GET | `/goose/models` | Names to offer: Claude's short list, or what an Ollama on this device has (never another machine's). Empty when Ollama can't say. |

## Safety rails

- **Loopback only.** The server binds `127.0.0.1`, never `0.0.0.0`.
- **One origin, no CORS.** The UI is served by the engine itself.
- **Only our own name gets an answer.** `TrustedHostMiddleware` in `create_app()`
  refuses (400) any request whose `Host` header isn't `127.0.0.1` or `localhost` (or
  `blitzave.localhost`, the app's window on Windows), on every path: the API,
  `/dev` and the UI. Without it, DNS rebinding (a site pointing its own name at
  127.0.0.1) would let any web page read and change the user's data. Only the name is
  checked, not the port. `tests/test_trusted_host.py`.
- **Only our own page can write.** `same_origin_writes` in `api/app.py` refuses (403)
  any non-GET request whose `Origin` isn't this server's own, or, inside the app only,
  the app's window (`APP_ORIGINS`: `blitzave://localhost`, and `http://blitzave.localhost`
  on Windows; the CLI never accepts them),
  so a site the user visits can't make their browser change data (a blind
  `POST /api/sync`, say). No `Origin` means no browser page, so curl and the tests go
  through. Every answer but the API docs also carries a CSP (own files only, no
  framing), `nosniff` and `no-referrer`. `tests/test_same_origin.py`. Every `/api/*`
  answer, errors and the export download included, carries `Cache-Control: no-store`, so
  no browser or web view keeps money data; pages and static files keep `no-cache`
  (`tests/test_private_disk.py`).
- **Outside addresses are checked before they're trusted.** A setup token and the
  access URL it returns must be `https`, and a failed call's body is never shown. An
  imported export never carries Goose's settings, and a Claude key only ever goes to
  `api.anthropic.com`.
- **The credential lives in the OS keychain**, or, on a machine with none, in
  `credentials.json` (0600) in the data folder. It's never in the database, logs or
  exports. The database stores only a hash of it (`users.simplefin_hash`).
- **SimpleFIN's messages are cleaned at the source.** `sources/simplefin.py` takes out web addresses, `user:pass@host` and hidden or direction-changing characters, and cuts each message short, before it's logged, stored or shown. Home shows one only in quotes, as SimpleFIN's note, and only when it names none of your banks; no model reads it.
- **Bank access is read-only.** SimpleFIN can't move money, and neither can BlitZave.
- **Goose's model plans and never reads.** It sees the question and your labels, never a
  row or a result, and its only words you see are a summary sentence that passed
  `fill()`. Bank text is untrusted, and no model reads it. Every Goose body is JSON, so
  a page on another site can't send one blind. See [Goose](#goose).
- **Money is integer cents end to end.** `parse_amount()` and `format_cents()` are the
  only conversions.
- **The schema changes only through migrations.**
  - After migrating, `deny_schema_changes` blocks DDL, `ATTACH` and the like for the
    rest of the connection.
  - CI refuses edits to a migration that has shipped.
- **A copy before every migration** of a database that already holds data. If the copy
  fails, nothing changes.
- **A split that doesn't add up to its transaction is refused.** A trigger checks every
  write, so the parts of a split are whole cents that sum to the amount.
- **The database guards its own rules.** CHECK constraints and triggers back up what
  the API already validates.

## Files on disk

| Path | What |
|---|---|
| `~/BlitZave/blitzave.db` | Everything: accounts, transactions, categories, goals, rules, pairs, balances. |
| `~/BlitZave/backups/blitzave-vNNN-YYYY-MM-DD.db` | A copy taken before migrating from version NNN. The last three are kept. |
| `~/BlitZave/traces/YYYY-MM-DD.jsonl` | Dev mode only (`BLITZAVE_DEV=1`): what each Goose question sent a model and got back. Safe to delete. |
| `backups/blitzave-removal-YYYY-MM-DD.db`, `blitzave-before-<version>.db`, `blitzave-before-restore-<day>-<time>.db` | Before the Remove button deletes an account; before a new version of the app first opens the data; before a restore (app only). The last three of each kind are kept. The app lists and restores them (`your_data.py`). |
| OS keychain, service `blitzave` | The SimpleFIN access URL, and a Claude API key if you add one for Goose. The app keeps its own, under its app ID, and never reads these. |
| `~/BlitZave/credentials.json` | The same secrets, only on a machine with no keychain. 0600. Never exported or backed up. |

`BLITZAVE_HOME` moves the data folder. The tests use it to get a fresh folder each.
It doesn't move the keychain entry, so a fresh folder still syncs the real bank;
the tests replace the keychain to avoid that.
