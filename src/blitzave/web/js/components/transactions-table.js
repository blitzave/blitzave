// BlitZave — shared transactions table component.
//
// Self-fetching: owns its own filters, sorting, pagination, and per-row
// metadata editing. It shows one calendar month at a time ("‹ October 2026 ›"),
// with a "Sync October 2026" button that re-fetches that month from the bank.
// transactions.js (the full #/transactions page) and
// account-detail.js (the accounts agent's per-account view) both mount this
// the same way:
//
//   renderTransactionsTable(root, { accountId: null })  // every transaction
//   renderTransactionsTable(root, { accountId: "ACT-1" }) // scoped, no account filter
//
// Optional `onAdjustmentsChanged` is called after any adjustment is linked or unlinked.
// The returned `{ reload }` lets a page refresh the list (e.g. after an unlink).
//
// Money rule: every figure a person reads comes straight from amount_display.
// amount_cents is only ever used to decide credit/debit color — never shown.

// Keep the adjustment API separate from a pre-adjustments client that the
// shell may already have loaded before this lazy-loaded component.
import * as api from "../api.js?adjustments=1";
import { accountLabel as labelFor } from "./account-name.js";

const PAGE_SIZE = 50;
const AVATAR_TINTS = 6; // matches the .txn-avatar-0 … -5 classes in transactions.css

// Small SF-Symbols-energy line icons, 24px viewBox, currentColor stroke —
// sized/colored by the matching class in transactions.css. Same pattern as
// main.js's ICON_* constants: no icon fonts, every glyph is inline markup.
const ICON_SEARCH = `
  <svg class="txn-search-icon" viewBox="0 0 24 24" aria-hidden="true">
    <circle cx="10.5" cy="10.5" r="6.5" />
    <path d="M20 20l-4.8-4.8" />
  </svg>
`;

const ICON_PLUS = `
  <svg class="txn-plus-icon" viewBox="0 0 24 24" aria-hidden="true">
    <path d="M12 5v14M5 12h14" />
  </svg>
`;

const ICON_CHECK = `
  <svg class="txns-notice-icon" viewBox="0 0 24 24" aria-hidden="true">
    <circle cx="12" cy="12" r="9" />
    <path d="M8 12.5l2.7 2.7L16 9.8" />
  </svg>
`;

const ICON_CLOSE = `
  <svg class="txn-close-icon" viewBox="0 0 24 24" aria-hidden="true">
    <path d="M6 6l12 12M18 6L6 18" />
  </svg>
`;

const ICON_CHEVRON_LEFT = `
  <svg class="txns-page-icon" viewBox="0 0 24 24" aria-hidden="true">
    <path d="M15 5l-7 7 7 7" />
  </svg>
`;

const ICON_CHEVRON_RIGHT = `
  <svg class="txns-page-icon" viewBox="0 0 24 24" aria-hidden="true">
    <path d="M9 5l7 7-7 7" />
  </svg>
`;

// The month stepper reuses the categories page's .month-nav look.
const ICON_MONTH_PREV = `
  <svg class="month-nav-icon" viewBox="0 0 24 24" aria-hidden="true">
    <path d="M15 5l-7 7 7 7" />
  </svg>
`;

const ICON_MONTH_NEXT = `
  <svg class="month-nav-icon" viewBox="0 0 24 24" aria-hidden="true">
    <path d="M9 5l7 7-7 7" />
  </svg>
`;

const ICON_SYNC = `
  <svg class="txns-month-sync-icon" viewBox="0 0 24 24" aria-hidden="true">
    <path d="M20 11a8 8 0 0 0-14.3-4.9L4 8" />
    <path d="M4 4v4h4" />
    <path d="M4 13a8 8 0 0 0 14.3 4.9L20 16" />
    <path d="M20 20v-4h-4" />
  </svg>
`;

// Money moved between two of your accounts.
const ICON_TRANSFER = `
  <svg class="txn-kind-icon" viewBox="0 0 24 24" aria-hidden="true">
    <path d="M4 8h14l-4-4M20 16H6l4 4" />
  </svg>
`;

// Money that came back to the account it left.
const ICON_REFUND = `
  <svg class="txn-kind-icon" viewBox="0 0 24 24" aria-hidden="true">
    <path d="M9 14L4 9l5-5" />
    <path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11" />
  </svg>
`;

const ICON_GROUP_CHEVRON = `
  <svg class="txn-group-chevron" viewBox="0 0 24 24" aria-hidden="true">
    <path d="M6 9l6 6 6-6" />
  </svg>
`;

// Visible tags (not quiet labels) for a transaction that's linked to its
// other side — the user should never have to hunt for this. The server says
// which kind a pair is (transfer_kind / kind); the UI only names it.
const KIND_CHIPS = {
  transfer: `<span class="chip txn-kind-chip txn-kind-transfer">${ICON_TRANSFER}Transfer</span>`,
  refund: `<span class="chip txn-kind-chip txn-kind-refund">${ICON_REFUND}Refund</span>`,
  credit: `<span class="chip txn-kind-chip txn-kind-refund">${ICON_REFUND}Credit</span>`,
};
const KIND_NAMES = { transfer: "Transfer", refund: "Refund", credit: "Credit" };

// The "Type" half of the Category column's dropdown. Values match the API's
// `kind` param; "transaction" means any row that isn't in a linked pair.
const KIND_FILTERS = [
  ["transaction", "Transactions"],
  ["transfer", "Transfers"],
  ["refund", "Refunds"],
  ["credit", "Credits"],
];

/**
 * @param {HTMLElement} root
 * `initialFilters` pre-sets the month and filter bar, e.g. when another page
 * links in with "this category, this month": { categoryId, month: "YYYY-MM" }.
 * No month: the current one.
 *
 * @param {{accountId?: string|null, onAdjustmentsChanged?: () => void,
 *   initialFilters?: {categoryId?: string, tagId?: string, accountId?: string, month?: string,
 *     merchant?: string, merchantName?: string}}} [options]
 */
