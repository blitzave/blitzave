// BlitZave — the Totals view of the categories page (#/categories?view=totals).
// What each goal, category and tag adds up to: goals first, then spending,
// then what came in. A row opens into its months, and each month links to its
// transactions.
//
// Every figure is a *_display string from GET /api/categories/totals and
// GET /api/tags/summary, and a bar's length is the engine's `bar`
// (refine/totals.py). This file picks the dates to ask for, and lays it out.

import * as api from "../api.js?v=totals";

const PERIODS = [
  { key: "month", label: "This month", months: 1 },
  { key: "3-months", label: "Last 3 months", months: 3 },
  { key: "year", label: "This year", months: null },
];
const USUAL_PERIOD = "3-months";

const ICON_CHEVRON_DOWN = `
  <svg class="quiet-categories-icon" viewBox="0 0 24 24" aria-hidden="true">
    <path d="M6 9l6 6 6-6" />
  </svg>
`;

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (ch) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]
  ));
}

// ------------------------------- Dates -------------------------------

function iso(date) {
  const pad = (n) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

/** The period's first day through today. Three months is this one and the two before it. */
function dates(period) {
  const today = new Date();
  const start = period.months
    ? new Date(today.getFullYear(), today.getMonth() - period.months + 1, 1)
    : new Date(today.getFullYear(), 0, 1);
  return { start: iso(start), end: iso(today) };
}

/** "2026-12" or "2026-12-13", said the user's way. */
function say(day, options) {
  const [year, month, date = 1] = day.split("-").map(Number);
  return new Date(year, month - 1, date).toLocaleDateString(undefined, options);
}

function monthLabel(month) {
  return say(month, { month: "long", year: "numeric" });
}

function dayLabel(day) {
  return say(day, { month: "short", day: "numeric", year: "numeric" });
}

// ------------------------------- The page -------------------------------

export function renderCategoryTotals(root, { period: wanted } = {}) {
  const period = PERIODS.find((p) => p.key === wanted) || PERIODS.find((p) => p.key === USUAL_PERIOD);
  root.innerHTML = `
    <div class="tracker-header">
      <div>
        <h2 class="section-title">What it adds up to</h2>
        <p class="tracker-lede">Refunds make a total smaller. Open a row to see its months.</p>
      </div>
      <nav class="totals-switch" aria-label="Period">
        ${PERIODS.map((p) => `<a href="#/categories?view=totals&amp;period=${p.key}"${p === period ? ' aria-current="true"' : ""}>${p.label}</a>`).join("")}
      </nav>
    </div>
    <div class="totals-cards" aria-live="polite">
      <div class="card totals-card" aria-label="Loading totals">
        ${'<span class="skeleton skeleton-text"></span>'.repeat(4)}
      </div>
    </div>
  `;
  load(root.querySelector(".totals-cards"), period);
}

async function load(cards, period) {
  const { start, end } = dates(period);
  try {
    const [totals, tags] = await Promise.all([api.categoryTotals(start, end), api.tagSummary()]);
    cards.innerHTML = cardsHtml(totals, tags);
  } catch (err) {
    cards.innerHTML = `
      <div class="card empty-state">
        <p class="empty-state-title">Couldn't add these up</p>
        <p class="empty-state-body">${escapeHtml(typeof err.detail === "string" ? err.detail : "Try again in a moment.")}</p>
        <button type="button" class="btn btn-ghost">Try again</button>
      </div>`;
    cards.querySelector("button").addEventListener("click", () => load(cards, period));
  }
}

function cardsHtml({ goals, spending, income }, tags) {
  const went = [
    group("Goals and savings", goals, "goals"),
    group("Spending", spending, "spending"),
  ].join("");
  return [
    card("Where it went", "", went || '<p class="totals-quiet">Nothing yet in this period.</p>'),
    income.rows.length ? card("What came in", "", group("", income, "plain")) : "",
    tags.length
      ? card("Tags", "Each over its own dates, whatever the period above.", group("", { rows: tags }, "tags"))
      : "",
  ].join("");
}

function card(title, note, body) {
  return `
    <section class="card totals-card">
      <h3 class="totals-title">${title}</h3>
      ${note ? `<p class="totals-note">${note}</p>` : ""}
      ${body}
    </section>
  `;
}

function group(label, { rows, total_display: total }, look) {
  if (!rows.length) return "";
  const head = label
    ? `<p class="totals-group-label"><span>${label}</span><span class="u-tabular">${escapeHtml(total)}</span></p>`
    : "";
  return `<div class="totals-group is-${look}">${head}${rows.map((r) => rowHtml(r, look)).join("")}</div>`;
}

function rowHtml(row, look) {
  const bar = look === "plain"
    ? ""
    : `<span class="totals-bar" aria-hidden="true">${row.bar > 0 ? `<span style="width:${row.bar * 100}%"></span>` : ""}</span>`;
  const about = look === "tags"
    ? `<span class="totals-about">${row.count === 1 ? "1 transaction" : `${row.count} transactions`} · ${
        row.first_on === row.last_on ? dayLabel(row.last_on) : `${dayLabel(row.first_on)} – ${dayLabel(row.last_on)}`}</span>`
    : "";
  return `
    <details class="totals-row">
      <summary>
        <span class="totals-name"><span>${escapeHtml(row.name)}</span>${about}</span>
        ${bar}
        <span class="totals-amount u-tabular">${escapeHtml(row.total_display)}</span>
        ${ICON_CHEVRON_DOWN}
      </summary>
      <ul class="totals-months">
        ${row.months.map((m) => `
          <li><a class="link" href="${transactionsHref(row, m.month)}">${monthLabel(m.month)}</a>
            <span class="u-tabular">${escapeHtml(m.total_display)}</span></li>`).join("")}
      </ul>
    </details>
  `;
}

function transactionsHref(row, month) {
  const link = new URLSearchParams({ month });
  if (row.category_id) link.set("category", row.category_id);
  if (row.account_id) link.set("account", row.account_id);
  if (row.tag_id) link.set("tag", row.tag_id);
  return `#/transactions?${escapeHtml(link.toString())}`;
}
