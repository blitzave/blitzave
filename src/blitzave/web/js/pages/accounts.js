// BlitZave — accounts overview page (#/accounts, also the default landing
// page). Calm home: accounts grouped by the job they do (checking, savings,
// goal accounts) and then cards, each a grid of account cards. No net-worth
// math here; there is no total endpoint, so we never invent one.
//
// Every asset account does one job, and the menu says what each job means.
// A goal account that holds goals is locked to its job until they move: the
// menu shows why before anyone tries, and the engine's 409 is only the
// backstop.
//
// The same menu renames an account. Your name leads everywhere; SimpleFIN's
// stays under it, since it says which account this is (account-name.js).
//
// This is the signature screen of the whole app: liability (credit card)
// accounts render as Apple-Wallet-style dark cards; asset accounts stay
// plain white cards with the same bold-ink balance treatment. The contrast
// between the two faces is the point — see accounts.css.
//
// Owned by the accounts agent.

// Versioned import: a tab left open across an update still holds the old
// api.js, which lacks the goal, export and skipped-accounts calls (LESSONS.md 13).
import * as api from "../api.js?v=skipped";
import {
  accountLabel,
  accountName,
  accountSource,
  bankName,
  nameToSend,
  simplefinName,
} from "../components/account-name.js";
import { navigate } from "../router.js";

const ASSET_LABELS = { checking: "Checking", savings: "Savings", targeted: "Goal account" };
const LIABILITY_LABELS = { credit_card: "Credit card", loan: "Loan" };

// What each asset job means, shown where the job is chosen.
const ASSET_JOBS = [
  { value: "checking", body: "Pay comes in. Everyday spending and card payments go out." },
  { value: "savings", body: "A short buffer. Rent and groceries wait here until they're due." },
  { value: "targeted", body: "Goals live here. Money for something months or years away." },
];

// Goal accounts' goals, by account id, and each milestone's name, by its id,
// from GET /api/goals. Filled on each render; empty if that call fails (the
// page still works without it).
let goalsByAccount = new Map();
let milestoneNames = new Map();

function joinNames(names) {
  if (names.length <= 1) return names.join("");
  return `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}

// Who lives in a goal account, in a few words.
function goalsLine(account) {
  const goals = goalsByAccount.get(account.id) || [];
  if (!goals.length) return "No goals yet";
  const milestone = milestoneNames.get(goals[0].milestone_id);
  if (milestone) return `Part of ${milestone}`;
  if (goals.length === 1 && goals[0].goal_level === "critical") return `${goals[0].name}'s own account`;
  return `Shared by ${joinNames(goals.map((g) => g.name))}`;
}

// Real inline SVG, 16-20px, currentColor, round caps — see DESIGN.md's
// iconography rule. Same dot pattern the categories page uses, for a
// consistent ellipsis across the app.
const ICON_ELLIPSIS = `
  <svg class="account-card-menu-icon" viewBox="0 0 24 24" aria-hidden="true">
    <circle cx="5" cy="12" r="1.8" fill="currentColor" stroke="none" />
    <circle cx="12" cy="12" r="1.8" fill="currentColor" stroke="none" />
    <circle cx="19" cy="12" r="1.8" fill="currentColor" stroke="none" />
  </svg>
`;

function subtypeLabel(account) {
  if (account.account_type === "asset") {
    return ASSET_LABELS[account.asset_type] || "Account";
  }
  return LIABILITY_LABELS[account.liability_type] || "Account";
}

// balance_as_of is a date (sometimes date-only "YYYY-MM-DD"). Parse as UTC
// so a date-only string doesn't shift a day depending on the viewer's
// timezone. This formats a date, never a money figure — that rule only
// covers numbers, not calendar text.
function formatAsOf(dateStr) {
  if (!dateStr) return "";
  const iso = dateStr.length === 10 ? `${dateStr}T00:00:00Z` : dateStr;
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return dateStr;
  return new Intl.DateTimeFormat("en-US", {
    month: "short",
    day: "numeric",
    timeZone: "UTC",
  }).format(parsed);
}

