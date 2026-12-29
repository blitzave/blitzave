// BlitZave — the Totals and Tags views of Categories.
//
// Totals (#/categories?view=totals): what each goal and category adds up to
// over a month, three, or the year. Set aside first, then spent, then what
// came in. A row opens into the tags inside it, and its months.
//
// Tags (#/categories?view=tags): what each tag adds up to over its own dates,
// so a trip is never cut in half. A row opens into where it was filed, and its
// months. A row can carry two tags, so tags have no total of their own.
//
// Each month links to its transactions. An opened category or tag has a chart
// of its months (trend-chart.js), asked for the first time it opens.
//
// Changing the period keeps every name's row: bars and figures move to their
// new values, and rows trade places instead of being written again.
//
// Every figure is a *_display string from GET /api/categories/totals and
// GET /api/tags/summary, and a bar's length is the engine's `bar`
// (refine/totals.py). This file picks the dates to ask for, and lays it out.

import * as api from "../api.js?v=trends";
import { chev, esc, flip, foldId, icon, onSegments, roll, segments, setRoll, trouble } from "../ui.js";
import { monthBeside, monthName, thisMonth } from "./months.js";
import { mountTrend, stackKey } from "./trend-chart.js";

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
      <div class="card none" data-nothing hidden><strong>Nothing yet in this period</strong>It fills in as transactions arrive.</div>
      <div class="skeleton" style="height: 300px"></div></div>`;
  onSegments(root, "period", (next) => {
    period = next;
    history.replaceState(null, "", `#/categories?view=totals&period=${next}`);
    load();
  });
  box.addEventListener("fold", chartRow);
  load();

  async function load() {
    const mine = ++turn;
    const { start, end } = dates(period);
    let totals;
    try {
      totals = await api.categoryTotals(start, end);
    } catch (err) {
      if (mine === turn) trouble(box, "Couldn't add these up", err, () => mountAgain());
      return;
    }
    if (mine !== turn) return;
    const first = box.querySelector(".skeleton");
    first?.remove();
    const show = () => {
      GROUPS.forEach(([key]) => fill(box.querySelector(`[data-group="${key}"]`), totals[key]));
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

export async function mountTags(root) {
  const box = root.querySelector("[data-view]");
  box.innerHTML = `<div class="skeleton" style="height: 300px"></div>`;
  let tags;
  try {
    tags = await api.tagSummary();
  } catch (err) {
    if (box.isConnected) trouble(box, "Couldn't add these up", err, () => mountTags(root));
    return;
  }
  if (!tags.length) {
    box.innerHTML = `
      <div class="card empty-state"><p class="empty-state-title">Tags group things your way</p>
        <p class="empty-state-body">A category says where money went. A tag gathers what belongs together: a trip, a project, a person. Open any transaction to add one.</p>
        <a class="btn btn-main lit" href="#/transactions">Open Transactions</a></div>`;
    return;
  }
  box.innerHTML = `
    <div class="totals-list"><section class="card totals" data-group="tags"><div class="total-head"><h2>Tags</h2></div>
      <p class="total-note">Each over its own dates. Something with two tags counts in both.</p><div class="total-rows"></div></section></div>`;
  box.querySelector(".totals").addEventListener("fold", chartRow);
  fill(box.querySelector(".totals"), { rows: tags });
}

/** The chart comes with the first opening. It's an extra: without it the row
 * still has every figure, so a failure leaves it out, to try again next time. */
async function chartRow(event) {
  const row = event.target.closest(".total-row");
  const box = row?.querySelector(".trend:not([data-asked])");
  if (!box || !event.detail.open) return;
  box.dataset.asked = "";
  try {
    const { category, tag } = row.dataset;
    mountTrend(box, await (tag ? api.tagTrend(tag) : api.categoryTrend(category)));
  } catch {
    delete box.dataset.asked;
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
    el.querySelector(".total-in").innerHTML = inside(row);
  });
  there.forEach((el) => el.remove());
}

/** What an opened row shows: what it's made of, when there is something to
 * say, then its months. */
function inside(row) {
  const parts = row.categories || row.tags || [];
  const made = parts.map(
    (p, i) => `<li><span class="made-of">${p.tag_id ? icon("tag", "ic-s") : stackKey(i)}${esc(p.name)}</span><span class="num">${esc(p.total_display)}</span></li>`,
  );
  return `${parts.length ? `<h3>${row.categories ? "Where it went" : "Tags in here"}</h3><ul class="total-lines">${made.join("")}</ul>` : ""}${calendar(row)}`;
}

/** The months as a calendar, a year at a time, oldest first: tap one for its transactions. */
function calendar(row) {
  const months = [...row.months].reverse(); // the engine's are newest first
  const years = [...new Set(months.map((m) => m.month.slice(0, 4)))];
  return years
    .map(
      (year) => `<h3>${year}</h3><div class="cal">${months
        .filter((m) => m.month.startsWith(year))
        .map((m) => `<a class="cal-month" href="${href(row, m.month)}" aria-label="${esc(`${monthName(m.month)}, ${m.total_display}. See its transactions`)}"><span>${esc(monthName(m.month, { month: "short" }))}</span><b class="num">${esc(m.total_display)}</b></a>`)
        .join("")}</div>`,
    )
    .join("");
}

function rowMarkup(row, key) {
  const id = foldId();
  const span = row.first_on && (row.first_on === row.last_on ? dayName(row.last_on) : `${dayName(row.first_on)} to ${dayName(row.last_on)}`);
  const about = row.count ? `<small>${row.count === 1 ? "1 transaction" : `${row.count} transactions`}, ${span}</small>` : "";
  return `
    <div class="total-row" data-key="${esc(key)}" data-flip="sum-${esc(key)}"${row.tag_id ? ` data-tag="${row.tag_id}"` : row.tags ? ` data-category="${row.category_id}"` : ""}>
      <button type="button" class="total${row.count ? " is-tag" : ""}" aria-expanded="false" aria-controls="${id}" data-fold>
        <span class="name">${esc(row.name)}${about}</span><span class="meter" aria-hidden="true"><b style="--v: 0"></b></span>${roll(row.total_display)}${chev}</button>
      <div class="fold" id="${id}"><div class="in">${row.tag_id || row.tags ? `<div class="trend" hidden></div>` : ""}<div class="total-in"></div></div></div>
    </div>`;
}

function href(row, month) {
  const link = new URLSearchParams({ month });
  if (row.category_id) link.set("category", row.category_id);
  if (row.account_id) link.set("account", row.account_id);
  if (row.tag_id) link.set("tag", row.tag_id);
  return `#/transactions?${esc(link.toString())}`;
}
