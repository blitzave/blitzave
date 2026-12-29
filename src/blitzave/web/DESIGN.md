# BlitZave web — design system

Read this before writing CSS or a page: almost everything you need already exists in
`css/tokens.css`, `css/base.css`, `js/ui.js` and `js/sheet.js`. Product rules live in
`CLAUDE.md`; this file is how to build the screen. The look comes from the design canvas's
"Premium pass" (2026-12-24), which wins where this file and it disagree.

## Look and feel

"Clarity blue, in motion." A cool blue page with white cards that sit on it, **Manrope**
everywhere, and ONE blue accent that means action and nothing else. A sidebar on the
left, flush with the window's edges, a large title that shrinks into a bar as the page scrolls,
and Goose in the bottom right corner. On a phone the sidebar becomes tabs. Light and dark are the
same design: every color is a token with both values, and `js/theme.js` sets `data-theme` on
`<html>` before the first paint. It opens in Light; Settings also has Dark, and like the device.

**Three rules of motion**

1. **Motion answers a touch.** Nothing moves on load, and nothing moves by itself. `.is-still`
   holds everything until the first touch.
2. **Move with `transform`/`translate`/`scale` and `opacity`.** Blur only on the two floating
   bars, the title's and a phone's tabs: a blurred page took more memory than the rest of it
   together (2026-12-16).
3. **Arrive on a spring, leave fast.** `--snappy`, `--smooth` or `--bouncy` in; 160ms
   (`--t-exit`) out. With reduced motion on, things change without traveling (`css/sizes.css`).

**Rules every screen holds to**

- **Color is never a verdict.** Green is confirmed or on track, amber a neutral heads-up, red a
  real failure or a delete. Never the color of a number the user didn't like. That's the Prime
  Directive, not a style note.
- **One answer leads.** Home at rest is the ring and one sentence; the rest is behind "Show the
  details". The ring and the card faces on Accounts are the two decorative surfaces.
- **Edit in place.** A row opens to show more (a fold), a question is asked where its button was
  (`askIn`), and a form comes up in a sheet over the page. There are no browser dialogs.
- **What just happened is said once,** in the pill at the top (`say`), with Undo when it can be
  undone.
- Icons are inline SVG from `PATHS` in `ui.js`, never a text glyph, an icon font or a remote
  file. The font is vendored in `/fonts/` (SIL OFL). Never link a CDN: it has to work offline.

## Tokens (`css/tokens.css`)

Never write a hex value in a page's CSS: it would be wrong in the other theme.

| Group | Tokens |
|---|---|
| Surfaces | `--page`, `--side`, `--card`, `--well` (inputs, tiles), `--lift` (pressed, chosen), `--line`, `--line-strong` |
| Text | `--ink` (headings, figures), `--ink-2` (body), `--ink-3` (quiet notes) |
| Action | `--accent`, `--accent-hover`, `--accent-ink` (on it), `--accent-text` (links), `--accent-soft` |
| Progress | `--progress` for bars, `--from` and `--to` along the ring, `--ahead` for what's still to come |
| Status | `--good`, `--warn`, `--bad`, each with a `-soft` |
| Depth | `--e1` (cards), `--e2` (lifted), `--e3` (menus, sheets), `--float`, `--glass`, `--scrim` |
| Radii | `--r-panel`, `--r-card`, `--r-inner`, `--r-control`, `--r-tile`, `--r-pill` |
| Springs | `--press`, `--snappy`, `--smooth`, `--bouncy`, each with its `--t-…` |
| Goose | `--goose`, `--goose-line`, `--goose-shade`, `--goose-eye`, `--beak`, `--beak-shade`: the drawing, and nothing else |
| Charts | `--chart-1` to `--chart-5` and `--chart-rest` for a stack, `--pace-3` to `--pace-60` for averages, `--hatch` for textures. Shades of the brand's blue and teal only: told apart by dark beside light, texture and dash, never by a new hue. They say which, never good or bad. Lines between months are curves that never pass a real figure |
| `--top` | The room above a page |

The `--text-*`, `--weight-*` and `--space-*` scales are for older parts. New work sets its sizes
beside its layout, as the pages do.

## Shared parts

- **`css/base.css`:** `.btn` with `.btn-main` (one per view), `.btn-soft`, `.btn-well`,
  `.btn-quiet`, `.btn-danger` and `.btn-small`; `.round`; `.card`, `.tile`, `.chip`, `.meter`,
  `.orb`; `.fold`; `.seg`; `.switch`; `.menu`; `.field` with `.input` or `.select`; `.badge`;
  `.empty-state`; `.skeleton` (still, no shimmer); `.sheet` and `.sheet-foot` (its left button
  is `.aside`); `.pill`. A target is at least 44px tall (36px for `.btn-small`).