export function renderTransactionsTable(root, { accountId = null, onAdjustmentsChanged = null, initialFilters = {} } = {}) {
  const state = {
    q: "",
    // A linked-in future month falls back to this one; there's nothing to show yet.
    month: initialFilters.month && initialFilters.month <= currentMonth() ? initialFilters.month : currentMonth(),
    categoryId: initialFilters.categoryId || "",
    kind: "", // "", or one of KIND_FILTERS' values; never set with categoryId
    tagId: initialFilters.tagId || "",
    accountId: accountId || initialFilters.accountId || "",
    // One merchant's every charge (the Recurring page links in with this). It
    // spans all months, so the month bar is hidden while it's on.
    merchant: initialFilters.merchant || "",
    merchantName: initialFilters.merchantName || initialFilters.merchant || "",
    sort: "date",
    order: "desc",
    limit: PAGE_SIZE,
    offset: 0,
  };

  let categories = [];
  let tags = [];
  let accounts = [];
  let rows = [];
  let total = 0;

  let expandedId = null;
  let editorState = null; // { txId, catRows: [{categoryId, percent}], applyToAll, tagIds: Set, catError, tagError, adjustment }
  const expandedGroups = new Set(); // ids of pair tiles currently showing their two transactions

  let loadSeq = 0;
  let searchDebounce = null;
  let syncingMonth = null; // "YYYY-MM" while a month sync is in flight; one at a time

  const els = {};

  mountShell();
  init();

  return { reload: () => loadPage() };

  // --------------------------------- shell ---------------------------------

  function mountShell() {
    root.innerHTML = `
      <div class="txns-monthbar"></div>
      <div class="txns-filterbar"></div>
      <div class="txns-notice" role="status" hidden>
        ${ICON_CHECK}
        <p class="txns-notice-text"></p>
        <button type="button" class="btn btn-quiet txns-notice-dismiss" aria-label="Dismiss">${ICON_CLOSE}</button>
      </div>
      <div class="card txns-table-wrap"></div>
      <div class="txns-pagination"></div>
    `;
    els.monthBar = root.querySelector(".txns-monthbar");
    els.filterBar = root.querySelector(".txns-filterbar");
    els.notice = root.querySelector(".txns-notice");
    els.tableWrap = root.querySelector(".txns-table-wrap");
    els.pagination = root.querySelector(".txns-pagination");

    els.notice.querySelector(".txns-notice-dismiss").addEventListener("click", clearNotice);

    els.tableWrap.addEventListener("click", handleTableWrapClick);
    els.tableWrap.addEventListener("change", handleTableWrapChange);
    els.tableWrap.addEventListener("input", handleTableWrapInput);
    els.tableWrap.addEventListener("keydown", handleTableWrapKeydown);
  }

  async function init() {
    renderTableSkeleton();
    try {
      const [cats, tagList, accts] = await Promise.all([
        api.listCategories(),
        api.listTags(),
        api.listAccounts(),
      ]);
      categories = cats || [];
      tags = tagList || [];
      accounts = accts || [];
    } catch (err) {
      renderFullError(err);
      return;
    }
    renderMonthBar();
    renderFilterBar();
    await loadPage();
  }

  // -------------------------------- month bar --------------------------------

  function renderMonthBar() {
    els.monthBar.hidden = Boolean(state.merchant);
    if (state.merchant) {
      els.monthBar.replaceChildren();
      return;
    }
    const label = monthLabel(state.month);
    const isCurrent = state.month >= currentMonth();
    const syncingThis = syncingMonth === state.month;
    els.monthBar.innerHTML = `
      <div class="month-nav" role="group" aria-label="Month">
        <button type="button" class="month-nav-btn txn-month-prev" aria-label="Previous month">${ICON_MONTH_PREV}</button>
        <span class="month-nav-label u-tabular">${esc(label)}</span>
        <button type="button" class="month-nav-btn txn-month-next" aria-label="Next month" ${isCurrent ? "disabled" : ""}>${ICON_MONTH_NEXT}</button>
      </div>
      <button type="button" class="btn btn-ghost txns-month-sync${syncingThis ? " is-syncing" : ""}" ${syncingMonth ? "disabled" : ""}>
        ${ICON_SYNC}<span>${syncingThis ? `Syncing ${esc(label)}…` : `Sync ${esc(label)}`}</span>
      </button>
    `;
    els.monthBar.querySelector(".txn-month-prev").addEventListener("click", () => changeMonth(-1));
    els.monthBar.querySelector(".txn-month-next").addEventListener("click", () => changeMonth(1));
    els.monthBar.querySelector(".txns-month-sync").addEventListener("click", syncViewedMonth);
  }

  function changeMonth(delta) {
    const next = shiftMonth(state.month, delta);
    if (next > currentMonth()) return;
    state.month = next;
    state.offset = 0;
    renderMonthBar();
    renderFilterBar(); // the search placeholder names the month
    loadPage();
  }

  async function syncViewedMonth() {
    if (syncingMonth) return;
    const month = state.month;
    syncingMonth = month;
    renderMonthBar();
    try {
      await api.syncMonth(month);
      showNotice(`${monthLabel(month)} is up to date with your bank.`);
      if (state.month === month) await loadPage({ keepNotice: true });
    } catch (err) {
      const why = typeof err.detail === "string" ? err.detail : "";
      showNotice(`Couldn't sync ${monthLabel(month)} just now. What's already here is unchanged. ${why}`.trim(), { ok: false });
    } finally {
      syncingMonth = null;
      renderMonthBar();
    }
  }

  function renderFullError(err) {
    root.innerHTML = `
      <div class="empty-state">
        <p class="empty-state-title">Couldn't load transactions</p>
        <p class="empty-state-body">${esc(err.detail || "Something went wrong.")}</p>
        <button type="button" class="btn btn-ghost txn-full-retry">Try again</button>
      </div>
    `;
    root.querySelector(".txn-full-retry").addEventListener("click", () => {
      mountShell();
      init();
    });
  }

  // ------------------------------- filter bar -------------------------------

  function filtersActive() {
    return Boolean(
      state.q ||
        state.categoryId ||
        state.kind ||
        state.tagId ||
        state.merchant ||
        (!accountId && state.accountId)
    );
  }

  function byName(a, b) {
    return a.name.localeCompare(b.name);
  }

  // Rows and transfer candidates carry the account's raw display_name; say
  // the account by its name when the accounts list knows it.
  function accountLabel(displayName) {
    const match = accounts.find((a) => a.display_name === displayName);
    return match ? labelFor(match) : displayName || "";
  }

  function optionHtml(id, label, selected) {
    // id may be a numeric DB id (from /api/categories, /api/tags) while
    // `selected` may be a string (an HTML <select>.value, or a key from
    // Object.entries(tx.categories)) — compare as strings so e.g. 1 === "1".
    return `<option value="${esc(id)}" ${String(id) === String(selected) ? "selected" : ""}>${esc(label)}</option>`;
  }

  function renderFilterBar() {
    const tagOptions = tags.slice().sort(byName).map((t) => optionHtml(t.id, t.name, state.tagId)).join("");
    const accountSelectHtml = accountId
      ? ""
      : `
        <select class="select txn-account-filter" aria-label="Filter by account">
          <option value="">All accounts</option>
          ${accounts.slice().sort(byName).map((a) => optionHtml(a.id, labelFor(a), state.accountId)).join("")}
        </select>
      `;

    const searchLabel = state.merchant ? "Search these charges" : `Search ${monthLabel(state.month)}`;
    els.filterBar.innerHTML = `
      <div class="txn-filter-search">
        ${ICON_SEARCH}
        <input type="text" class="input txn-search" placeholder="${esc(searchLabel)}"
          aria-label="${esc(searchLabel)}" value="${esc(state.q)}" />
      </div>
      ${state.merchant ? `<span class="txn-merchant-chip">From ${esc(state.merchantName)}</span>` : ""}
      <select class="select txn-tag-filter" aria-label="Filter by tag">
        <option value="">All tags</option>
        ${tagOptions}
      </select>
      ${accountSelectHtml}
      <button type="button" class="link txn-clear-filters${filtersActive() ? "" : " is-hidden"}">Clear filters</button>
    `;
    wireFilterBar();
  }

  function refreshClearLink() {
    const link = els.filterBar.querySelector(".txn-clear-filters");
    if (link) link.classList.toggle("is-hidden", !filtersActive());
  }

  function wireFilterBar() {
    const search = els.filterBar.querySelector(".txn-search");
    search.addEventListener("input", () => {
      clearTimeout(searchDebounce);
      searchDebounce = setTimeout(() => {
        state.q = search.value.trim();
        state.offset = 0;
        refreshClearLink();
        loadPage();
      }, 300);
    });

    const tagFilter = els.filterBar.querySelector(".txn-tag-filter");
    tagFilter.addEventListener("change", () => {
      state.tagId = tagFilter.value;
      state.offset = 0;
      refreshClearLink();
      loadPage();
    });

    const acctFilter = els.filterBar.querySelector(".txn-account-filter");
    if (acctFilter) {
      acctFilter.addEventListener("change", () => {
        state.accountId = acctFilter.value;
        state.offset = 0;
        refreshClearLink();
        loadPage();
      });
    }

    els.filterBar.querySelector(".txn-clear-filters").addEventListener("click", resetFilters);
  }

  // The month is navigation, not a filter: clearing filters keeps it. A
  // merchant is a filter, so it goes, and the month view (and its bar) returns.
  function resetFilters() {
    state.q = "";
    state.merchant = "";
    state.merchantName = "";
    renderMonthBar();
    state.categoryId = "";
    state.kind = "";
    state.tagId = "";
    if (!accountId) state.accountId = "";
    state.offset = 0;
    renderFilterBar();
    loadPage();
  }

  // --------------------------------- fetch ---------------------------------

  function buildParams() {
    // One merchant's charges span every month, so no start/end with it.
    const { start, end } = state.merchant ? {} : monthRange(state.month);
    return {
      account_id: accountId || state.accountId,
      start,
      end,
      merchant: state.merchant,
      q: state.q,
      category_id: state.categoryId,
      kind: state.kind,
      tag_id: state.tagId,
      sort: state.sort,
      order: state.order,
      limit: state.limit,
      offset: state.offset,
      // The server collapses each linked pair into one item before sorting
      // and paging, so a pair can never split across pages. (Scoped to one
      // account, a transfer shows only that account's side, ungrouped.)
      group_pairs: true,
    };
  }

  // A calm one-line confirmation above the table. It survives the reload that
  // usually follows the action it confirms, and clears on the next one.
  // `ok: false` drops the check mark, for a "couldn't" message.
  function showNotice(text, { ok = true } = {}) {
    els.notice.querySelector(".txns-notice-text").textContent = text;
    els.notice.querySelector(".txns-notice-icon").style.display = ok ? "" : "none";
    els.notice.hidden = false;
  }

  function clearNotice() {
    els.notice.hidden = true;
  }

  async function loadPage({ keepNotice = false } = {}) {
    const seq = ++loadSeq;
    if (!keepNotice) clearNotice();
    expandedId = null;
    editorState = null;
    expandedGroups.clear();
    renderTableSkeleton();
    els.pagination.innerHTML = "";
    try {
      const res = await api.listTransactions(buildParams());
      if (seq !== loadSeq) return;
      rows = res.transactions || [];
      total = res.total || 0;
      renderTable();
      renderPagination();
    } catch (err) {
      if (seq !== loadSeq) return;
      renderTableError(err);
    }
  }

  // --------------------------------- table ---------------------------------

  function renderTableSkeleton() {
    els.tableWrap.innerHTML = `
      <div class="txns-skeleton">
        ${Array.from({ length: 6 }).map(() => '<div class="skeleton txns-skeleton-row"></div>').join("")}
      </div>
    `;
  }

  function renderTableError(err) {
    els.tableWrap.innerHTML = `
      <div class="empty-state">
        <p class="empty-state-title">Couldn't load transactions</p>
        <p class="empty-state-body">${esc(err.detail || "Something went wrong.")}</p>
        <button type="button" class="btn btn-ghost txn-retry">Try again</button>
      </div>
    `;
  }

  function emptyStateHtml() {
    const anyFilter = filtersActive();
    return `
      <div class="empty-state">
        <p class="empty-state-title">${anyFilter ? "No transactions match" : `Nothing in ${esc(monthLabel(state.month))}`}</p>
        <p class="empty-state-body">${
          anyFilter
            ? "Try widening your filters."
            : "If you expected something here, sync this month to check with your bank."
        }</p>
      </div>
    `;
  }

  // Active sort only — unsorted headers stay bare, no glyph. The icon
  // rotates 180° for ascending rather than swapping to a second glyph.
  function sortedClass(field) {
    return state.sort === field ? "is-sorted" : "";
  }

  function sortIconHtml(field) {
    if (state.sort !== field) return "";
    const ascClass = state.order === "asc" ? " is-asc" : "";
    return `<svg class="txn-sort-icon${ascClass}" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 9l6 6 6-6" /></svg>`;
  }

  function renderTable() {
    // With no rows and no filters there's nothing to filter, so no header.
    // With filters on, the header stays: the Category filter lives in it.
    if (rows.length === 0 && !filtersActive()) {
      els.tableWrap.innerHTML = emptyStateHtml();
      return;
    }
    const body = rows.length
      ? rows.map(itemHtml).join("")
      : `<tr class="txns-empty-row"><td colspan="4">${emptyStateHtml()}</td></tr>`;
    els.tableWrap.innerHTML = `
      <table class="table txns-table">
        <thead>
          <tr>
            <th class="is-sortable ${sortedClass("date")}" data-sort="date">Date${sortIconHtml("date")}</th>
            <th class="is-sortable ${sortedClass("description")}" data-sort="description">Description${sortIconHtml("description")}</th>
            ${categoryHeadHtml()}
            <th class="is-sortable is-numeric ${sortedClass("amount")}" data-sort="amount">Amount${sortIconHtml("amount")}</th>
          </tr>
        </thead>
        <tbody>${body}</tbody>
      </table>
    `;
  }

  // The Category column's header is a dropdown, the way Amount's header
  // sorts: one list with the row types first, then every category. The two
  // never combine (a linked row has no category), so one choice clears the
  // other.
  function categoryHeadHtml() {
    const value = state.kind ? `kind:${state.kind}` : state.categoryId ? `cat:${state.categoryId}` : "";
    const opt = (v, label) => `<option value="${esc(v)}" ${v === value ? "selected" : ""}>${esc(label)}</option>`;
    const catOptions = categories.slice().sort(byName).map((c) => opt(`cat:${c.id}`, c.name)).join("");
    return `
      <th class="txn-cat-head${value ? " is-filtered" : ""}">
        <span class="txn-head-select-wrap">
          <select class="txn-head-select" aria-label="Filter by category or type">
            ${opt("", "All categories")}
            <optgroup label="Type">${KIND_FILTERS.map(([k, label]) => opt(`kind:${k}`, label)).join("")}</optgroup>
            ${catOptions ? `<optgroup label="Category">${catOptions}</optgroup>` : ""}
          </select>
          <svg class="txn-head-select-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 9l6 6 6-6" /></svg>
        </span>
      </th>
    `;
  }

  function onCategoryHeadChange(select) {
    const [type, id] = select.value.split(":");
    state.kind = type === "kind" ? id : "";
    state.categoryId = type === "cat" ? id : "";
    state.offset = 0;
    refreshClearLink();
    loadPage();
  }

  // A 36px circular monogram, tinted by the first letter's charcode across
  // a small fixed set of muted, cool-toned pastels — purely decorative
  // identity color (like a contacts-app avatar), never status: it's a hash
  // of the merchant name, so it carries no judgment about the transaction.

  function avatarHtml(label) {
    const trimmed = (label || "").trim();
    const letter = trimmed ? trimmed.charAt(0).toUpperCase() : "?";
    const code = trimmed ? trimmed.charCodeAt(0) : 0;
    const tint = code % AVATAR_TINTS;
    return `<span class="txn-avatar txn-avatar-${tint}" aria-hidden="true">${esc(letter)}</span>`;
  }

  function itemHtml(item) {
    if (item.kind !== "pair") return rowHtml(item);
    const open = expandedGroups.has(item.id);
    const legs = open ? item.legs.map((leg) => rowHtml(leg, { groupId: item.id })).join("") : "";
    return groupRowHtml(item, open) + legs;
  }

  // A linked pair — a transfer between two accounts, or a charge and its
  // refund/credit — shown as one tile that nets to zero. The two real
  // transactions sit one click down, still editable.
  function groupRowHtml(group, open) {
    // A linked pair cancels exactly, so the tile nets to zero and reads quiet.
    const netClass = group.amount_cents === 0
      ? "txn-amount-zero"
      : group.amount_cents > 0 ? "txn-amount-credit" : "txn-amount-debit";
    const isTransfer = group.transfer_kind === "transfer";
    const [from, to] = group.legs;
    // A transfer's two bank descriptions say the same thing twice; where the
    // money went says it once. Legs come debit first: money left `from`.
    const title = isTransfer
      ? `${accountLabel(from.account_display_name)} → ${accountLabel(to.account_display_name)}`
      : group.description;
    const subline = isTransfer
      ? "2 transactions"
      : `${accountLabel(group.account_display_name)} · 2 transactions`;
    const kindName = KIND_NAMES[group.transfer_kind] || "Refund";
    return `
      <tr class="txn-group-row${open ? " is-open" : ""}" data-group-id="${esc(group.id)}"
        tabindex="0" role="button" aria-expanded="${open ? "true" : "false"}"
        aria-label="${esc(kindName)}: ${esc(title)}. ${open ? "Hide" : "Show"} both transactions">
        <td class="txn-date-cell u-tabular">${esc(formatDate(group.purchased_on))}</td>
        <td class="txn-desc-cell">
          <div class="txn-desc-row">
            <span class="txn-avatar ${isTransfer ? "txn-avatar-transfer" : "txn-avatar-refund"}" aria-hidden="true">${isTransfer ? ICON_TRANSFER : ICON_REFUND}</span>
            <div class="txn-desc-text">
              <div class="txn-desc">${esc(title)}</div>
              <div class="txn-account">${esc(subline)}</div>
            </div>
          </div>
        </td>
        <td><div class="txn-chip-cell">${KIND_CHIPS[group.transfer_kind] || KIND_CHIPS.refund}</div></td>
        <td class="is-numeric u-tabular txn-amount-group ${netClass}">
          <span class="txn-net-figure">${esc(group.amount_display)}</span>${ICON_GROUP_CHEVRON}
        </td>
      </tr>
    `;
  }

  function rowHtml(tx, { groupId = null } = {}) {
    const amountClass = tx.amount_cents > 0 ? "txn-amount-credit" : "txn-amount-debit";
    const identityLabel = tx.merchant_name || tx.description || "";
    const merchantHtml =
      tx.merchant_name && tx.merchant_name !== tx.description
        ? `<div class="txn-merchant">${esc(tx.merchant_name)}</div>`
        : "";
    const pendingHtml = tx.status === "pending" ? '<div class="txn-pending">Pending</div>' : "";
    const legAttrs = groupId ? ` data-group-id="${esc(groupId)}"` : "";
    return `
      <tr class="txn-row${groupId ? " txn-leg-row" : ""}" data-id="${esc(tx.id)}"${legAttrs} tabindex="0" role="button" aria-expanded="false">
        <td class="txn-date-cell u-tabular">${esc(formatDate(tx.purchased_on))}${pendingHtml}</td>
        <td class="txn-desc-cell">
          <div class="txn-desc-row">
            ${avatarHtml(identityLabel)}
            <div class="txn-desc-text">
              <div class="txn-desc">${esc(tx.description || "")}</div>
              ${merchantHtml}
              <div class="txn-account">${esc(accountLabel(tx.account_display_name))}</div>
            </div>
          </div>
        </td>
        <td>
          <div class="txn-chip-cell">
            <span class="txn-cat-cell">${categoryChipsMarkup(tx)}</span>
            <span class="txn-tag-cell">${tagChipsMarkup(tx)}</span>
          </div>
        </td>
        <td class="is-numeric u-tabular ${amountClass}">${esc(tx.amount_display)}</td>
      </tr>
    `;
  }

  function categoryChipsMarkup(tx) {
    // A linked leg (transfer, refund or credit) isn't missing a category —
    // it's just not spending or income, so its tag stands in for the chips.
    if (tx.transfer_id != null) {
      return KIND_CHIPS[tx.transfer_kind] || KIND_CHIPS.transfer;
    }
    const parts = tx.splits || [];
    if (parts.length === 0) {
      return '<span class="txn-uncategorized">Uncategorized</span>';
    }
    return parts
      .map((part) => {
        const cat = categories.find((c) => String(c.id) === String(part.category_id));
        const name = cat ? cat.name : "Unknown category";
        const label = parts.length > 1 ? `${esc(name)} ${part.percent}%` : esc(name);
        return `<span class="chip">${label}</span>`;
      })
      .join("");
  }

  function tagChipsMarkup(tx) {
    if (!tx.tags || tx.tags.length === 0) return "";
    return tx.tags.map((t) => `<span class="chip txn-tag-chip">${esc(t.name)}</span>`).join("");
  }

  // ------------------------------- pagination -------------------------------

  function renderPagination() {
    if (total === 0) {
      els.pagination.innerHTML = "";
      return;
    }
    const from = state.offset + 1;
    const to = Math.min(state.offset + state.limit, total);
    els.pagination.innerHTML = `
      <p class="txns-page-count u-tabular">Showing ${from}–${to} of ${total}</p>
      <div class="txns-page-btns">
        <button type="button" class="btn btn-ghost txns-page-btn txn-prev" aria-label="Previous page" ${state.offset === 0 ? "disabled" : ""}>${ICON_CHEVRON_LEFT}</button>
        <button type="button" class="btn btn-ghost txns-page-btn txn-next" aria-label="Next page" ${to >= total ? "disabled" : ""}>${ICON_CHEVRON_RIGHT}</button>
      </div>
    `;
    els.pagination.querySelector(".txn-prev").addEventListener("click", () => {
      state.offset = Math.max(0, state.offset - state.limit);
      loadPage();
    });
    els.pagination.querySelector(".txn-next").addEventListener("click", () => {
      state.offset = state.offset + state.limit;
      loadPage();
    });
  }

  // --------------------------- row expand / collapse ---------------------------

  function findRowTr(id) {
    return Array.from(els.tableWrap.querySelectorAll("tr.txn-row")).find((tr) => tr.dataset.id === id) || null;
  }

  function findEditorTr(id) {
    return Array.from(els.tableWrap.querySelectorAll("tr.txn-editor-row")).find((tr) => tr.dataset.id === id) || null;
  }

  function toggleRow(tr) {
    const id = tr.dataset.id;
    if (expandedId === id) {
      collapseRow();
      return;
    }
    collapseRow();
    expandRow(tr, id);
  }

  // A pair tile's legs are real transactions: the editor and in-place
  // updates must find them as readily as top-level rows. The tile itself
  // isn't a transaction and is never returned.
  function findTx(id) {
    for (const item of rows) {
      if (item.kind === "pair") {
        const leg = item.legs.find((l) => l.id === id);
        if (leg) return leg;
      } else if (item.id === id) {
        return item;
      }
    }
    return null;
  }

  function toggleGroup(tr) {
    const id = tr.dataset.groupId;
    const group = rows.find((r) => r.id === id);
    if (!group) return;
    const open = !expandedGroups.has(id);
    if (open) {
      expandedGroups.add(id);
      tr.insertAdjacentHTML("afterend", group.legs.map((leg) => rowHtml(leg, { groupId: id })).join(""));
    } else {
      // close a leg's editor before its row goes away
      if (expandedId && group.legs.some((l) => l.id === expandedId)) collapseRow();
      expandedGroups.delete(id);
      els.tableWrap
        .querySelectorAll("tr.txn-leg-row")
        .forEach((legTr) => { if (legTr.dataset.groupId === id) legTr.remove(); });
    }
    tr.classList.toggle("is-open", open);
    tr.setAttribute("aria-expanded", open ? "true" : "false");
  }

  function expandRow(tr, id) {
    const tx = findTx(id);
    if (!tx) return;

    expandedId = id;
    editorState = buildInitialEditorState(tx);

    tr.classList.add("is-expanded");
    tr.setAttribute("aria-expanded", "true");

    const editorTr = document.createElement("tr");
    editorTr.className = "txn-editor-row";
    editorTr.dataset.id = id;
    editorTr.innerHTML = `<td colspan="4"><div class="txn-editor-wrap"><div class="txn-editor">${editorPanelHtml(tx)}</div></div></td>`;
    tr.after(editorTr);

    const wrap = editorTr.querySelector(".txn-editor-wrap");
    requestAnimationFrame(() => {
      wrap.style.maxHeight = `${wrap.scrollHeight}px`;
    });
    if (tx.transfer_id != null) loadPair(tx);
  }

  // Fetch the pair a linked row belongs to. Ignored if the editor has moved
  // on (closed, or opened on another row) by the time it answers.
  async function loadPair(tx) {
    const state = editorState;
    state.pair = { status: "loading", data: null, error: null };
    rerenderAdjustmentSection();
    try {
      const data = await api.getAdjustment(tx.transfer_id);
      if (editorState !== state) return;
      state.pair = { status: "ready", data, error: null };
    } catch (err) {
      if (editorState !== state) return;
      state.pair = { status: "error", data: null, error: err.detail || "Couldn't load the other side." };
    }
    rerenderAdjustmentSection();
  }

  function collapseRow() {
    if (!expandedId) return;
    const prevId = expandedId;
    expandedId = null;
    editorState = null;

    const rowTr = findRowTr(prevId);
    if (rowTr) {
      rowTr.classList.remove("is-expanded");
      rowTr.setAttribute("aria-expanded", "false");
    }

    const editorTr = findEditorTr(prevId);
    if (!editorTr) return;
    const wrap = editorTr.querySelector(".txn-editor-wrap");
    const remove = () => editorTr.remove();
    wrap.style.maxHeight = "0px";
    wrap.addEventListener("transitionend", remove, { once: true });
    setTimeout(remove, 300); // fallback in case transitionend never fires
  }

  function resizeEditor() {
    const editorTr = expandedId ? findEditorTr(expandedId) : null;
    const wrap = editorTr ? editorTr.querySelector(".txn-editor-wrap") : null;
    if (wrap) wrap.style.maxHeight = `${wrap.scrollHeight}px`;
  }

  function currentEditTx() {
    if (!editorState) return null;
    return findTx(editorState.txId);
  }

  // ----------------------------- editor: shared -----------------------------

  function buildInitialEditorState(tx) {
    const catRows = (tx.splits || []).map((part) => ({
      categoryId: String(part.category_id),
      percent: part.percent,
    }));
    return {
      txId: tx.id,
      catRows,
      applyToAll: false, // only offered while there's exactly one category
      // Stored as strings: dataset.tagId (used to toggle) is always a string,
      // while t.id from the API is numeric — normalize once here so
      // .has()/.add()/.delete() compare like-for-like everywhere below.
      tagIds: new Set((tx.tags || []).map((t) => String(t.id))),
      catError: null,
      tagError: null,
      // status: idle → loading → ready (candidates listed) | error
      adjustment: { type: null, status: "idle", candidates: [], selectedId: null, error: null, saving: false },
      // for a row that's already part of an adjustment: inline Unlink confirm
      unlink: { confirming: false, busy: false, error: null },
      // ...and the pair it belongs to, so the other side is visible before
      // anyone decides to unlink. status: idle → loading → ready | error
      pair: { status: "idle", data: null, error: null },
    };
  }

  function editorPanelHtml(tx) {
    // A linked leg has no category to edit (it isn't spending or income),
    // so the category editor is left out and the link section offers Unlink.
    const catSection =
      tx.transfer_id != null
        ? ""
        : `<div class="txn-editor-section txn-cat-section">${categoriesSectionHtml(tx)}</div>`;
    // A pending row can't be linked yet (the engine refuses it), so that
    // section gives way to a line about what pending means.
    const linkSection =
      tx.status === "pending"
        ? `<p class="txn-editor-reminder">Still pending. It isn't in your totals yet, and the amount may change. When it posts, it counts, and your category and tags stay with it.</p>`
        : `<div class="txn-editor-section txn-adjustment-section">${adjustmentSectionHtml(tx)}</div>`;
    return `
      ${catSection}
      <div class="txn-editor-section txn-tag-section">${tagsSectionHtml(tx)}</div>
      ${linkSection}
      <p class="txn-editor-reminder">Amount, date, and description come from your bank — they can't be edited here.</p>
    `;
  }

  // ------------------------------ editor: categories ------------------------------

  function sumPercents() {
    return editorState.catRows.reduce((acc, r) => acc + (Number(r.percent) || 0), 0);
  }

  function splitHintText(sum) {
    return sum === 100 ? "Splits total 100%." : `Splits must total 100% — currently ${sum}%`;
  }

  function catRowHtml(row, index) {
    const single = editorState.catRows.length === 1;
    const usedElsewhere = new Set(
      editorState.catRows.filter((_, i) => i !== index).map((r) => String(r.categoryId))
    );
    const options = [`<option value="">Choose a category…</option>`]
      .concat(
        categories
          .filter((c) => String(c.id) === String(row.categoryId) || !usedElsewhere.has(String(c.id)))
          .slice()
          .sort(byName)
          .map((c) => optionHtml(c.id, c.name, row.categoryId))
      )
      .join("");
    return `
      <div class="txn-split-row" data-index="${index}">
        <select class="select txn-split-category" aria-label="Category">${options}</select>
        <input type="number" class="input txn-split-percent" min="0" max="100" step="1"
          value="${single ? 100 : row.percent}" ${single ? "disabled" : ""} aria-label="Percent" />
        <span class="txn-split-percent-sign">%</span>
        <button type="button" class="btn btn-quiet txn-remove-split" aria-label="Remove this split">${ICON_CLOSE}</button>
      </div>
    `;
  }

  function categoriesSectionHtml(tx) {
    const rowsHtml = editorState.catRows.length
      ? editorState.catRows.map((row, i) => catRowHtml(row, i)).join("")
      : '<p class="txn-cat-empty">No category yet.</p>';

    const multi = editorState.catRows.length > 1;
    const sum = sumPercents();
    const allChosen = editorState.catRows.length > 0 && editorState.catRows.every((r) => r.categoryId);
    const canSave = allChosen && (!multi || sum === 100);

    return `
      <div class="txn-section-head">
        <p class="txn-section-title">Category</p>
        ${tx.categories_set_by === "user" ? '<span class="badge txn-set-by">set by you</span>' : ""}
      </div>
      ${rowsHtml}
      <button type="button" class="btn btn-quiet txn-add-split">${ICON_PLUS}<span>${editorState.catRows.length ? "Add a split" : "Choose a category"}</span></button>
      ${multi ? `<p class="txn-split-hint${sum === 100 ? "" : " is-off"}">${splitHintText(sum)}</p>` : ""}
      ${scopeChoiceHtml(tx)}
      ${editorState.catError ? `<p class="field-error">${esc(editorState.catError)}</p>` : ""}
      <button type="button" class="btn btn-primary txn-save-categories" ${canSave ? "" : "disabled"}>Save category</button>
    `;
  }

  // "Just this one" vs "all transactions like …". Only for a single
  // category — a split is specific to one transaction, so no choice shown.
  function scopeChoiceHtml(tx) {
    const single = editorState.catRows.length === 1 && editorState.catRows[0].categoryId;
    if (!single || !tx.description) return "";
    const name = `txn-scope-${tx.id}`;
    return `
      <fieldset class="txn-scope">
        <legend class="sr-only">Apply this category to</legend>
        <label class="txn-scope-option">
          <input type="radio" class="txn-scope-input" name="${esc(name)}" value="one" ${editorState.applyToAll ? "" : "checked"} />
          <span>Just this one</span>
        </label>
        <label class="txn-scope-option">
          <input type="radio" class="txn-scope-input" name="${esc(name)}" value="all" ${editorState.applyToAll ? "checked" : ""} />
          <span>All transactions like “${esc(tx.description)}”</span>
        </label>
        ${
          editorState.applyToAll
            ? '<p class="txn-scope-hint">Matches the same merchant, ignoring store numbers, reference codes, prefixes like Apple Pay, and small typos. Ones that sync later will follow too.</p>'
            : ""
        }
      </fieldset>
    `;
  }

  function rerenderCatSection() {
    const tx = currentEditTx();
    const el = els.tableWrap.querySelector(".txn-cat-section");
    if (el && tx) el.innerHTML = categoriesSectionHtml(tx);
    resizeEditor();
  }

  function updateCatSaveState() {
    const sum = sumPercents();
    const hintEl = els.tableWrap.querySelector(".txn-split-hint");
    if (hintEl) {
      hintEl.textContent = splitHintText(sum);
      hintEl.classList.toggle("is-off", sum !== 100);
    }
    const saveBtn = els.tableWrap.querySelector(".txn-save-categories");
    if (saveBtn) {
      const multi = editorState.catRows.length > 1;
      const allChosen = editorState.catRows.length > 0 && editorState.catRows.every((r) => r.categoryId);
      saveBtn.disabled = !allChosen || (multi && sum !== 100);
    }
    resizeEditor();
  }

  function onAddSplit() {
    editorState.catRows.push({ categoryId: "", percent: 0 });
    editorState.catError = null;
    rerenderCatSection();
  }

  function onRemoveSplit(btn) {
    const row = btn.closest(".txn-split-row");
    const index = Number(row.dataset.index);
    editorState.catRows.splice(index, 1);
    editorState.catError = null;
    rerenderCatSection();
  }

  async function onSaveCategories() {
    const tx = currentEditTx();
    if (!tx || !editorState) return;

    const single = editorState.catRows.length === 1;
    const fractions = {};
    for (const row of editorState.catRows) {
      if (!row.categoryId) return; // guarded by disabled button; defensive no-op
      fractions[row.categoryId] = (single ? 100 : row.percent) / 100;
    }

    const btn = els.tableWrap.querySelector(".txn-save-categories");
    if (btn) {
      btn.disabled = true;
      btn.textContent = "Saving…";
    }
    const applyToAll = single && editorState.applyToAll;
    const body = applyToAll ? { categories: fractions, apply_to_all: true } : { categories: fractions };
    try {
      const updated = await api.patchTransaction(tx.id, body);
      if (applyToAll) {
        // Other rows on this page may have changed too — reload so they show it.
        showNotice(appliedToAllMessage(updated.applied_to_count || 0));
        loadPage({ keepNotice: true });
        return;
      }
      editorState.catError = null;
      applyUpdatedTransaction(updated);
    } catch (err) {
      editorState.catError = categoryErrorMessage(err);
      if (err.status === 422) await dropStaleCategories();
      rerenderCatSection();
    }
  }

  // The API's 422 text ("unknown category ids: [4]") is validation jargon;
  // say what happened in plain words instead.
  function categoryErrorMessage(err) {
    if (err.status === 422 && /unknown category/i.test(err.detail || "")) {
      return "One of those categories was removed, so it can't be applied. Pick another and try again.";
    }
    return err.detail || "Couldn't save that split.";
  }

  // A category deleted elsewhere is still in this component's list — refresh
  // it and clear any selection that no longer exists so a retry can succeed.
  async function dropStaleCategories() {
    try {
      categories = (await api.listCategories()) || [];
    } catch {
      return;
    }
    if (!editorState) return;
    const known = new Set(categories.map((c) => String(c.id)));
    for (const row of editorState.catRows) {
      if (!known.has(String(row.categoryId))) row.categoryId = "";
    }
  }

  function appliedToAllMessage(count) {
    if (count === 0) return "Done — future ones will follow.";
    const noun = count === 1 ? "other transaction" : "other transactions";
    return `Done — ${count} ${noun} updated, and future ones will follow.`;
  }

  // ------------------------------ editor: adjustment ------------------------------

  function adjustmentCandidateHtml(c) {
    const selected = String(editorState.adjustment.selectedId) === String(c.id);
    return `
      <button type="button" class="txn-adjustment-candidate${selected ? " is-selected" : ""}"
        data-candidate-id="${esc(c.id)}" aria-pressed="${selected ? "true" : "false"}">
        <span class="txn-adjustment-cand-date u-tabular">${esc(formatDate(c.purchased_on))}</span>
        <span class="txn-adjustment-cand-main">
          <span class="txn-adjustment-cand-account">${esc(accountLabel(c.account_display_name))}</span>
          <span class="txn-adjustment-cand-desc">${esc(c.description || "")}</span>
        </span>
        ${KIND_CHIPS[c.kind] || ""}
        <span class="txn-adjustment-cand-amount u-tabular">${esc(c.amount_display)}</span>
      </button>
    `;
  }

  function linkedAdjustmentHtml(tx) {
    const u = editorState.unlink;
    const name = (KIND_NAMES[tx.transfer_kind] || "Transfer").toLowerCase();
    let actions;
    if (u.busy) {
      actions = '<span class="txn-adjustment-hint">Unlinking…</span>';
    } else if (u.confirming) {
      actions = `
        <span class="txn-adjustment-hint">Both sides will count as spending or income again, and won't be linked automatically.</span>
        <button type="button" class="btn btn-ghost txn-unlink-confirm">Unlink</button>
        <button type="button" class="btn btn-quiet txn-unlink-cancel">Keep</button>
      `;
    } else {
      actions = '<button type="button" class="btn btn-quiet txn-unlink-start">Unlink</button>';
    }
    return `
      <p class="txn-adjustment-hint">Linked as a ${name} — not counted in spending or income.</p>
      ${otherSideHtml(tx)}
      <div class="txn-adjustment-actions">${actions}</div>
      ${u.error ? `<p class="field-error">${esc(u.error)}</p>` : ""}
    `;
  }

  // The other leg of a linked row, in the same layout as a match in the
  // picker, so "is this right?" can be answered at a glance.
  function otherSideHtml(tx) {
    const p = editorState.pair;
    if (p.status === "loading" || p.status === "idle") {
      return '<p class="txn-adjustment-hint">Loading the other side…</p>';
    }
    if (p.status === "error") return `<p class="field-error">${esc(p.error)}</p>`;
    const pair = p.data;
    const other = pair.debit.id === tx.id ? pair.credit : pair.debit;
    const who = pair.matched_by === "rule" ? "Linked automatically when your bank synced." : "Linked by you.";
    return `
      <p class="txn-adjustment-linked-label">Linked to</p>
      <div class="txn-adjustment-candidates">
        <div class="txn-adjustment-candidate txn-adjustment-linked">
          <span class="txn-adjustment-cand-date u-tabular">${esc(formatDate(other.purchased_on))}</span>
          <span class="txn-adjustment-cand-main">
            <span class="txn-adjustment-cand-account">${esc(accountLabel(other.account_display_name))}</span>
            <span class="txn-adjustment-cand-desc">${esc(other.description || "")}</span>
          </span>
          ${KIND_CHIPS[pair.kind] || ""}
          <span class="txn-adjustment-cand-amount u-tabular">${esc(other.amount_display)}</span>
        </div>
      </div>
      <p class="txn-adjustment-hint">${who}</p>
    `;
  }

  // One flow for every kind: list what exactly cancels this transaction out.
  // The server says what each match would become (transfer, refund, credit).
  function adjustmentSectionHtml(tx) {
    const t = editorState.adjustment;
    const linked = tx && tx.transfer_id != null;
    // tx.amount_display verbatim — the UI never derives a figure like "+$14.02".
    const cancels = tx ? `what cancels out ${esc(tx.amount_display)}` : "the other side";
    let body = "";
    if (linked) {
      body = linkedAdjustmentHtml(tx);
    } else if (t.status === "idle") {
      body = `
        <p class="txn-adjustment-hint">A card payment, a transfer, or a refund? Link it to its other side — the same amount moving the opposite way — so it's never counted twice.</p>
        <div class="txn-adjustment-actions">
          <button type="button" class="btn btn-ghost txn-adjustment-start">${ICON_TRANSFER}Find its other side</button>
        </div>
      `;
    } else if (t.status === "loading") {
      body = `<p class="txn-adjustment-hint">Looking for ${cancels}…</p>`;
    } else if (t.status === "error") {
      body = `
        <p class="field-error">${esc(t.error)}</p>
        <button type="button" class="btn btn-quiet txn-adjustment-cancel">Never mind</button>
      `;
    } else if (t.candidates.length === 0) {
      body = `
        <p class="txn-adjustment-hint">Nothing matches ${cancels} yet. The other side may not have posted, or that account isn't linked.</p>
        <button type="button" class="btn btn-quiet txn-adjustment-cancel">Never mind</button>
      `;
    } else {
      const choice = t.candidates.find((c) => String(c.id) === String(t.selectedId));
      const linkLabel = t.saving
        ? "Linking…"
        : !choice
          ? "Choose one above"
          : `Link as ${(KIND_NAMES[choice.kind] || "Transfer").toLowerCase()}`;
      const count = t.candidates.length === 1 ? "One match" : `${t.candidates.length} matches`;
      body = `
        <p class="txn-adjustment-hint">${count} for ${cancels}, closest date first. In another of your accounts it's a transfer; in this account, a refund or credit.</p>
        <div class="txn-adjustment-candidates">${t.candidates.map(adjustmentCandidateHtml).join("")}</div>
        ${t.error ? `<p class="field-error">${esc(t.error)}</p>` : ""}
        <div class="txn-adjustment-actions">
          <button type="button" class="btn btn-primary txn-adjustment-link" ${choice && !t.saving ? "" : "disabled"}>${linkLabel}</button>
          <button type="button" class="btn btn-quiet txn-adjustment-cancel" ${t.saving ? "disabled" : ""}>Never mind</button>
        </div>
      `;
    }
    const title = linked
      ? KIND_NAMES[tx.transfer_kind] || "Transfer"
      : "Link to its other side";
    return `
      <div class="txn-section-head">
        <p class="txn-section-title">${title}</p>
      </div>
      ${body}
    `;
  }

  function rerenderAdjustmentSection() {
    const el = els.tableWrap.querySelector(".txn-adjustment-section");
    if (el && editorState) el.innerHTML = adjustmentSectionHtml(currentEditTx());
    resizeEditor();
  }

  async function onAdjustmentStart() {
    const tx = currentEditTx();
    if (!tx) return;
    const txId = tx.id;
    const picker = { type: null, status: "loading", candidates: [], selectedId: null, error: null, saving: false };
    editorState.adjustment = picker;
    rerenderAdjustmentSection();
    try {
      // Only the exact opposite amount, in any account (the server enforces
      // it), each with the kind linking it would make.
      const matches = await api.adjustmentCandidates(txId);
      if (!editorState || editorState.adjustment !== picker) return; // picker closed meanwhile
      picker.status = "ready";
      picker.candidates = [...(matches || [])].sort((a, b) => daysApart(a.purchased_on, tx.purchased_on) - daysApart(b.purchased_on, tx.purchased_on));
    } catch (err) {
      if (!editorState || editorState.adjustment !== picker) return;
      picker.status = "error";
      picker.error = err.detail || "Couldn't look for the other side.";
    }
    rerenderAdjustmentSection();
  }

  function onAdjustmentCancel() {
    editorState.adjustment = { type: null, status: "idle", candidates: [], selectedId: null, error: null, saving: false };
    rerenderAdjustmentSection();
  }

  function onPickCandidate(el) {
    editorState.adjustment.selectedId = el.dataset.candidateId;
    editorState.adjustment.error = null;
    rerenderAdjustmentSection();
  }

  async function onAdjustmentLink() {
    const tx = currentEditTx();
    const t = editorState && editorState.adjustment;
    const choice = t && t.candidates.find((c) => String(c.id) === String(t.selectedId));
    if (!tx || !choice || t.saving) return;
    t.saving = true;
    rerenderAdjustmentSection();
    try {
      await api.createAdjustment(tx.id, choice.id);
      // Scoped to one account, a transfer keeps showing just this side.
      const scoped = Boolean(accountId || state.accountId);
      showNotice(choice.kind === "transfer" && scoped
        ? "Marked as a transfer. It stays in each account's list but isn't counted in spending or income."
        : `Linked as a ${KIND_NAMES[choice.kind].toLowerCase()} — the pair now shows as one tile that nets to zero.`);
      loadPage({ keepNotice: true });
      if (onAdjustmentsChanged) onAdjustmentsChanged();
    } catch (err) {
      if (!editorState || editorState.txId !== tx.id) return;
      t.saving = false;
      t.error = err.detail || "Couldn't link those two.";
      rerenderAdjustmentSection();
    }
  }

  function setUnlink(patch) {
    Object.assign(editorState.unlink, patch);
    rerenderAdjustmentSection();
  }

  async function onUnlinkConfirm() {
    const tx = currentEditTx();
    if (!tx || tx.transfer_id == null || editorState.unlink.busy) return;
    setUnlink({ busy: true, error: null });
    try {
      await api.deleteAdjustment(tx.transfer_id);
      showNotice("Unlinked. Both sides count as spending or income again.");
      loadPage({ keepNotice: true });
      if (onAdjustmentsChanged) onAdjustmentsChanged();
    } catch (err) {
      if (!editorState || editorState.txId !== tx.id) return;
      setUnlink({ busy: false, confirming: false, error: err.detail || "Couldn't unlink that pair." });
    }
  }

  // -------------------------------- editor: tags --------------------------------

  function tagsSectionHtml(tx) {
    const chips = tags
      .slice()
      .sort(byName)
      .map((t) => {
        const active = editorState.tagIds.has(String(t.id));
        return `<button type="button" class="chip txn-tag-toggle${active ? " chip-accent" : ""}" data-tag-id="${esc(t.id)}">${esc(t.name)}</button>`;
      })
      .join("");

    return `
      <div class="txn-section-head">
        <p class="txn-section-title">Tags</p>
      </div>
      <div class="txn-tag-chips">${chips || '<p class="txn-cat-empty">No tags yet.</p>'}</div>
      <div class="txn-add-tag-row">
        <input type="text" class="input txn-new-tag-input" placeholder="New tag…" aria-label="New tag name" />
        <button type="button" class="btn btn-ghost txn-add-tag-btn">${ICON_PLUS}<span>Add</span></button>
      </div>
      ${editorState.tagError ? `<p class="field-error">${esc(editorState.tagError)}</p>` : ""}
      <button type="button" class="btn btn-primary txn-save-tags">Save tags</button>
    `;
  }

  function rerenderTagSection() {
    const tx = currentEditTx();
    const el = els.tableWrap.querySelector(".txn-tag-section");
    if (el && tx) el.innerHTML = tagsSectionHtml(tx);
    resizeEditor();
  }

  function onToggleTag(el) {
    const id = el.dataset.tagId;
    if (editorState.tagIds.has(id)) {
      editorState.tagIds.delete(id);
      el.classList.remove("chip-accent");
    } else {
      editorState.tagIds.add(id);
      el.classList.add("chip-accent");
    }
  }

  async function onAddTag() {
    if (!editorState) return;
    const input = els.tableWrap.querySelector(".txn-new-tag-input");
    const name = input ? input.value.trim() : "";
    if (!name) return;
    try {
      const created = await api.createTag(name);
      tags.push(created);
      editorState.tagIds.add(String(created.id));
      editorState.tagError = null;
      rerenderTagSection();
    } catch (err) {
      editorState.tagError = err.detail || "Couldn't create that tag.";
      rerenderTagSection();
    }
  }

  async function onSaveTags() {
    const tx = currentEditTx();
    if (!tx || !editorState) return;

    const btn = els.tableWrap.querySelector(".txn-save-tags");
    if (btn) {
      btn.disabled = true;
      btn.textContent = "Saving…";
    }
    try {
      const updated = await api.patchTransaction(tx.id, { tags: Array.from(editorState.tagIds) });
      editorState.tagError = null;
      applyUpdatedTransaction(updated);
    } catch (err) {
      editorState.tagError = err.detail || "Couldn't save those tags.";
      rerenderTagSection();
    }
  }

  // ------------------------------- shared: apply -------------------------------

  function applyUpdatedTransaction(updated) {
    // Merge rather than replace: keeps list-only fields (like `kind`) on a
    // top-level row, and a pair tile's leg is updated where it lives.
    for (const item of rows) {
      if (item.kind === "pair") {
        const legIdx = item.legs.findIndex((l) => l.id === updated.id);
        if (legIdx !== -1) item.legs[legIdx] = { ...item.legs[legIdx], ...updated };
      } else if (item.id === updated.id) {
        Object.assign(item, updated);
      }
    }

    const rowTr = findRowTr(updated.id);
    if (rowTr) {
      const catCell = rowTr.querySelector(".txn-cat-cell");
      const tagCell = rowTr.querySelector(".txn-tag-cell");
      if (catCell) catCell.innerHTML = categoryChipsMarkup(updated);
      if (tagCell) tagCell.innerHTML = tagChipsMarkup(updated);
    }

    if (editorState && editorState.txId === updated.id) {
      // a category/tag save shouldn't reset an open transfer picker or unlink confirm
      const { adjustment, unlink } = editorState;
      editorState = buildInitialEditorState(updated);
      editorState.adjustment = adjustment;
      editorState.unlink = unlink;
      rerenderCatSection();
      rerenderTagSection();
    }
  }

  // ------------------------------- delegated events -------------------------------

  function handleTableWrapClick(e) {
    const th = e.target.closest("th.is-sortable");
    if (th) {
      handleSortClick(th.dataset.sort);
      return;
    }

    const retryBtn = e.target.closest(".txn-retry");
    if (retryBtn) {
      loadPage();
      return;
    }

    const addSplit = e.target.closest(".txn-add-split");
    if (addSplit) {
      onAddSplit();
      return;
    }
    const removeSplit = e.target.closest(".txn-remove-split");
    if (removeSplit) {
      onRemoveSplit(removeSplit);
      return;
    }
    const saveCat = e.target.closest(".txn-save-categories");
    if (saveCat) {
      onSaveCategories();
      return;
    }

    const tagToggle = e.target.closest(".txn-tag-toggle");
    if (tagToggle) {
      onToggleTag(tagToggle);
      return;
    }
    const addTagBtn = e.target.closest(".txn-add-tag-btn");
    if (addTagBtn) {
      onAddTag();
      return;
    }
    const saveTags = e.target.closest(".txn-save-tags");
    if (saveTags) {
      onSaveTags();
      return;
    }

    if (e.target.closest(".txn-adjustment-start")) {
      onAdjustmentStart();
      return;
    }
    if (e.target.closest(".txn-adjustment-cancel")) {
      onAdjustmentCancel();
      return;
    }
    const candidate = e.target.closest(".txn-adjustment-candidate");
    if (candidate) {
      onPickCandidate(candidate);
      return;
    }
    if (e.target.closest(".txn-adjustment-link")) {
      onAdjustmentLink();
      return;
    }
    if (e.target.closest(".txn-unlink-start")) {
      setUnlink({ confirming: true, error: null });
      return;
    }
    if (e.target.closest(".txn-unlink-cancel")) {
      setUnlink({ confirming: false });
      return;
    }
    if (e.target.closest(".txn-unlink-confirm")) {
      onUnlinkConfirm();
      return;
    }

    const groupRow = e.target.closest("tr.txn-group-row");
    if (groupRow) {
      toggleGroup(groupRow);
      return;
    }

    const row = e.target.closest("tr.txn-row");
    if (row) {
      toggleRow(row);
    }
  }

  function handleSortClick(field) {
    if (state.sort === field) {
      state.order = state.order === "asc" ? "desc" : "asc";
    } else {
      state.sort = field;
      state.order = field === "description" ? "asc" : "desc";
    }
    state.offset = 0;
    loadPage();
  }

  function handleTableWrapChange(e) {
    const headSelect = e.target.closest(".txn-head-select");
    if (headSelect) {
      onCategoryHeadChange(headSelect);
      return;
    }
    const scope = e.target.closest(".txn-scope-input");
    if (scope) {
      editorState.applyToAll = scope.value === "all";
      rerenderCatSection();
      return;
    }
    const sel = e.target.closest(".txn-split-category");
    if (sel) {
      const row = sel.closest(".txn-split-row");
      const index = Number(row.dataset.index);
      editorState.catRows[index].categoryId = sel.value;
      editorState.catError = null;
      rerenderCatSection();
    }
  }

  function handleTableWrapInput(e) {
    const percentInput = e.target.closest(".txn-split-percent");
    if (percentInput) {
      const row = percentInput.closest(".txn-split-row");
      const index = Number(row.dataset.index);
      const val = Math.max(0, Math.min(100, Math.round(Number(percentInput.value) || 0)));
      editorState.catRows[index].percent = val;
      updateCatSaveState();
    }
  }

  function handleTableWrapKeydown(e) {
    if (e.key === "Enter" && e.target.classList.contains("txn-new-tag-input")) {
      e.preventDefault();
      onAddTag();
      return;
    }
    if ((e.key === "Enter" || e.key === " ") && e.target.matches("tr.txn-group-row")) {
      e.preventDefault();
      toggleGroup(e.target);
      return;
    }
    if ((e.key === "Enter" || e.key === " ") && e.target.matches("tr.txn-row")) {
      e.preventDefault();
      toggleRow(e.target);
    }
  }
}

