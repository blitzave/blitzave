// BlitZave — single account page (#/accounts/:id). Header with the
// account's own balance, then the shared transactions table scoped to it.
// The name is changed right here: "Rename" turns it into a text box.
//
// Owned by the accounts agent.

import * as api from "../api.js";
import {
  accountName,
  accountSource,
  nameToSend,
} from "../components/account-name.js";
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

const ICON_PENCIL = `
  <svg class="account-detail-back-icon" viewBox="0 0 24 24" aria-hidden="true">
    <path d="M12 20h9" />
    <path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z" />
  </svg>
`;

function subtypeLabel(account) {
  if (account.account_type === "asset") {
    return ASSET_LABELS[account.asset_type] || "Account";
  }
  return LIABILITY_LABELS[account.liability_type] || "Account";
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
      <header class="account-detail-header"></header>
      <p class="account-detail-sync" id="account-detail-sync" hidden></p>
      <p class="account-detail-balance figure-hero u-tabular"></p>
      <p class="account-detail-asof"></p>
      <p class="account-detail-reconciliation"></p>
      <div class="account-detail-transactions" id="account-detail-transactions"></div>
      <div class="account-detail-remove" id="account-detail-remove"></div>
    </div>
  `;

  drawName(root, account);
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
  // still tracks is removed in SimpleFIN. A sync never deletes an account: it
  // stays, with its history, until this button removes it (a bank linked again
  // takes its old account over instead).
  if (account.tracked === false) {
    renderRemove(root.querySelector("#account-detail-remove"), account);
  }
}

// Your name leads; the bank and SimpleFIN's own name stay under it.
function drawName(root, account) {
  const header = root.querySelector(".account-detail-header");
  header.innerHTML = `
    <div>
      <h1 class="account-detail-name"></h1>
      <p class="account-detail-institution"></p>
    </div>
    <div class="account-detail-actions">
      <span class="badge"></span>
      <button type="button" class="btn btn-ghost">${ICON_PENCIL}Rename</button>
    </div>
  `;
  header.querySelector(".account-detail-name").textContent = accountName(account);
  header.querySelector(".account-detail-institution").textContent = accountSource(account);
  header.querySelector(".badge").textContent = subtypeLabel(account);
  const renameBtn = header.querySelector(".btn");
  renameBtn.setAttribute("aria-label", `Rename ${accountName(account)}`);
  renameBtn.addEventListener("click", () => drawRename(root, account));
}

// Enter saves, Escape leaves the name as it was. Emptied, the box shows
// SimpleFIN's name, which is what saving would use.
function drawRename(root, account) {
  const header = root.querySelector(".account-detail-header");
  header.innerHTML = `
    <form class="account-rename" novalidate>
      <label class="field-label" for="account-rename-input">Name</label>
      <div class="account-rename-row">
        <input class="input" id="account-rename-input" autocomplete="off" maxlength="80"
               aria-describedby="account-rename-hint" />
        <button type="submit" class="btn btn-primary">Save</button>
        <button type="button" class="btn btn-quiet">Cancel</button>
      </div>
      <p class="account-edit-hint" id="account-rename-hint"></p>
      <p class="field-error" role="alert" hidden></p>
    </form>
  `;
  const input = header.querySelector("input");
  input.value = accountName(account);
  input.placeholder = account.simplefin_name || "";
  header.querySelector(".account-edit-hint").textContent =
    `SimpleFIN calls it ${account.simplefin_name}. Leave this empty to use that.`;

  const close = () => {
    drawName(root, account);
    header.querySelector(".btn").focus();
  };
  header.querySelector(".btn-quiet").addEventListener("click", close);
  const form = header.querySelector("form");
  form.addEventListener("keydown", (e) => {
    if (e.key === "Escape") close();
  });
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const name = nameToSend(account, input.value);
    if (name === undefined) {
      close();
      return;
    }
    const saveBtn = header.querySelector(".btn-primary");
    saveBtn.disabled = true;
    saveBtn.textContent = "Saving…";
    try {
      // The answer is the whole account, so the page redraws from it: the
      // balance check's sentence and the rows below use the name too.
      renderDetail(root, await api.patchAccount(account.id, { name }));
      root.querySelector(".account-detail-actions .btn").focus();
    } catch (err) {
      const error = header.querySelector(".field-error");
      error.textContent =
        err && err.status === 422
          ? "That name is a bit long. Try one under 80 characters."
          : (err && err.detail) || "Couldn't save that name. Try again.";
      error.hidden = false;
      saveBtn.disabled = false;
      saveBtn.textContent = "Save";
    }
  });
  input.focus();
  input.select();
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