function showToast(message, kind = "default") {
  const stack = document.getElementById("toast-stack");
  if (!stack) return;
  const toast = document.createElement("div");
  toast.className = kind === "danger" ? "toast toast-danger" : "toast";
  toast.textContent = message;
  stack.appendChild(toast);

  requestAnimationFrame(() => toast.classList.add("is-visible"));
  setTimeout(() => {
    toast.classList.remove("is-visible");
    setTimeout(() => toast.remove(), 220);
  }, 3400);
}

// Popovers open across re-renders of this page; track the live set so a
// click anywhere else on the page closes whichever one is open. Reset on
// every render() call since the DOM backing older entries is replaced.
let openPopovers = [];
function closeAllPopovers() {
  openPopovers.forEach((popover) => {
    popover.hidden = true;
  });
}
// Registered once at module load (ES modules are singletons — this file is
// only evaluated once no matter how many times render() runs).
document.addEventListener("click", closeAllPopovers);

// Accounts the last sync left out, as { name, bank_name }. Empty if the call
// fails: the line is a courtesy, and the page works without it.
let skipped = [];

async function leftOut() {
  try {
    return (await api.listSkippedAccounts()).skipped;
  } catch {
    return [];
  }
}

// One calm line naming what BlitZave didn't bring in, or nothing at all.
function skippedLine() {
  if (!skipped.length) return null;
  const line = document.createElement("p");
  line.className = "accounts-left-out";
  const names = skipped.map((a) => (a.bank_name ? `${a.name} at ${a.bank_name}` : a.name));
  line.textContent =
    `Left out: ${joinNames(names)}. BlitZave tracks checking, savings and credit card accounts.`;
  return line;
}

export async function render(root) {
  renderLoading(root);

  let accounts;
  try {
    let goalsView;
    [accounts, goalsView, skipped] = await Promise.all([
      api.listAccounts(),
      api.listGoals().catch(() => null),
      leftOut(),
    ]);
    goalsByAccount = new Map((goalsView ? goalsView.accounts : []).map((home) => [home.id, home.goals]));
    milestoneNames = new Map((goalsView ? goalsView.milestones : []).map((m) => [m.id, m.name]));
  } catch (err) {
    renderError(root, err, () => render(root));
    return;
  }

  if (!accounts.length) {
    renderEmpty(root);
    const line = skippedLine();
    if (line) root.appendChild(line);
    return;
  }

  renderAccounts(root, accounts);
}

function renderLoading(root) {
  root.innerHTML = `
    <div class="accounts-page">
      <header class="accounts-intro">
        <p class="eyebrow">Overview</p>
        <h1 class="accounts-intro-title">Accounts</h1>
        <p class="accounts-intro-lede">Every account you've connected, in one calm place.</p>
      </header>
      <div class="accounts-grid">
        ${[0, 1, 2].map(() => skeletonCardMarkup()).join("")}
      </div>
    </div>
  `;
}

function skeletonCardMarkup() {
  return `
    <div class="card account-card">
      <div class="account-card-head">
        <div class="skeleton skeleton-text" style="width: 40%; height: 0.8em;"></div>
        <div class="skeleton skeleton-text" style="width: 65%; height: 1.1em; margin-top: 10px;"></div>
      </div>
      <div class="account-card-bottom">
        <div class="skeleton" style="width: 60%; height: 2.3em;"></div>
        <div class="skeleton skeleton-text" style="width: 30%; height: 0.7em; margin-top: 8px;"></div>
      </div>
    </div>
  `;
}

function renderError(root, err, retry) {
  root.innerHTML = `
    <div class="empty-state">
      <p class="empty-state-title">Couldn't load your accounts</p>
      <p class="empty-state-body"></p>
      <button class="btn btn-ghost accounts-state-action" type="button" id="accounts-retry">Try again</button>
    </div>
  `;
  root.querySelector(".empty-state-body").textContent =
    (err && err.detail) || "Something went wrong reaching BlitZave.";
  root.querySelector("#accounts-retry").addEventListener("click", retry);
}