- **`js/ui.js`:** `esc`, `icon`, `tile`, `fig` (small cents), `roll`/`setRoll` (digits that
  slide), `orb`, `meter`, `segments`, `setFold`, `flip` (things that travel when the page
  changes: give them the same `data-flip`), `say`, `askIn`, `trouble`, dates, `calmName`.
- **`js/sheet.js`:** `openSheet({ title, render(body), onClose })` and `closeSheet()`.
- **`window.__bz.reconnect({ linked })`** (`js/components/reconnect.js`): the sheet for a new SimpleFIN
  link. After a sync someone asked for, `main.js` sends `bz-bank` with `detail.problem`, and Home and
  Settings catch up.

Class names are shared by every stylesheet, so look for a name before you use it.

## Goose

Goose waits in the bottom right corner of every page but setup, small. Click it, or press ⌘K, and
it runs a bar open across the foot of the page; Esc or a click outside sends it home.
`js/components/goose-bar.js` is the bar and the answers, `goose.js` draws the goose and moves it,
and `css/goose.css` says where each of them stands. What keeps it an ally:

- **You start it, always.** It looks up when the pointer comes near, ruffles its feathers and takes
  hold when you reach it, and lets go when you pull away. Left alone it's a still picture: no idle
  loop, no badge, no speech bubble. It sways only over a question you asked, while the bar is open.
- **One nod for every answer.** It never reacts to a figure. A goose that winces at a number is a
  scorekeeper.
- **It keeps off the amounts.** They end 64px from the window's edge and the goose starts at 60, so
  check both if you change either. (On a phone there's no such margin, and it floats over the list.)
- **It never takes a click that isn't meant for it.** The drawing can reach out of its nest, but
  only the nest and its label are the button.

## Pages

Every module in `js/pages/` exports `render(root, params)`. `root` is new on every visit, so a
request that comes back after the user has left paints into an element that's gone. Get data
through `js/api.js`; never call `fetch()`.

Every list of transactions is `mountTransactions(root, { account, filters })` in
`js/components/transactions-list.js`. It fetches a calendar month at a time. On
Transactions, newest first, the next earlier month (`earlier_on` from the API) is added as you near
the end, and the month at the top, pinned over the title bar, follows the one you're reading. An account's page
passes `account`; links pass `filters`.

**Routes** (`js/router.js`): `#/onboarding`, `#/home`, `#/savings`, `#/savings/new`,
`#/savings/:id`, `#/accounts`, `#/accounts/:id`, `#/transactions`, `#/categories`,
`#/recurring`, `#/settings`. Goals and milestones open in a sheet over Savings, and each sheet
has an address of its own (listed at the top of `js/pages/goal-form.js`), so a link to it works.

**Query params** join `params`: `#/transactions?category=ID&month=YYYY-MM` (also `tag=ID`,
`account=ID`), `#/categories?view=totals&period=month` (or `3-months`, `year`), `#/categories?view=tags`,
`#/savings?new=goal`, `#/savings?goal=ID`.

**Setup** ends by setting `localStorage["bz.onboarded"] = "1"` and calling
`window.__bz.refreshShell()`. Without the first, the next reload starts setup again.

**Money on screen** is always a `*_display` string from the engine. Raw cents may set a shape (a
bar's length), never something read as a number. If a figure isn't in an answer, leave it out:
don't add it up here.

**Account names on screen:** always through `js/components/account-name.js`. The
name the user gave the account leads (`accountName`). The bank and SimpleFIN's own
name stay beside it, quietly (`accountSource`), because they say which account it
really is. Show last four digits only when SimpleFIN's name has them. Never fill in
a goal's name from an account's: goal names go to a remote model with a Goose
question, and account names never do.

**A milestone's bar** is made of its accounts: steps of one color (`--progress`, or
`--good` once it's funded), in the order they're listed, with a 2px gap and a
matching dot on each row, so color never carries it alone. An account's own bar
always means one thing: how far it is toward the aim beside it. No aim, no bar.

## Voice — five lines

BlitZave is an ally, never a scorekeeper.

1. Report behavior, never judge it: "Dining ran higher this month," not "You
   overspent on dining again."
2. A bad month gets absorbed, not punished — point at the longer trend and one
   next move, not the miss.
3. Calm, neutral-to-warm, plain sentence case. No streaks, no grades, no guilt.
4. Red (`--bad`) means a real failure — a request that errored, a sync that
   couldn't complete. It is never the color of a number the user didn't like.
5. If a string of copy reads like a parent or a scoreboard, rewrite it as
   something a good friend who's good with money would actually say.
