// BlitZave — Recurring (#/recurring). One calm sentence, the month ahead as a
// line with a dot for each charge, then the charges that come back on their
// own: what, how often, how much. A row opens in place to list every time it
// was charged, with one quiet line when its price changed. Charges that have
// stopped sit below, quieter. Never a count, never an alarm.
//
// Money rule: every figure is a *_display string straight from the API.

// Versioned import: recurring() is newer than the api.js an open tab may
// still hold (LESSONS.md 13).
import * as api from "../api.js?v=recurring";
import { calmName, categoryIcon, chev, esc, foldId, longDate, shortDate, tile, trouble } from "../ui.js";

const DAY = 24 * 60 * 60 * 1000;
const AHEAD = 31; // days on the line

const dateOf = (iso) => {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d);
};
const monthName = (iso) => dateOf(iso).toLocaleDateString(undefined, { month: "long" });

/** An icon from the merchant's own words; the plain "comes back" arrows when
 * they don't say what it is. */
function glyph(merchant) {
  const found = categoryIcon(merchant);
  return found === "tag" ? "repeat" : found;
}

// ------------------------------ The month ahead ------------------------------

/** The charges due in the next month, soonest first. */
function comingNext(active) {
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  return active
    .filter((s) => s.next_on)
    .map((s) => ({ ...s, in: Math.round((dateOf(s.next_on) - today) / DAY) }))
    .filter((s) => s.in >= 0 && s.in <= AHEAD)
    .sort((a, b) => a.in - b.in);
}

function ahead(next) {
  if (!next.length) return "";
  // Charges that land close together would write their dates over each other:
  // the first of them says it, and picking a dot always names the day.
  let last = -Infinity;
  const dots = next.map((s, i) => {
    const x = (s.in / AHEAD) * 100;
    const date = x > 9 && x - last > 8 ? ((last = x), `<span class="ahead-date">${shortDate(s.next_on)}</span>`) : "";
    return `<button type="button" class="ahead-dot${i ? "" : " is-on"}" style="--x: ${x.toFixed(2)}"
      aria-label="${esc(`${calmName(s.merchant)}, ${s.amount_display}, ${longDate(s.next_on)}`)}">${date}</button>`;
  });
  return `
    <div class="card ahead" role="group" aria-label="The month ahead">
      <span class="ahead-tag" aria-hidden="true"></span>
      <span class="ahead-rail"></span><span class="ahead-now">Today</span>${dots.join("")}
    </div>`;
}

function wireAhead(page, next) {
  const box = page.querySelector(".ahead");
  if (!box) return;
  const tag = box.querySelector(".ahead-tag");
  const dots = [...box.querySelectorAll(".ahead-dot")];
  const show = (i) => {
    const s = next[i];
    dots.forEach((dot, n) => dot.classList.toggle("is-on", n === i));
    tag.style.setProperty("--x", dots[i].style.getPropertyValue("--x"));
    tag.innerHTML = `<b>${esc(calmName(s.merchant))}</b> <span class="num">${esc(s.amount_display)}</span> <span class="ahead-on">${shortDate(s.next_on)}</span>`;
  };
  dots.forEach((dot, i) => {
    ["pointerenter", "focus", "click"].forEach((type) => dot.addEventListener(type, () => show(i)));
  });
  show(0);
}

// ---------------------------------- Rows ----------------------------------

function row(s) {
  const id = foldId();
  const c = s.price_change;
  const note = s.active
    ? [s.every_display, s.next_on ? `next ${shortDate(s.next_on)}` : ""].filter(Boolean).join(", ")
    : `Last charged ${shortDate(s.last_on)}`;
  return `
    <li class="budget rec${s.active ? "" : " is-stopped"}">
      <button type="button" class="rec-line" aria-expanded="false" aria-controls="${id}" data-fold>
        ${tile(glyph(s.merchant))}
        <span class="name"><span class="t">${esc(calmName(s.merchant))}</span><small>${esc(note)}</small></span>
        <span class="amt num">${s.active ? esc(s.amount_display) : ""}</span>${chev}
      </button>
      <div class="fold" id="${id}"><div class="in">
        ${c ? `<p class="rec-change rise">Went from ${esc(c.from_display)} to ${esc(c.to_display)} in ${monthName(c.on)}.</p>` : ""}
        <ul class="rec-more">${s.charges
          .map(
            (charge, i) =>
              `<li class="num rise" style="--n: ${Math.min(i, 12)}"><span>${esc(chargeDate(charge.purchased_on))}</span><b>${esc(charge.amount_display)}</b></li>`,
          )
          .join("")}</ul>
      </div></div>
    </li>`;
}

/** This year's charges by day and month; older ones say their year too. */
function chargeDate(iso) {
  const date = dateOf(iso);
  const thisYear = date.getFullYear() === new Date().getFullYear();
  return date.toLocaleDateString(undefined, { month: "short", day: "numeric", ...(thisYear ? {} : { year: "numeric" }) });
}

const list = (rows) => `<ul class="card rec-list">${rows.map(row).join("")}</ul>`;

function draw(root, data) {
  const active = data.series.filter((s) => s.active);
  const stopped = data.series.filter((s) => !s.active);
  const next = comingNext(active);
  if (!data.series.length) {
    root.innerHTML = `
      <div class="card empty-state">
        <p class="empty-state-title">Nothing repeats yet</p>
        <p class="empty-state-body">Charges that come at a steady rhythm show up here.</p>
      </div>`;
    return;
  }

  // Less than about a year of history: yearly charges can't have shown up twice.
  const yearAgo = new Date();
  yearAgo.setFullYear(yearAgo.getFullYear() - 1);
  const short = data.history_from && dateOf(data.history_from) > yearAgo;
  root.innerHTML = `
    ${active.length ? `<p class="lede">About <b class="num">${esc(data.monthly_display)}</b> a month in charges that repeat.</p>${ahead(next)}${list(active)}` : ""}
    ${stopped.length ? `<h2 class="h2">Stopped</h2>${list(stopped)}` : ""}
    ${short ? `<p class="fine">BlitZave has your charges since ${longDate(data.history_from)}, so yearly ones won't show yet.</p>` : ""}`;
  wireAhead(root, next);
}

export async function render(root) {
  root.innerHTML = `<div class="skeleton skeleton-text" style="max-width: 420px; height: 32px"></div>`;
  try {
    draw(root, await api.recurring());
  } catch (err) {
    trouble(root, "Recurring didn't load", err, () => render(root));
  }
}