function renderEmpty(root) {
  root.innerHTML = `
    <div class="empty-state">
      <p class="empty-state-title">Nothing connected yet</p>
      <p class="empty-state-body">Sync with your bank aggregator to bring your accounts in.</p>
      <button class="btn btn-primary accounts-state-action" type="button" id="accounts-sync">Sync accounts</button>
    </div>
  `;

  const btn = root.querySelector("#accounts-sync");
  btn.addEventListener("click", async () => {
    btn.disabled = true;
    btn.textContent = "Syncing…";
    try {
      const result = await api.sync();
      window.__bz.lastSyncedAt = result.last_synced_at;
      await render(root);
    } catch (err) {
      showToast(
        (err && err.detail) || "Couldn't sync right now. Try again in a moment.",
        "danger"
      );
      btn.disabled = false;
      btn.textContent = "Sync accounts";
    }
  });
}

function renderAccounts(root, accounts) {
  openPopovers = [];

  // New accounts whose job is still a guess lead the page, each with its
  // question; answered, they join their own group.
  const asked = accounts.filter((a) => a.job_guessed);
  accounts = accounts.filter((a) => !a.job_guessed);
  const byJob = (job) => accounts.filter((a) => a.account_type === "asset" && a.asset_type === job);
  const unsorted = accounts.filter(
    (a) => a.account_type === "asset" && !ASSET_LABELS[a.asset_type]
  );
  const liabilities = accounts.filter((a) => a.account_type === "liability");

  root.innerHTML = `
    <div class="accounts-page">
      <header class="accounts-intro">
        <p class="eyebrow">Overview</p>
        <h1 class="accounts-intro-title">Accounts</h1>
        <p class="accounts-intro-lede">Every account you've connected, in one calm place.</p>
      </header>
      <div id="accounts-groups"></div>
    </div>
  `;

  const groupsEl = root.querySelector("#accounts-groups");
  [
    [NOT_SORTED, asked],
    ["Checking", byJob("checking")],
    ["Savings", byJob("savings")],
    ["Goal accounts", byJob("targeted")],
    ["Other accounts", unsorted],
    ["Cards", liabilities],
  ].forEach(([title, group]) => {
    if (!group.length) return;
    groupsEl.appendChild(renderGroup(root, title, group, title === NOT_SORTED));
  });

  const line = skippedLine();
  if (line) root.querySelector(".accounts-page").appendChild(line);
}

const NOT_SORTED = "Not sorted yet";

// What BlitZave guessed, in the words the page already uses.
function guessedJob(account) {
  if (account.account_type === "liability") {
    if (account.liability_type === "credit_card") return "a credit card";
  }
  return subtypeLabel(account).toLowerCase();
}

// The question under a card. "That's right" sends the job it already has,
// which is all an answer is; "Change it" opens the card's own edit menu.
function renderQuestion(root, account, card) {
  const box = document.createElement("div");
  box.className = "account-question";

  const line = document.createElement("p");
  line.className = "account-question-line";
  line.textContent = `Looks like ${guessedJob(account)}. Is that right?`;

  const yes = document.createElement("button");
  yes.type = "button";
  yes.className = "btn btn-ghost account-question-btn";
  yes.textContent = "That's right";
  yes.addEventListener("click", async () => {
    yes.disabled = true;
    try {
      const body = { account_type: account.account_type };
      if (account.account_type === "asset") body.asset_type = account.asset_type;
      else body.liability_type = account.liability_type;
      await api.patchAccount(account.id, body);
      await render(root);
    } catch (err) {
      yes.disabled = false;
      showToast((err && err.detail) || "Couldn't save that. Try again.", "danger");
    }
  });

  const change = document.createElement("button");
  change.type = "button";
  change.className = "btn btn-quiet account-question-btn";
  change.textContent = "Change it";
  change.addEventListener("click", (e) => {
    e.stopPropagation();
    card.querySelector(".account-card-menu-btn").click();
  });

  const buttons = document.createElement("div");
  buttons.className = "account-question-buttons";
  buttons.append(yes, change);
  box.append(line, buttons);
  return box;
}

