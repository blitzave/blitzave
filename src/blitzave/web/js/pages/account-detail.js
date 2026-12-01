// BlitZave — single account page (#/accounts/:id). Header with the
// account's own balance, then the shared transactions table scoped to it.
//
// Owned by the accounts agent.

import * as api from "../api.js";
import { renderTransactionsTable } from "../components/transactions-table.js";

const ASSET_LABELS = { checking: "Checking", savings: "Savings", targeted: "Goal account" };
const LIABILITY_LABELS = { credit_card: "Credit card", loan: "Loan" };

// Real inline SVG, 16-20px, currentColor, round caps — see DESIGN.md's
// iconography rule. Same chevron path the categories page's month-nav
// uses, for a consistent "back" affordance across the app.
const ICON_CHEVRON_LEFT = `
  <svg class="account-detail-back-icon" viewBox="0 0 24 24" aria-hidden="true">
    <path d="M15 5l-7 7 7 7" />
  </svg>
`;

function subtypeLabel(account) {
  if (account.account_type === "asset") {
    return ASSET_LABELS[account.asset_type] || "Account";
  }
  return LIABILITY_LABELS[account.liability_type] || "Account";
}

// Reclassifying a card as an asset makes the API echo the account's own name
// back as its bank name — don't show the same line twice.
function institution(account) {
  const label = account.bank_name || account.issuer_name || "";
  return label === account.name ? "" : label;
}

// See accounts.js for why this parses as UTC — it's date formatting, not
// money formatting, so it's fine to do here rather than in the API.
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

export async function render(root, params) {
  const id = params && params.id ? params.id : "";
  renderLoading(root);

  let accounts;
  try {
    accounts = await api.listAccounts();
  } catch (err) {
    renderError(root, err, () => render(root, params));
    return;
  }

  const account = accounts.find((a) => a.id === id);
  if (!account) {
    renderNotFound(root);
    return;
  }

  renderDetail(root, account);
}

function renderLoading(root) {
  root.innerHTML = `
    <div class="account-detail-page">
      <a class="link account-detail-back" href="#/accounts">${ICON_CHEVRON_LEFT}Accounts</a>
      <div class="skeleton skeleton-text" style="width: 220px; height: 1.4em;"></div>
      <div class="skeleton skeleton-text" style="width: 140px; height: 0.9em; margin-top: 10px;"></div>
      <div class="skeleton" style="width: 200px; height: 2.6em; margin-top: 20px;"></div>
    </div>
  `;
}

function renderError(root, err, retry) {
  root.innerHTML = `
    <div class="empty-state">
      <p class="empty-state-title">Couldn't load this account</p>
      <p class="empty-state-body"></p>
      <button class="btn btn-ghost accounts-state-action" type="button" id="account-detail-retry">Try again</button>
      <a class="link account-detail-back" href="#/accounts">${ICON_CHEVRON_LEFT}Back to accounts</a>
    </div>
  `;
  root.querySelector(".empty-state-body").textContent =
    (err && err.detail) || "Something went wrong reaching BlitZave.";
  root.querySelector("#account-detail-retry").addEventListener("click", retry);
}

function renderNotFound(root) {
  root.innerHTML = `
    <div class="empty-state">
      <p class="empty-state-title">We couldn't find that account</p>
      <p class="empty-state-body">It may have been recategorized or removed. Head back and pick another one.</p>
      <a class="link account-detail-back" href="#/accounts">${ICON_CHEVRON_LEFT}Back to accounts</a>
    </div>
  `;
}

function renderDetail(root, account) {
  root.innerHTML = `
    <div class="account-detail-page">
      <a class="link account-detail-back" href="#/accounts">${ICON_CHEVRON_LEFT}Accounts</a>
      <header class="account-detail-header">
        <div>
          <h1 class="account-detail-name"></h1>
          <p class="account-detail-institution"></p>
        </div>
        <span class="badge account-detail-badge"></span>
      </header>
      <p class="account-detail-sync" id="account-detail-sync" hidden></p>
      <p class="account-detail-balance figure-hero u-tabular"></p>
      <p class="account-detail-asof"></p>
      <p class="account-detail-reconciliation"></p>
      <div class="account-detail-transactions" id="account-detail-transactions"></div>
      <div class="account-detail-remove" id="account-detail-remove"></div>
    </div>
  `;

  root.querySelector(".account-detail-name").textContent =
    account.name || account.display_name;
  root.querySelector(".account-detail-institution").textContent = institution(account);
  root.querySelector(".account-detail-badge").textContent = subtypeLabel(account);
  const health = account.sync_health || {};
  const syncLine = root.querySelector("#account-detail-sync");
  syncLine.textContent = health.note || "";
  syncLine.hidden = !health.note;
  root.querySelector(".account-detail-balance").textContent = account.balance_display;
  root.querySelector(".account-detail-asof").textContent = account.balance_as_of
    ? `as of ${formatAsOf(account.balance_as_of)}`
    : "";
  // The engine's own sentence: does the balance add up? Plain text, no color
  // or icon: a gap is never a failure state (TODOS.md P0.11).
  root.querySelector(".account-detail-reconciliation").textContent =
    account.reconciliation ? account.reconciliation.sentence : "";

  renderTransactionsTable(root.querySelector("#account-detail-transactions"), {
    accountId: account.id,
  });
  // Only an account SimpleFIN no longer returns can be removed here; one it
  // still tracks is removed in SimpleFIN, and the next sync clears it.
  if (account.tracked === false) {
    renderRemove(root.querySelector("#account-detail-remove"), account);
  }
}

// Power underneath: removing is a quiet text button at the very bottom, and
// it asks once, inline, before anything goes.
function renderRemove(el, account, state = "idle", message = "") {
  if (state === "confirm" || state === "removing") {
    el.innerHTML = `
      <p class="account-detail-remove-text">
        Remove this account and all its transactions? A backup copy is saved first.
      </p>
      <span class="account-detail-remove-actions">
        <button type="button" class="btn btn-danger" data-action="remove">Remove account</button>
        <button type="button" class="btn btn-quiet" data-action="cancel">Cancel</button>
      </span>
    `;
    const removeBtn = el.querySelector('[data-action="remove"]');
    removeBtn.disabled = state === "removing";
    removeBtn.addEventListener("click", () => handleRemove(el, account));
    el.querySelector('[data-action="cancel"]').addEventListener("click", () =>
      renderRemove(el, account)
    );
    return;
  }
  el.innerHTML = `
    <p class="account-detail-remove-text">SimpleFIN no longer returns this account.</p>
    <button type="button" class="btn btn-quiet" data-action="ask">Remove account</button>
    <p class="account-detail-remove-note" hidden></p>
  `;
  if (message) {
    const note = el.querySelector(".account-detail-remove-note");
    note.textContent = message;
    note.hidden = false;
  }
  el.querySelector('[data-action="ask"]').addEventListener("click", () =>
    renderRemove(el, account, "confirm")
  );
}

async function handleRemove(el, account) {
  renderRemove(el, account, "removing");
  try {
    await api.removeAccount(account.id);
  } catch (err) {
    const detail = (err && err.detail) || "";
    const message =
      err && err.status === 409
        ? detail.includes("goals")
          ? "This account is home to a goal. Move or delete its goals first, then remove it."
          : "SimpleFIN is returning this account again, so it stays."
        : detail || "Couldn't remove it. Try again.";
    renderRemove(el, account, "idle", message);
    return;
  }
  window.location.hash = "#/accounts";
}
