// BlitZave — the Totals view of Categories (#/categories?view=totals): what
// each goal, category and tag adds up to over a month, three, or the year.
// Set aside first, then spent, then what came in. A row opens into its months,
// and each month links to its transactions.
//
// Changing the period keeps every name's row: bars and figures move to their
// new values, and rows trade places instead of being written again.
//
// Every figure is a *_display string from GET /api/categories/totals and
// GET /api/tags/summary, and a bar's length is the engine's `bar`
// (refine/totals.py). This file picks the dates to ask for, and lays it out.

import * as api from "../api.js?v=totals";
import { chev, esc, flip, foldId, onSegments, roll, segments, setRoll, trouble } from "../ui.js";
import { monthBeside, monthName, thisMonth } from "./months.js";

const PERIODS = [
  ["month", "This month"],
  ["3-months", "Last 3 months"],
  ["year", "This year"],
];
const USUAL = "3-months";
const GROUPS = [
  ["goals", "Set aside"],
  ["spending", "Spent"],
  ["income", "Came in"],
];

/** The period's first day through today. Three months is this one and the two before it. */
function dates(period) {
  const month = thisMonth();
  const first = { month, "3-months": monthBeside(month, -2), year: `${month.slice(0, 4)}-01` }[period];
  return { start: `${first}-01`, end: new Date().toLocaleDateString("en-CA") }; // en-CA writes 2026-12-27
}

const dayName = (iso) => {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
};

export function mountTotals(root, { period: wanted } = {}) {
  let period = PERIODS.some(([key]) => key === wanted) ? wanted : USUAL;
  let turn = 0;
  root.querySelector(".tools").insertAdjacentHTML("beforeend", segments("period", "Period", PERIODS, period));
  const box = root.querySelector("[data-view]");
  box.innerHTML = `
    <div class="totals-list">${GROUPS.map(
      ([key, title]) => `
      <section class="card totals" data-group="${key}" data-flip="totals-${key}" hidden><div class="total-head"><h2>${title}</h2>${roll("$0.00")}</div><div class="total-rows"></div></section>`,
    ).join("")}
      <section class="card totals" data-group="tags" data-flip="totals-tags" hidden><div class="total-head"><h2>Tags</h2></div><p class="total-note">Each over its own dates, whatever the period above.</p><div class="total-rows"></div></section>
      <div class="card none" data-nothing hidden><strong>Nothing yet in this period</strong>It fills in as transactions arrive.</div>
      <div class="skeleton" style="height: 300px"></div></div>`;
  onSegments(root, "period", (next) => {
    period = next;
    history.replaceState(null, "", `#/categories?view=totals&period=${next}`);
    load();
  });
  load();

  async function load() {
    const mine = ++turn;
    const { start, end } = dates(period);
    let totals;
    let tags;
    try {
      [totals, tags] = await Promise.all([api.categoryTotals(start, end), api.tagSummary()]);
    } catch (err) {
      if (mine === turn) trouble(box, "Couldn't add these up", err, () => mountAgain());
      return;
    }
    if (mine !== turn) return;
    const first = box.querySelector(".skeleton");
    first?.remove();
    const show = () => {
      GROUPS.forEach(([key]) => fill(box.querySelector(`[data-group="${key}"]`), totals[key]));
      fill(box.querySelector('[data-group="tags"]'), { rows: tags });
      box.querySelector("[data-nothing]").hidden = Boolean(box.querySelector(".totals:not([hidden])"));
    };
    if (first) show();
    else flip(box, show);
  }

  function mountAgain() {
    root.querySelector('[data-seg="period"]').remove();
    mountTotals(root, { period });
  }
}

const keyOf = (row) => `${row.category_id ? "c" : row.account_id ? "a" : row.tag_id ? "t" : "n"}${row.category_id || row.account_id || row.tag_id || row.name}`;

function fill(card, { rows, total_display: total }) {
  card.hidden = !rows.length;
  if (total) setRoll(card.querySelector(".total-head .roll"), total);
  const list = card.querySelector(".total-rows");
  const there = new Map([...list.children].map((el) => [el.dataset.key, el]));
  rows.forEach((row, i) => {
    const key = keyOf(row);
    let el = there.get(key);
    if (!el) {
      list.insertAdjacentHTML("beforeend", rowMarkup(row, key));
      el = list.lastElementChild;
    }
    there.delete(key);
    // Order, not a move in the page: a moved element would lose its glide.
    el.style.order = i;
    el.querySelector(".meter > b")?.style.setProperty("--v", ((row.bar || 0) * 100).toFixed(1));
    setRoll(el.querySelector(".total .roll"), row.total_display);
    el.querySelector(".total-months").innerHTML = row.months
      .map((m) => `<li><a class="link" href="${href(row, m.month)}">${esc(monthName(m.month))}</a><span class="num">${esc(m.total_display)}</span></li>`)
      .join("");
  });
  there.forEach((el) => el.remove());
}

function rowMarkup(row, key) {
  const id = foldId();
  const span = row.first_on && (row.first_on === row.last_on ? dayName(row.last_on) : `${dayName(row.first_on)} to ${dayName(row.last_on)}`);
  const about = row.count ? `<small>${row.count === 1 ? "1 transaction" : `${row.count} transactions`}, ${span}</small>` : "";
  return `
    <div class="total-row" data-key="${esc(key)}" data-flip="sum-${esc(key)}">
      <button type="button" class="total${row.count ? " is-tag" : ""}" aria-expanded="false" aria-controls="${id}" data-fold>
        <span class="name">${esc(row.name)}${about}</span>${row.count ? "" : `<span class="meter" aria-hidden="true"><b style="--v: 0"></b></span>`}${roll(row.total_display)}${chev}</button>
      <div class="fold" id="${id}"><div class="in"><ul class="total-months"></ul></div></div>
    </div>`;
}

function href(row, month) {
  const link = new URLSearchParams({ month });
  if (row.category_id) link.set("category", row.category_id);
  if (row.account_id) link.set("account", row.account_id);
  if (row.tag_id) link.set("tag", row.tag_id);
  return `#/transactions?${esc(link.toString())}`;
}