function renderGroup(root, title, accounts, asking = false) {
  const section = document.createElement("section");
  section.className = "accounts-group";

  const heading = document.createElement("h2");
  heading.className = "accounts-group-title";
  heading.textContent = title;
  section.appendChild(heading);

  const grid = document.createElement("div");
  grid.className = "accounts-grid";
  accounts.forEach((account) => {
    const card = renderCard(root, account);
    if (!asking) {
      grid.appendChild(card);
      return;
    }
    const cell = document.createElement("div");
    cell.className = "account-asked";
    cell.append(card, renderQuestion(root, account, card));
    grid.appendChild(cell);
  });
  section.appendChild(grid);

  return section;
}

function renderCard(root, account) {
  const isWallet = account.account_type === "liability";

  const card = document.createElement("article");
  card.className = isWallet
    ? "card card-interactive account-card account-card--wallet"
    : "card card-interactive account-card";
  card.tabIndex = 0;
  card.setAttribute("role", "button");
  card.setAttribute("aria-label", `Open ${accountLabel(account)}`);

  const head = document.createElement("div");
  head.className = "account-card-head";

  const top = document.createElement("div");
  top.className = "account-card-top";

  const menuWrap = document.createElement("div");
  menuWrap.className = "account-card-menu";

  const menuBtn = document.createElement("button");
  menuBtn.type = "button";
  menuBtn.className = "account-card-menu-btn";
  menuBtn.setAttribute("aria-label", `Options for ${accountName(account)}`);
  menuBtn.innerHTML = ICON_ELLIPSIS;

  const popover = buildEditPopover(root, account);
  openPopovers.push(popover);

  menuBtn.addEventListener("click", (e) => {
    e.stopPropagation();
    const wasHidden = popover.hidden;
    closeAllPopovers();
    popover.hidden = !wasHidden;
    if (wasHidden) {
      const nameInput = popover.querySelector("input");
      nameInput.value = accountName(account); // not what was typed and left
      nameInput.focus();
      nameInput.select();
    }
  });
  popover.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    popover.hidden = true;
    menuBtn.focus();
  });

  menuWrap.appendChild(menuBtn);
  menuWrap.appendChild(popover);

  const name = document.createElement("p");
  name.className = "account-card-name";
  name.textContent = accountName(account);

  // A quiet line under the name; nothing at all when there's nothing to say.
  const addLine = (className, text) => {
    if (!text) return;
    const line = document.createElement("p");
    line.className = className;
    line.textContent = text;
    head.appendChild(line);
  };

  if (isWallet) {
    // Wallet face: issuer small at top-left, ellipsis at top-right, card
    // name below. No badge — the issuer line already tells you what this
    // is; a redundant "Credit card" pill would just be noise on a face
    // that's already doing one thing.
    const issuer = document.createElement("span");
    issuer.className = "account-card-issuer";
    issuer.textContent = bankName(account);

    top.appendChild(issuer);
    top.appendChild(menuWrap);

    head.appendChild(top);
    head.appendChild(name);
    addLine("account-card-institution", simplefinName(account));
  } else {
    // Asset face: name on the left, type badge + menu on the right, then the
    // bank, SimpleFIN's name and the account's goals across the whole card.
    const actions = document.createElement("div");
    actions.className = "account-card-actions";
    const badge = document.createElement("span");
    badge.className = "badge";
    badge.textContent = subtypeLabel(account);
    actions.appendChild(badge);
    actions.appendChild(menuWrap);

    top.appendChild(name);
    top.appendChild(actions);

    head.appendChild(top);
    addLine("account-card-institution", accountSource(account));
    if (account.asset_type === "targeted") addLine("account-card-goals", goalsLine(account));
  }

  const bottom = document.createElement("div");
  bottom.className = "account-card-bottom";

  const balance = document.createElement("p");
  balance.className = "account-card-balance u-tabular";
  balance.textContent = account.balance_display;

  const asOf = document.createElement("p");
  asOf.className = "account-card-asof";
  asOf.textContent = account.balance_as_of ? `as of ${formatAsOf(account.balance_as_of)}` : "";

  bottom.appendChild(balance);
  bottom.appendChild(asOf);
  const syncNote = account.sync_health && account.sync_health.note;
  if (syncNote) {
    const line = document.createElement("p");
    line.className = "account-card-asof account-card-sync";
    line.textContent = syncNote;
    bottom.appendChild(line);
  }

  card.appendChild(head);
  card.appendChild(bottom);

  card.addEventListener("click", () => navigate(`/accounts/${account.id}`));
  card.addEventListener("keydown", (e) => {
    // Only the card's own focus should trigger navigation — not Enter/Space
    // bubbling up from the menu button or popover controls inside it.
    if (e.target !== card) return;
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      navigate(`/accounts/${account.id}`);
    }
  });

  return card;
}