// ----------------------------------- helpers -----------------------------------

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (ch) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]
  ));
}

// Calendar distance for "closest date first" — date math, not money math.
function daysApart(isoA, isoB) {
  return Math.abs(Date.parse(isoA) - Date.parse(isoB));
}

// Months travel as "YYYY-MM" strings, which compare correctly as text.
function pad2(n) {
  return String(n).padStart(2, "0");
}

function currentMonth() {
  const now = new Date();
  return `${now.getFullYear()}-${pad2(now.getMonth() + 1)}`;
}

function shiftMonth(month, delta) {
  const [y, m] = month.split("-").map(Number);
  const d = new Date(y, m - 1 + delta, 1);
  return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}`;
}

// Inclusive first and last day, matching the API's start/end filters.
function monthRange(month) {
  const [y, m] = month.split("-").map(Number);
  const lastDay = new Date(y, m, 0).getDate();
  return { start: `${month}-01`, end: `${month}-${pad2(lastDay)}` };
}

function monthLabel(month) {
  const [y, m] = month.split("-").map(Number);
  return new Date(y, m - 1, 1).toLocaleDateString(undefined, { month: "long", year: "numeric" });
}

function formatDate(isoDate) {
  if (!isoDate) return "";
  const [y, m, d] = isoDate.split("-").map(Number);
  if (!y || !m || !d) return isoDate;
  const date = new Date(y, m - 1, d);
  return date.toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
}
