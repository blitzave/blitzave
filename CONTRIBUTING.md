# Contributing to BlitZave

Thanks for being here. BlitZave is a personal finance app that runs on your own
device and **has your back**: it reflects what you're doing with money, calmly,
and never keeps score. Every contribution, from a typo fix to a new detector,
helps more people feel in control of their money.

- **Chat first** on [Discord](https://discord.gg/akSZ794XxG) if you're
  unsure whether an idea fits. A five-minute conversation saves a rewritten PR.
- **Small PRs win.** One focused change, with tests, that a reviewer can read
  end to end.

---

## The rule above all others: ally, never scorekeeper

Before you ship anything, ask:

> **Does this behave like an ally, or like a scorekeeper?**

| Situation | Scorekeeper (not accepted) | Ally (what we ship) |
|---|---|---|
| A bad month | "Streak broken. You missed your goal." | "Rough month. Happens. Your 3-month average is still up." |
| Overspending | "You overspent on dining again." | "Dining ran higher this month. Want to see what shifted?" |
| A win | (silence, or a hollow badge) | "Your no-spend mornings held. That's $180 toward your emergency fund." |

BlitZave **reports behavior; it never scolds it.** Any copy, color, or mechanic
that turns a dip into a failure state is a bug, even if it's technically
accurate. In practice:

- **Red means a real failure only**: a request that errored, a sync that
  couldn't finish. Never a number the user didn't like.
- **No streaks, grades, or guilt.** Plain sentence case. Calm, neutral to warm.
- **Calm on top, power underneath.** The default view is sparse; the detail
  lives one tap down.

## Lines we don't cross

- **Bank access is read-only, always.** BlitZave can never move money.
- **Tracking, not management.** We track savings and investments; we never
  advise on them.
- **No invented numbers.** Every figure a user sees comes from deterministic
  code over their own data.
- **Local-first.** The server binds to `127.0.0.1` only. The only network call
  on by default is the user's own bank sync. The one optional call, a daily
  update check, stays off until the user turns it on and sends nothing about
  them. The Mac app is the exception: it says that it updates itself, then does,
  until Settings turns it off (`app/src/updates.rs`). No telemetry, no analytics, no remote fonts or CDNs in the UI.
- **Secrets live in the OS keychain** (or, with none, a 0600 file in the data
  folder: `keychain.py`), never in the database, logs, exports,
  issues, or screenshots.

**Not now (on purpose):** hosting and user accounts, payments, mobile
apps, proactive notifications, usage metrics, and gamification. If your idea
needs one of these, open a discussion first. It's likely a "later," not a "no."

---

## How the code is organized

```
src/blitzave/
├── __main__.py   # starts the server on 127.0.0.1:8742; syncs on startup
├── sources/      # SimpleFIN fetch + normalize
├── store/        # SQLite access and numbered migrations
├── refine/       # pure analysis: categorize, transfers, budgets, goals, (soon) behavior detectors
├── api/          # FastAPI routes and money parsing/formatting — the contract
├── jobs.py       # the sync pipeline
└── web/          # the UI: plain HTML/CSS/JS modules, served at /
tests/            # pytest; synthetic fixtures only
```

[ARCHITECTURE.md](ARCHITECTURE.md) has the diagrams: the whole system, the sync
pipeline, a request end to end, and how goals get their money. [SCHEMA.md](SCHEMA.md)
lists every table, column and trigger. Update both when you add a migration, an
endpoint or a module.

There are two zones, and the API is the wall between them:

| Zone | Where | How we build it |
|---|---|---|
| **Engine** | `src/blitzave/`, except `web/` | Small, reviewed steps. Tested. You can explain every line. |
| **UI** | `src/blitzave/web/` | Moves faster, but may only talk to `/api/*` over HTTP. It never imports engine code and never does money math. It shows the API's `*_display` strings. |

The UI sits inside the package so it ships with the engine.

Never add CORS middleware. The server has no auth, so permissive CORS would let
any website the user visits read their financial data. Same-origin serving is
why the UI lives inside the engine.

## Money and data rules

These are non-negotiable, and review enforces them:

- **Money is integer cents** (`amount_cents INTEGER` in `STRICT` tables). Never floats.
- **Parse with `api/money.py`.** `parse_amount()` builds cents with exact integer
  arithmetic and fails loudly. Never round silently.
- **Every money field goes out as a pair:** `amount_cents` and `amount_display`.
- **Sign convention:** negative = money left the account, positive = it arrived.
- **Count every dollar once.** Analysis reads the `activity` view, never raw
  `transactions`, so a card payment is never counted as spending.
- **A sync never changes an existing transaction's amount**, and ingestion is
  idempotent: re-syncing never creates duplicates.
- **User corrections always win** over rules.
- **Schema changes are new numbered migrations** in `store/migrations/`. Never
  edit one that has shipped.
- **Every write goes through a Pydantic-validated endpoint.** Bad input gets a
  422; it is never silently "fixed up."

## Development setup

You need [uv](https://docs.astral.sh/uv/). It installs Python 3.12 for you if
needed.

```bash
git clone https://github.com/blitzave/blitzave.git
cd blitzave
uv sync                  # install, including dev tools
uv run blitzave          # http://127.0.0.1:8742 (the API: /openapi.json)
uv run blitzave --demo   # a made-up household on :8791; Ctrl+C deletes it
uv run pytest            # tests
uv run --group ui pytest -q tests_ui --browser webkit --browser chromium  # pages and journeys; see tests_ui/README.md
uv run ruff check .      # lint
```

Point `BLITZAVE_HOME` at a scratch folder to keep development data away from
your real `~/BlitZave`:

```bash
BLITZAVE_HOME=/tmp/bz-dev uv run blitzave
```

A scratch folder still uses your real SimpleFIN connection: the credential lives
in the keychain, not the data folder, so the first start syncs your real
accounts into it. The tests use a fake keychain (`tests/conftest.py`) for that
reason.

**Never commit real financial data.** Fixtures, issues, screenshots and logs
use synthetic or scrubbed data only.

### Working on Goose

`BLITZAVE_DEV=1 uv run blitzave` writes down every model call Goose makes, one
line per question in `~/BlitZave/traces/`: the prompt, the model's raw reply,
the seconds, and what BlitZave made of it. It holds only what the model saw and
said, never a transaction or a figure.

The tests use a scripted model. To see how a real one plans, run the eval:

```bash
uv run python evals/run.py ollama qwen3:8b             # a model on this device, thinking off as in the app
uv run python evals/run.py anthropic claude-haiku-5-5  # uses the key saved in Goose's settings; a few cents
uv run python evals/run.py --report evals/runs/*.jsonl
uv run python evals/run.py --compare BEFORE.jsonl AFTER.jsonl
uv run python evals/run.py --privacy ollama qwen3:8b   # privacy.toml: every byte sent, checked for the household's data
uv run --group eval python evals/privacy_charts.py evals/runs/privacy/*.jsonl --out figures/   # the privacy runs, drawn
uv run --group eval python evals/charts.py evals/runs/*.jsonl --out figures/
uv run --group eval python evals/charts.py --compare BEFORE.jsonl AFTER.jsonl --out figures/
```

If you change Goose's prompts or plan grammar, run the eval before and after,
on the same model and machine. Put both rows of the report in the PR, with what
`--compare` says, and a sentence for every case it lists as broken. The change
also needs an entry in `evals/prompts.toml`; CI fails until it has one. A
question Goose misread is welcome as a new case in `evals/planner.toml`, with
the names changed.

## Pull request checklist

- [ ] The change is small and focused, and the PR says *why*.
- [ ] Engine changes have tests; `uv run pytest` and `uv run ruff check .` pass.
- [ ] Any user-facing copy passes the ally-not-scorekeeper test.
- [ ] No new network calls, telemetry, or remote assets. An optional call must
  be off by default, explained in plain words, and send the minimum.
- [ ] No real financial data anywhere in the diff.
- [ ] A user-facing feature says whether it gets a tour scene, a guide chapter,
  or a homepage block. "Not yet" is an answer.
- [ ] New dependencies are justified in the PR description. Fewer moving parts wins.

## Releasing (maintainers)

The Mac app people download comes from the newest GitHub Release, and releases come
from `pyproject.toml`:

1. Bump `version` in `pyproject.toml` (plain `X.Y.Z`) and run `uv lock`. CI's
   `uv sync --locked` fails without it.
2. In `CHANGELOG.md`, turn "unreleased" into the version and date, and make sure
   it says in plain words what a user will notice. The heading must start with
   `## X.Y.Z`.
3. Merge to `main`. Once CI passes there, `.github/workflows/release.yml`
   builds the Mac app, checks it on a clean Mac, and publishes `vX.Y.Z` with that
   `CHANGELOG.md` section as its notes and `BlitZave.dmg` attached. A version
   with no section is not released; add one and merge again. If the app's build
   fails or is cancelled, nothing is published: re-run the failed jobs.
4. Once `vX.Y.Z` is out, run `uv run python tests/upgrades/make.py X.Y.Z` and
   merge the two files it writes. From then on, every change is tested
   upgrading a database that version wrote (`tests/test_upgrades.py`).

Installed apps update themselves from `latest.json` and `BlitZave.app.tar.gz`, which the
release signs with BlitZave's updater key: the secrets `TAURI_SIGNING_PRIVATE_KEY` and
`TAURI_SIGNING_PRIVATE_KEY_PASSWORD` in the GitHub environment `release`, which only `main`
may use, and its public half in `app/tauri.conf.json`. Only the `sign` job sees them, and it
builds nothing: a build runs every package's own code. Never give them to another job. Keep a
copy of the private key offline: without it, installed apps can never update again.

A merge that doesn't change the version releases nothing. Don't publish
releases by hand: the tag has to match `pyproject.toml`.

## Contributor License Agreement

Before we can merge your first pull request, we ask you to sign our
[Contributor License Agreement](CLA.md). It's a one-time, one-click step. You
keep the copyright to your work. The CLA lets the project accept your
contribution and keep options open as BlitZave grows, while the core stays
free and open source under Apache-2.0.

## Code of conduct

Everyone participating in BlitZave is expected to follow our
[Code of Conduct](CODE_OF_CONDUCT.md). In short: be kind, assume good faith,
and remember that money is personal.