function buildEditPopover(root, account) {
  const popover = document.createElement("div");
  popover.className = "account-edit-popover";
  popover.hidden = true;
  popover.addEventListener("click", (e) => e.stopPropagation());

  // A goal account that holds goals keeps its job until they move or are
  // bought (the engine refuses otherwise). Say so here, before Save.
  const heldGoals = account.asset_type === "targeted" ? goalsByAccount.get(account.id) || [] : [];
  const locked = heldGoals.length > 0;

  // Emptied, the box shows SimpleFIN's name, which is what saving would use.
  const nameField = document.createElement("div");
  nameField.className = "field";
  const nameLabel = document.createElement("label");
  nameLabel.className = "field-label";
  nameLabel.textContent = "Name";
  nameLabel.htmlFor = `account-name-${account.id}`;
  const nameInput = document.createElement("input");
  nameInput.className = "input";
  nameInput.id = nameLabel.htmlFor;
  nameInput.setAttribute("aria-describedby", `${nameInput.id}-hint`);
  nameInput.autocomplete = "off";
  nameInput.maxLength = 80;
  nameInput.value = accountName(account);
  nameInput.placeholder = account.simplefin_name || "";
  const nameHint = document.createElement("span");
  nameHint.className = "account-edit-hint";
  nameHint.id = `${nameInput.id}-hint`;
  nameHint.textContent = `SimpleFIN calls it ${account.simplefin_name}. Leave this empty to use that.`;
  nameField.append(nameLabel, nameInput, nameHint);

  const typeField = document.createElement("div");
  typeField.className = "field";
  const typeLabel = document.createElement("span");
  typeLabel.className = "field-label";
  typeLabel.textContent = "Account type";
  const typeSelect = document.createElement("select");
  typeSelect.className = "select";
  typeSelect.setAttribute("aria-label", "Account type");
  [
    ["asset", "Asset"],
    ["liability", "Liability"],
  ].forEach(([value, label]) => {
    const opt = document.createElement("option");
    opt.value = value;
    opt.textContent = label;
    typeSelect.appendChild(opt);
  });
  typeSelect.value = account.account_type;
  typeSelect.disabled = locked;
  typeField.appendChild(typeLabel);
  typeField.appendChild(typeSelect);

  // Asset: what's this account for? One job, each with a line on what it
  // means. Liability: card or loan, a plain select as before.
  const jobField = document.createElement("fieldset");
  jobField.className = "account-jobs";
  const jobLegend = document.createElement("legend");
  jobLegend.className = "field-label";
  jobLegend.textContent = "What's this account for?";
  jobField.appendChild(jobLegend);
  const jobName = `account-job-${account.id}`;
  let chosenJob = ASSET_LABELS[account.asset_type] ? account.asset_type : "checking";
  const jobCards = ASSET_JOBS.map((job) => {
    const label = document.createElement("label");
    label.className = "account-job";
    const input = document.createElement("input");
    input.type = "radio";
    input.name = jobName;
    input.value = job.value;
    input.checked = job.value === chosenJob;
    input.disabled = locked && job.value !== "targeted";
    const title = document.createElement("span");
    title.className = "account-job-title";
    title.textContent = ASSET_LABELS[job.value];
    const body = document.createElement("span");
    body.className = "account-job-body";
    body.textContent = job.body;
    label.append(input, title, body);
    label.classList.toggle("is-selected", input.checked);
    label.classList.toggle("is-locked", input.disabled);
    input.addEventListener("change", () => {
      chosenJob = input.value;
      jobCards.forEach((card) =>
        card.classList.toggle("is-selected", card.querySelector("input").checked)
      );
    });
    jobField.appendChild(label);
    return label;
  });
  if (locked) {
    const note = document.createElement("p");
    note.className = "account-jobs-locked";
    note.textContent = `${joinNames(heldGoals.map((g) => g.name))} ${
      heldGoals.length === 1 ? "lives" : "live"
    } here. To give this account a different job, move ${
      heldGoals.length === 1 ? "it" : "them"
    } to another goal account first.`;
    jobField.appendChild(note);
  }

  const subtypeField = document.createElement("div");
  subtypeField.className = "field";
  const subtypeFieldLabel = document.createElement("span");
  subtypeFieldLabel.className = "field-label";
  subtypeFieldLabel.textContent = "Subtype";
  const subtypeSelect = document.createElement("select");
  subtypeSelect.className = "select";
  subtypeSelect.setAttribute("aria-label", "Account subtype");
  Object.entries(LIABILITY_LABELS).forEach(([value, label]) => {
    const opt = document.createElement("option");
    opt.value = value;
    opt.textContent = label;
    subtypeSelect.appendChild(opt);
  });
  if (LIABILITY_LABELS[account.liability_type]) subtypeSelect.value = account.liability_type;
  subtypeField.appendChild(subtypeFieldLabel);
  subtypeField.appendChild(subtypeSelect);

  function showFieldsFor(type) {
    jobField.hidden = type !== "asset";
    subtypeField.hidden = type === "asset";
  }
  showFieldsFor(account.account_type);
  typeSelect.addEventListener("change", () => showFieldsFor(typeSelect.value));

  const actionsRow = document.createElement("div");
  actionsRow.className = "account-edit-actions";

  const cancelBtn = document.createElement("button");
  cancelBtn.type = "button";
  cancelBtn.className = "btn btn-quiet";
  cancelBtn.textContent = "Cancel";
  cancelBtn.addEventListener("click", () => {
    popover.hidden = true;
  });

  const saveBtn = document.createElement("button");
  saveBtn.type = "button";
  saveBtn.className = "btn btn-primary";
  saveBtn.textContent = "Save";
  saveBtn.addEventListener("click", async () => {
    // Only what changed: a new name never re-sends the account's type.
    const body = {};
    const newName = nameToSend(account, nameInput.value);
    if (newName !== undefined) body.name = newName;
    const type = typeSelect.value;
    const subtypeKey = type === "asset" ? "asset_type" : "liability_type";
    const subtype = type === "asset" ? chosenJob : subtypeSelect.value;
    if (type !== account.account_type || subtype !== account[subtypeKey]) {
      body.account_type = type;
      body[subtypeKey] = subtype;
    }
    if (!Object.keys(body).length) {
      popover.hidden = true;
      return;
    }

    saveBtn.disabled = true;
    saveBtn.textContent = "Saving…";
    try {
      await api.patchAccount(account.id, body);
      popover.hidden = true;
      await render(root);
    } catch (err) {
      const holdsGoals =
        err && err.status === 409 && String(err.detail || "").includes("holds goals");
      if (holdsGoals) {
        // The backstop: goals moved in since the page loaded.
        showToast(
          "Goals live in this account. Move them to another goal account first, then change its job."
        );
        saveBtn.disabled = false;
        saveBtn.textContent = "Save";
        return;
      }
      const message =
        err && err.status === 409
          ? "That account is already set that way."
          : err && err.status === 422
            ? "That name is a bit long. Try one under 80 characters."
            : (err && err.detail) || "Couldn't save that change. Try again.";
      showToast(message, "danger");
      saveBtn.disabled = false;
      saveBtn.textContent = "Save";
    }
  });

  actionsRow.appendChild(cancelBtn);
  actionsRow.appendChild(saveBtn);
  nameInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") saveBtn.click();
  });

  popover.appendChild(nameField);
  popover.appendChild(typeField);
  popover.appendChild(jobField);
  popover.appendChild(subtypeField);
  popover.appendChild(actionsRow);

  return popover;
}
