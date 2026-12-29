// BlitZave — API client.
//
// Every function here maps 1:1 to one endpoint in the backend contract
// (see CLAUDE.md). This is the only file that knows the URLs. Pages never
// call fetch() directly.
//
// Money rule: this file never computes or formats money. It only ever
// passes through whatever *_display strings the API already sent.

/**
 * @typedef {Error & {status: number, detail: string}} ApiError
 */

async function request(path, options = {}) {
  let res;
  try {
    res = await fetch(path, {
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      ...options,
    });
  } catch {
    // The server is unreachable (not running, network down). Shaped the
    // same as an HTTP error so callers only ever check one thing.
    const err = new Error("Couldn't reach BlitZave. Is it running?");
    err.status = 0;
    err.detail = "Couldn't reach BlitZave. Is it running?";
    throw err;
  }

  if (res.status === 204) return null;

  const text = await res.text();
  let body = null;
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      body = null;
    }
  }

  if (!res.ok) {
    const detail = (body && body.detail) || res.statusText || "Something went wrong.";
    const err = new Error(detail);
    err.status = res.status;
    err.detail = detail;
    err.problem = body?.problem ?? null; // a sync's: "missing", "revoked" or "payment"
    throw err;
  }

  return body;
}

function query(params = {}) {
  const parts = Object.entries(params)
    .filter(([, v]) => v !== undefined && v !== null && v !== "")
    .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(v)}`);
  return parts.length ? `?${parts.join("&")}` : "";
}

// ------------------------------- Health -------------------------------

export function health() {
  return request("/api/health");
}

// ------------------------------- Connect -------------------------------

export function connectStatus() {
  return request("/api/connect");
}

export function connect(setupToken) {
  return request("/api/connect", {
    method: "POST",
    body: JSON.stringify({ setup_token: setupToken }),
  });
}

// ------------------------------- Profile -------------------------------

// { name: "live"|"demo", live_available, syncs, last_synced_at, syncing, in_app }.
// in_app: this is the BlitZave app, the only place "Your data" in Settings shows.
// Demo has no bank to sync. syncing: a sync is running now (the one the engine
// starts at startup, say); ask again until it's false.
export function profile() {
  return request("/api/profile");
}

// Opening Demo starts it over. Live is refused (409) until a bank is connected.
export function chooseProfile(name) {
  return request("/api/profile", {
    method: "PUT",
    body: JSON.stringify({ name }),
  });
}

// -------------------------------- Sync --------------------------------

export function sync() {
  return request("/api/sync", { method: "POST" });
}

// month: "YYYY-MM". Re-fetches that calendar month from the bank.
export function syncMonth(month) {
  return request("/api/sync/month", {
    method: "POST",
    body: JSON.stringify({ month }),
  });
}

// ------------------------------- Updates -------------------------------

// { handled_by_app, enabled: true|false|null, installed_version,
//   available_version|null, release_url|null } (release_url: the notes page
//   for available_version). handled_by_app is true inside the BlitZave app,
//   which updates itself: the engine never checks there.
// Reads what the engine stored; this call never reaches the internet.
export function updateStatus() {
  return request("/api/updates");
}

export function setUpdateCheck(enabled) {
  return request("/api/updates", {
    method: "PUT",
    body: JSON.stringify({ enabled }),
  });
}

// Inside the app the shell answers these itself (app/src/updates.rs), never the engine:
// { works, automatic, told, news, ready: version|null }. works is false for a copy that
// can't replace itself, like one still on the disk image. choice: "on" | "off" | "told"
// (the page has said that BlitZave updates itself) | "seen" (and that it just did) | "restart".
export function appUpdates(choice) {
  return choice ? request(`/app/updates/${choice}`, { method: "POST" }) : request("/app/updates");
}

// ----------------------------- Your data (the app only) -----------------------------
// Safety copies, restoring one, and deleting everything. Anywhere but the app
// the engine answers 409; the UI asks profile().in_app before showing any of it.

// [{ name, kind: "version"|"layout"|"removal"|"restore", version|null,
//    made_at (unix seconds), size_bytes }], newest first.
export function safetyCopies() {
  return request("/api/data/backups");
}

// Today's data is kept as a new safety copy first. Answers with the profile.
export function restoreSafetyCopy(name) {
  return request("/api/data/restore", {
    method: "POST",
    body: JSON.stringify({ name }),
  });
}

// Everything BlitZave keeps on this device. Answers with the profile (Demo).
export function deleteAllData() {
  return request("/api/data/delete-all", { method: "POST" });
}

// ------------------------------ Recurring ------------------------------

// Charges that come back on their own, with the monthly total as words.
export function recurring() {
  return request("/api/recurring");
}

// ------------------------------ Accounts ------------------------------

export function listAccounts() {
  return request("/api/accounts");
}

// { skipped: [{ name, bank_name }] }: accounts the last sync left out.
export function listSkippedAccounts() {
  return request("/api/accounts/skipped");
}

export function patchAccount(id, body) {
  return request(`/api/accounts/${encodeURIComponent(id)}`, {
    method: "PATCH",
    body: JSON.stringify(body),
  });
}

// ----------------------------- Categories -----------------------------

export function removeAccount(id) {
  return request(`/api/accounts/${encodeURIComponent(id)}`, { method: "DELETE" });
}

export function listCategories() {
  return request("/api/categories");
}

// extra: the rest of a category, e.g. a goal's budget_amount, schedule,
// target_on / period_months / ends_on, goal_level and account_id.
export function createCategory(name, kind, extra = {}) {
  return request("/api/categories", {
    method: "POST",
    body: JSON.stringify({ name, kind, ...extra }),
  });
}

export function updateCategory(id, body) {
  return request(`/api/categories/${encodeURIComponent(id)}`, {
    method: "PATCH",
    body: JSON.stringify(body),
  });
}

export function deleteCategory(id) {
  return request(`/api/categories/${encodeURIComponent(id)}`, { method: "DELETE" });
}

export function categorySummary(start, end) {
  return request(`/api/categories/summary${query({ start, end })}`);
}

// What each goal, category and tag adds up to (components/category-totals.js).
export function categoryTotals(start, end) {
  return request(`/api/categories/totals${query({ start, end })}`);
}

export function tagSummary() {
  return request("/api/tags/summary");
}

// One category's or tag's months, ready to draw (components/trend-chart.js).
export function categoryTrend(id) {
  return request(`/api/categories/${encodeURIComponent(id)}/trend`);
}

export function tagTrend(id) {
  return request(`/api/tags/${encodeURIComponent(id)}/trend`);
}

// -------------------------------- Home --------------------------------

// Home's one card: { rule, headline, support, month_label, day,
//   days_in_month, spent_display, set_aside_display, goals_underway,
//   daily_spending: [{ day, spent_display, height }] for each day so far }.
export function home() {
  return request("/api/home");
}

// -------------------------------- Goals --------------------------------
// A goal is a savings category that lives in a goal account (asset_type
// "targeted"). Goals are created and edited through /api/categories; these
// two read and reorder them.

// { total_display, accounts: [goal accounts, each with goals in line,
//   saved/to-go/budget displays and a state], completed: [...] }
export function listGoals() {
  return request("/api/goals");
}

// goalIds: every active goal in the account, top first. Returns the account
// with its new split, the same shape as one entry of listGoals().accounts.
export function reorderGoals(accountId, goalIds) {
  return request(`/api/accounts/${encodeURIComponent(accountId)}/goal-order`, {
    method: "PUT",
    body: JSON.stringify({ goal_ids: goalIds }),
  });
}

// "Was that the PS5?": answer one question from listGoals().questions.
// answer: "bought" (completes the goal) or "other". Returns the whole of
// listGoals() so the page can redraw.
export function answerGoalQuestion(transactionId, goalId, answer) {
  return request(`/api/goals/questions/${encodeURIComponent(transactionId)}`, {
    method: "POST",
    body: JSON.stringify({ goal_id: goalId, answer }),
  });
}

// --------------------------- Export and import ---------------------------
// Export is a plain download: the link points here and the browser saves the
// file the engine names. Import sends that file back into a fresh install.

export function exportUrl() {
  return "/api/export";
}

export function importData(exportDocument) {
  return request("/api/import", {
    method: "POST",
    body: JSON.stringify(exportDocument),
  });
}

// -------------------------------- Goose --------------------------------
// A question in, cards out (assistant.py). Every word and figure on a card
// comes from the engine; the drawer only lays them out.

export function ask(question) {
  return request("/api/goose", {
    method: "POST",
    body: JSON.stringify({ question }),
  });
}

// rows: positions in the preview that the user left checked.
export function applyProposal(proposalId, rows) {
  return request(`/api/goose/proposals/${encodeURIComponent(proposalId)}/apply`, {
    method: "POST",
    body: JSON.stringify({ rows }),
  });
}

export function undoProposal(proposalId) {
  return request(`/api/goose/proposals/${encodeURIComponent(proposalId)}/undo`, { method: "POST" });
}

// { provider, model, base_url, remote, key_saved, disclosure }. Never the key.
export function gooseSettings() {
  return request("/api/goose/settings");
}

// { models: [...] }. Claude: a short fixed list. Ollama: what it has, asked
// only on this device; empty when it can't say, and a name is typed instead.
export function gooseModels(provider, baseUrl) {
  return request(`/api/goose/models${query({ provider, base_url: baseUrl })}`);
}

// { provider, model, base_url, api_key, remote_ok }
export function saveGooseSettings(body) {
  return request("/api/goose/settings", {
    method: "PUT",
    body: JSON.stringify(body),
  });
}

// -------------------------------- Tags --------------------------------

export function listTags() {
  return request("/api/tags");
}

export function createTag(name) {
  return request("/api/tags", {
    method: "POST",
    body: JSON.stringify({ name }),
  });
}

export function deleteTag(id) {
  return request(`/api/tags/${encodeURIComponent(id)}`, { method: "DELETE" });
}

// ---------------------------- Transactions ----------------------------

export function listTransactions(params = {}) {
  return request(`/api/transactions${query(params)}`);
}

export function patchTransaction(id, body) {
  return request(`/api/transactions/${encodeURIComponent(id)}`, {
    method: "PATCH",
    body: JSON.stringify(body),
  });
}

// ----------------------------- Adjustments -----------------------------
// A pair of transactions that cancel out — a refund, reversal, payment, or
// money moved between accounts — linked so neither counts as spending or income.
// Every pair is one /api/transfers row; its `kind` (transfer, refund, credit)
// is worked out by the server.

export function adjustmentCandidates(transactionId) {
  return request(`/api/transactions/${encodeURIComponent(transactionId)}/transfer-candidates`);
}

export function listAdjustments(kind = null) {
  return request(kind ? `/api/transfers?kind=${encodeURIComponent(kind)}` : "/api/transfers");
}

export function getAdjustment(id) {
  return request(`/api/transfers/${encodeURIComponent(id)}`);
}

export function createAdjustment(transactionId, counterpartId) {
  return request("/api/transfers", {
    method: "POST",
    body: JSON.stringify({ transaction_id: transactionId, counterpart_id: counterpartId }),
  });
}

export function deleteAdjustment(id) {
  return request(`/api/transfers/${encodeURIComponent(id)}`, { method: "DELETE" });
}
