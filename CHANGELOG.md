# Changelog

What changed in each BlitZave version, in plain words. Newest first.

From 0.4.1, BlitZave updates itself. To move from an older version, quit it,
[download the new one](https://github.com/blitzave/blitzave/releases/latest/download/BlitZave.dmg)
and drag it over the old one. Your data stays.

## 0.4.1 (2026-12-29)

**From 0.4.0, install this one by hand:** quit BlitZave, download `BlitZave.dmg` below, and
drag it over the old one. Your data stays. macOS stops it once more, so choose **Open
Anyway** again. After this, BlitZave updates itself.

### New

- **BlitZave keeps itself up to date.** Once a day it asks GitHub for a newer version,
  downloads it quietly, and puts it in when you quit. To have it sooner, choose **Restart
  now** in Settings, or **Restart to Update** in the BlitZave menu. It sends nothing about
  you or your money, takes only versions signed with BlitZave's own key, and Settings turns
  it off.
- **Reconnect to SimpleFIN from the app.** If the link is gone, Home says so in one line,
  with **Reconnect** beside it: get a new setup token, paste it, and BlitZave syncs. Your
  history, categories and goals stay as they are. Settings has it too, for when you want a
  new link. If SimpleFIN is waiting on a payment, the line says that instead and takes you there.
- **BlitZave opens in light mode,** whatever your Mac is set to. Dark, and following your
  Mac, are in Settings, under Appearance. If you had it following your Mac, choose **Like
  this device** once more.
- **The download opens a proper install window:** drag BlitZave onto Applications, with the
  steps for the first time you open it.
- **Categories has a Tags view.** What each tag adds up to over its own dates, such as a
  whole trip. Open one to see which categories it went to, and its months. In Totals, a
  category now lists the tags inside it. The Demo household has two tags to try it on.
- **Categories and tags have a chart of their months.** Open one in Totals or Tags. A
  category shows its budget as a dotted line, and its average month over the last 3 months,
  6 months, year or 5 years, each of which you can turn on and off. A tag can also be
  split into the categories it went to. A longer average turns on once your history
  goes back that far. Under it, each month is a box that opens its transactions.
- **Transactions keep going.** Scroll past the first of the month and the month before
  follows on. The month at the top stays in view and changes as you scroll. Search and
  filters run on into earlier months too.
- **Send feedback, or contact the developer,** from the menu under **This device** or from
  Settings. Both open a short form on the website, in your browser. The app sends nothing itself.

### Safer

- **Other programs can't load themselves into BlitZave.** macOS now keeps them out of the
  running app, and so away from the SimpleFIN link and Goose key it keeps in your keychain.
- **The developer pages at `/docs` are gone.** They ran a script from another site.

### Fixed

- A link that went missing no longer opens setup, as if you had never connected.

## 0.4.0 (2026-12-28)

### New

- **BlitZave is a Mac app.** Download `BlitZave.dmg` below and drag it to Applications
  (macOS 13 or later, Apple silicon). It opens on a made-up household, so you can look
  around before you connect a bank. macOS stops it the first time, because BlitZave isn't
  in Apple's paid developer program yet: choose **Done**, then **System Settings**,
  **Privacy & Security**, **Open Anyway**. It doesn't update itself: download the new
  version and drag it over the old one, and your data stays.
- **Settings has a Your data card:** restore a safety copy, or delete all your data, in
  two steps, with Export first.
- **A new look, light and dark.** Every page is redrawn, with quieter cards
  and larger titles. BlitZave follows your device's light or dark, or
  you choose in Settings. Things move when you touch them and never by themselves, and
  hold still if your device asks for less motion.
- **Change things where they are.** A transaction opens in its row to file, split, tag or
  link it. A budget goes up or down in its row. Goals change places by dragging, or with
  the arrow keys. Forms come up over the page you're on, and many changes offer Undo.
- **Home shows where your money stands.** The ring and its one sentence still lead.
  **Show the details** adds what's in checking and savings, what's set aside for goals,
  what's on your cards and what went out this month; then this month's budgets, your
  goals, and the next few charges coming up. Each line opens its page. Nothing turns red,
  and nothing is a score.
- **Setup takes you to your token.** "Get a setup token from SimpleFIN" opens the page that
  makes one, in your browser, and setup waits where it was.
- **Collapse the sidebar** to a strip of icons, for more room. It stays that way until you
  expand it.
- **The BlitZave mark leads back to today,** from any page: Home, on its one answer.
- **Goose waits in the corner, and it's a goose.** It's small until you want it, at the
  bottom right of every page. Click it or press ⌘K and it runs a bar open across the page:
  type a question or pick a suggestion. The answer opens over the page; Esc or a click
  outside sends Goose home. It looks up when you come near, and it may take hold of your
  pointer. Left alone, it keeps still.
- **A Recurring page,** after Categories: the charges that come back on their own, like a
  subscription, a coffee plan or a weekly delivery, with how often and how much. It's
  anything from the same merchant at an even rhythm and a steady amount, so weekly
  groceries don't count. If the price moved, a quiet line says so. Charges that stopped
  sit below. Tap a charge to see each time it came. There's no badge and no nudge: it's
  there when you look.
- **Accounts asks about a new account's job.** BlitZave guesses checking, savings or credit
  card from the bank's name, and the guess can be wrong. Each new account now sits under
  "Not sorted yet" with a question, "Looks like checking. Is that right?" Say "That's
  right," or change it in the account's menu, and it moves to its group.
- **Accounts names what it left out.** BlitZave tracks checking, savings and credit card
  accounts, so a Roth IRA or a mortgage isn't brought in; the Accounts page now says which
  ones. Names are matched as whole words, so "Admiral Checking" and "Miranda's Savings"
  no longer go missing. A credit union's Share Draft starts as checking, and Money Market
  and Share accounts as savings. It's a guess: change it in the account's menu.
- **Pending transactions show up,** marked **Pending** in Transactions. Give one a
  category and tags right away: they stay with it when it posts. Until then it isn't in
  any total, because the amount can still change. If the bank drops it, like a canceled
  order, it goes from BlitZave at the next sync.
- **Home's ring shows the month day by day.** Each day so far has a bar, longer when more
  went out, and the days to come are faint marks. The color only says where in the month
  a day falls. A big day, like rent, stops at full height. Point at a bar for its
  day and amount.
- **Categories has a Totals view:** what each goal, category and tag adds up to, goals
  first, over this month, the last 3 months or this year. Open a row to see its months,
  and a month to see its transactions. A tag adds up over its own dates, so a trip isn't
  cut in two by the end of a month.
- **Ask Goose for more.** "Over $100", "between $20 and $50", "groceries and dining",
  "everything except rent", "what money came in last month?". The card shows how Goose
  read it, as before.
- **Goose's lists say which account or card** each transaction was on.

### Changed

- **A sync never deletes an account's history.** Until now, an account SimpleFIN
  stopped returning was removed at the next sync, with its transactions and balances.
  Now it stays, with everything it had, and Home says it hasn't updated. Only
  **Remove account** on its page removes it, after BlitZave saves a safety copy; an
  account that holds a goal can't be removed until its goals move. Reconnecting a bank
  gives its accounts new ids: an account with the same type and last four now carries on
  under the new id, with its name, goals, categories and history, and the days SimpleFIN
  sends again are counted once.
- **No stray copies of your money data.** BlitZave's window is now told never to store
  any, and SQLite keeps its scratch work in memory instead of the system's temp folder.
- **Home opens right away.** The bank catches up behind it: the Sync button spins while
  it works, and the page refreshes itself when it's done.
- **The soft blue and teal glow behind every page is gone.** It took more memory than the
  rest of a page put together.

### Fixed

- **"Was that the PS5?" can be answered when the amount is only close,** like $299.99
  for a $300 goal, or a price with tax. BlitZave asked about those but refused both
  answers, so the question never went away.
- **A library BlitZave uses, opentelemetry-api, is updated** to 1.45.2, which fixes
  a known vulnerability (CVE-2026-126360). It comes in with FastAPI.
- **Leaving a page while it was still loading** could put that page over the one you went
  to. Now you stay where you went.
- **Transactions show the day you bought something,** as your card's app does,
  not the day the bank posted it, which is often a day or two later. A purchase
  on the 30th that posts on the 2nd now counts in the month you made it. The
  posted day is kept too, and the balance check still goes by it. Fidelity and
  Bread rows showed a day early west of Eastern time; they're on the right day
  now.
- **Syncing one month gets all of it.** A Fidelity or Bread transaction on the 1st
  could be left out west of Eastern time.

## 0.3.0 (2026-12-11)

### New

- **Milestones: one big target, spread across accounts.** An emergency fund of
  $30,000, with goal accounts at two banks both counting toward it. A milestone has
  its own page: one bar made of its accounts, then each account's balance, its
  part of what's saved, and how far it is toward the aim you gave it. Aims are
  optional and only help you balance the accounts; the milestone's target is
  what counts. This update changes how your database is laid out, so BlitZave
  saves a safety copy in `~/BlitZave/backups/` first.
- **Your names for your accounts.** Rename an account from its card's menu or
  its page. Your name leads on every page. On Accounts and Savings, the bank and
  SimpleFIN's name ("Chase (1234)") stay beside it, so you always know which
  account it is. Clear your name to go back to SimpleFIN's. A sync never
  changes it.
- **Does it add up?** Each account's page now says, under its balance, whether
  the transactions BlitZave has add up to what your bank reports ("Savings
  matches what the bank reports."). When they don't, one calm line says by how
  much: "Savings is $42.10 off from what the bank reports; some transactions
  may not have come through yet." A transaction that comes through late closes
  the gap at the next sync. The check starts with your first sync on this
  version, counts every cent, and never shows on Home.
- **When a bank goes quiet, BlitZave says so.** If SimpleFIN couldn't refresh one
  of your banks, or left out an account BlitZave didn't remove, Home and that
  account's card and page say it in one line: "Chase hasn't updated since
  Tuesday. Reconnecting it at SimpleFIN usually fixes this." The next sync that
  brings it in clears the line. A note from SimpleFIN that names no bank shows
  on Home in SimpleFIN's own words, with web addresses taken out. Demo never
  shows one.
- **"Synced 2h ago" is BlitZave's own count now**, not your browser's, so it
  includes the sync BlitZave runs as it starts. Home says "Everything's synced
  and up to date" only when the last sync finished today and every account
  came back.

### Fixed

- **Reconnecting a bank no longer keeps BlitZave from opening.** Reconnecting a
  bank at SimpleFIN gives its accounts new ids, and the old accounts clashed with
  the new ones and stopped BlitZave as it started. Now an account SimpleFIN no
  longer returns is removed at the next sync, with its transactions and
  balances, after a safety copy in `~/BlitZave/backups/`. Nothing is removed
  when SimpleFIN reports an error or returns no accounts. An account that holds
  a goal stays; once it doesn't, **Remove account** on its page removes it. A
  new account arrives with its history, and if the sync at startup fails,
  BlitZave opens anyway.
- **A split adds up to the cent.** Splitting $10.01 in half used to count $5.01
  in each category, $10.02 in all. Each part is now kept in whole cents and the
  parts always add up to the purchase: the bigger shares are rounded first and
  the smallest takes what's left, so $10.01 in half is $5.01 and $5.00, and $100
  split one to two is $33.33 and $66.67. This update changes how your database
  is laid out, so BlitZave saves a safety copy in `~/BlitZave/backups/` first;
  the splits you already have are worked out the same way. An export from an
  older version won't load into this one.
- **Dates a goal can't have.** A goal with only pennies coming in could keep
  Savings and Home from loading, because its date was thousands of years away.
  Now nothing more than 50 years off gets a date: the goal says what's going in
  instead. And after three quiet months, a goal's pace line said "$0.00 a
  month" beside a date; it now gives the pace that date comes from.

### Good to know

- Syncing a single month again no longer records your balance. That answer has
  today's balance but only that month's transactions, so the check would see a
  gap that isn't there. The next sync records it.

## 0.2.1 (2026-11-26)

### New

- **Ask Goose about your money.** Press **Ask Goose about your money** on Home
  and ask in your own words: "what did I spend on dining since August?", "tag
  the Portland charges as PNW trip", "how is groceries trending?". Goose shows
  the rows, sums a category or a tag by month, or proposes a change you can
  look over first. Nothing changes until you press **Apply**, and **Undo**
  takes it back. Goose runs on a model on your laptop through Ollama, or on
  Claude if you choose it and add a key.
- **What Goose sends, and what it never does.** A model gets your question,
  your category and tag names, and your accounts as aliases like `A1
  (checking)`. It never gets a transaction, an amount, a balance, a merchant,
  a bank or an account number. BlitZave plans with the model and works out
  every figure itself. Before you save a model that isn't on your laptop,
  BlitZave lists what each question would send, and nothing goes until you
  agree. A test on every change records each request Goose makes and fails if
  any of your data is in it.
- **Try it before you connect anything.** `blitzave --demo` opens BlitZave on a
  made-up household at 127.0.0.1:8791: a few months of spending, budgets, goals,
  and Goose to ask about it. One line runs it without installing:
  `uvx --from git+https://github.com/blitzave/blitzave blitzave --demo`. Nothing
  is kept: `Ctrl+C` deletes it all, and it never touches your real data, your
  keychain or your bank. It runs beside a real BlitZave, on its own port.
- **Demo and Live, side by side.** Until you connect a bank, plain `blitzave`
  opens on Demo, the same made-up household, with one calm line at the top
  saying so. It starts over every time you open it, so try anything. Choose
  **connect your bank**, paste your SimpleFIN token, and Live, your own money,
  opens with no restart. Bringing in an export from another laptop works the
  same way. Demo is never deleted: it stays one switch away. If you already
  use BlitZave, it opens on your money as before.
- **Runs where there's no keychain.** On a Linux server or WSL, where no
  keychain answers, BlitZave keeps your bank link and any API key in
  `~/BlitZave/credentials.json`, readable by you alone. It's never exported or
  backed up. Where a keychain answers, nothing changes.
- **Settings.** A row above the sidebar's footer shows which one you're in and
  opens Settings: the Demo | Live switch, and Goose's model in one place. Pick
  a provider, then a model from a list (what your Ollama has, or Claude's
  models), or type another. An API key locks once saved; **Reset** opens it
  again. Goose's drawer sends you here to choose.

### Good to know

- Sync is greyed out in Demo: it has no bank. Live still syncs when you open
  BlitZave.
- Goose's model is set once for both. It moves out of the database into
  `~/BlitZave/settings.json` the first time you start this version.
- In `blitzave --demo`, a Claude API key you give Goose is kept in memory and
  forgotten when you stop it. Goose's settings say so.
- **The guide is one click away.** A **Guide** link at the bottom of the
  sidebar opens it in a new tab. Nothing goes online until you click it.
- **Safer on your own laptop.** No other website you visit can read or change
  your BlitZave data, or show BlitZave inside its own page. Open BlitZave at
  `127.0.0.1` or `localhost`: any other address is turned away. A setup token
  only ever connects over https, and an error from it no longer repeats what
  the server said. New files BlitZave makes are readable by you alone.
- **Importing an export no longer brings Goose's model settings along.** Choose
  your model again after you move to a new laptop. Your Claude API key only
  ever goes to Anthropic.
- **For contributors: a way to see how well Goose plans.** `evals/run.py` asks
  a real model (Ollama or Claude) a set of made-up questions and scores each
  plan; `--report` and `--compare` line runs up, and `evals/charts.py` draws
  them. `BLITZAVE_DEV=1` keeps a trace of each Goose question in
  `~/BlitZave/traces/`. Both are off for everyone else: nothing is written and
  nothing ships. Ollama models that think, like qwen3, are now asked not to,
  so Goose answers faster.

## 0.1.3 (2026-11-08)

### New

- **Home: the one thing worth knowing today.** BlitZave now opens on a calm ring
  that shows how far through the month you are, with one sentence inside it:
  savings went first, a goal is a quarter, halfway or three-quarters of the
  way there, almost there or done, a heavier start (that happens), or nothing
  that needs you. A goal's milestones get a small star. Below it are what you've spent so far,
  what you've set aside, and your goals underway.
- **When each goal gets there.** Every goal on Savings shows when it arrives at
  your recent pace, as a range of months, and what a month would take to make
  its date.
- **Savings goals with a home.** Mark the savings accounts you save toward goals
  in as **Goal account**, then add goals on the new **Savings** page. A critical
  goal, like an emergency fund, has an account to itself, and all of that
  account's money counts toward it, even past the goal. Regular goals, like a trip or a new phone, share an
  account: its money fills them from the top, in the order you choose. Moving a
  goal up moves the money with it, right away.
- **Every goal shows where it stands.** Not started, Saving, or Funded, with how
  much is there and how much is still to go. When you buy it, mark it as bought:
  it moves to "Completed this year" and its account is free for what's next.
- **Export your data, and bring it to a new laptop.** "Export your data" at the
  bottom of the sidebar saves everything in one file, without your bank login.
  On a fresh install, "Bring in your export" on the first screen puts it all
  back.
- **Budgets that repeat every few months.** A budget can cover every 1, 2, 3,
  4, 6 or 12 months, following the calendar (every 3 months is Jan–Mar,
  Apr–Jun, …). Each round starts fresh, and Categories shows what each one
  closed at this year: "Jan–Mar +$80.00".
- **One-time or recurring amounts.** A goal can be an amount by a date ("$500 by
  December 20") or an amount every 1, 2, 3, 4, 6 or 12 months. A one-time goal
  can also have no date at all, like an emergency fund you always want full.
- **"Was that the PS5?"** When money leaves a goal account and the amount is
  close to a funded goal's (within 10%, so tax or a sale still counts), Savings
  asks once whether that was the goal. Yes marks it as bought.

### Changed

- **Goals come first on Categories,** then expenses, with a link to Savings.
- **Onboarding ends with an optional first goal.**
- **Accounts are grouped by what they do:** checking, savings, goal accounts,
  then cards. Each account's menu says what each job means. An account that
  holds goals keeps its job until its goals move, and the menu says so.
- This update changes how your database is laid out, so BlitZave saves a safety
  copy in `~/BlitZave/backups/` first. Budgets you already set carry over as
  monthly amounts.

## 0.1.2 (2026-11-07)

### New

- **Card payments, transfers and refunds link themselves.** Each sync looks for
  the other side of every new transaction. A card payment and the matching
  payment received, a transfer between your own accounts, or a refund that
  exactly cancels a charge are linked when the match is clear, so they stop
  counting as spending. Anything that is unclear is left alone for you.
- **See what a linked transaction is linked to.** Open a linked row to see its
  other side (date, account, description, amount) and whether the sync or you
  linked it.
- **The "new version is ready" line says what changed.** It now links to that
  version's release notes, so you can read what's new before you update.
- **A safety copy before every update that changes your data.** If an update
  needs to change how your database is laid out, BlitZave first saves a copy in
  `~/BlitZave/backups/` (the last three are kept). If the copy fails, nothing
  is changed.

### Changed

- **Refunds and credits now live with transfers.** Adjustments shows one list,
  and each pair is named Transfer, Refund or Credit. Refunds you linked by hand
  carry over. A partial refund link (a credit smaller than its charge) is not
  supported for now and is dropped; no total changes, because both rows were
  already counted. Linked rows don't take a category.
- **Unlinking sticks.** A pair you unlink is never linked automatically again.
- **Links are made within 2 days.** The two sides of a pair must post at most 2
  days apart. A pair that posts later (a Friday card payment that lands the
  following Tuesday) is left for you to link by hand under **Find its other
  side**. This is a deliberate trade: a wrong link hides real spending, a missed
  one only waits for you.
- **Same-amount links only on credit cards.** In checking and savings, two rows
  of equal and opposite size (cash out, then a deposit of the same amount) are
  no longer assumed to belong together. A card credit that names no merchant
  still links to its charge.
- The app can no longer change your database's layout while running. Only an
  update can.
- The browser tab no longer shows an icon, just the name.

### Good to know

- The first start after updating runs a one-time database change (after the
  safety copy above).
- If you sync an old month on its own, a pair near the edge of that month can
  be linked without seeing a look-alike from the month before. Syncing months
  oldest first avoids it. It is a known limit of the small window; fixing it
  properly is on the to-do list.
- For anyone scripting against the local API: `/api/refunds` and
  `/api/transactions/{id}/refund-candidates` are gone. Use `/api/transfers`
  (`?kind=transfer|refund|credit`). `group_refunds` on the transactions list is
  now `group_pairs`.

## 0.1.1 (2026-10-31)

### Fixed

- The daily update check failed quietly in 0.1.0, because the project moved to a
  new address just before that release. It now asks the right place, so the
  "new version" line can appear.

## 0.1.0 (2026-10-31)

The first release.

- **Connect your bank, read-only.** Bring your own SimpleFIN account and paste its
  setup token once. The token is kept in your operating system's keychain, never
  in the database or logs.
- **Sync when you open it.** BlitZave syncs on every start, so the latest is
  waiting. **Sync now** pulls more any time, and a month older than your first
  sync can be pulled on its own. The first sync reaches back 90 days.
- **Accounts.** Checking, savings and credit cards. BlitZave guesses each
  account's type; your correction survives every later sync. Investment and loan
  accounts are skipped for now.
- **Transactions.** A month-by-month ledger with search, sorting, filters and
  paging. The bank's own record is never editable.
- **Categories.** Make your own, split a transaction between several, add tags,
  and choose *All transactions like this* to teach BlitZave a merchant, now and
  in every future sync.
- **Monthly budgets.** Set a budget per category and see your pace through the
  month, net of credits, with no alarms.
- **Link adjustments by hand.** For a card payment, a transfer between your own
  accounts, or a refund, choose **Find its other side**. Review everything
  linked under **Adjustments** and unlink any of it.
- **Yours and local.** Your data is one file in `~/BlitZave/`. The server listens
  only on your own machine (127.0.0.1).
- **Install from GitHub** with `uv tool install git+https://github.com/blitzave/blitzave`;
  the app opens in your browser.
- **An update check, off until you say yes.** At most once a day it asks GitHub
  for the latest release and sends nothing else. When a newer version exists it
  shows one calm line with the upgrade command.
