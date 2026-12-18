// BlitZave — recurring page.
// One calm sentence, then the charges that come back on their own: what, how
// often, how much. A price change gets one quiet line under its row. Charges
// that have stopped sit below, quieter. Never a count, never an alarm.
//
// Money rule: every figure is a *_display string straight from the API.
// Each row opens in place to list its charges; the dates and amounts come from the API.

// Versioned import: recurring() is newer than the api.js an open tab may
// still hold (LESSONS.md 13).
import * as api from "../api.js?v=recurring";

// "2026-09-03" → a local date, so the month and day never slip a day with the
// time zone.
function dateOf(iso) {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d);
}

function monthName(iso) {
  return dateOf(iso).toLocaleDateString(undefined, { month: "long" });
}

function shortDate(iso) {
  return dateOf(iso).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

const SVG_NS = "http://www.w3.org/2000/svg";

// The same chevron as the Transactions tiles; it turns when its row is open.
function chevron() {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("class", "recurring-chevron");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(SVG_NS, "path");
  path.setAttribute("d", "M6 9l6 6 6-6");
  svg.append(path);
  return svg;
}

// "2026-12-11" → "Dec 11, 2026", in the browser's locale.
function fullDate(iso) {
  return dateOf(iso).toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

// Every charge in the series, newest first, as the API sent them. Closed
// until its row is opened.
function chargeList(s, id) {
  const list = el("ul", "recurring-charges");
  list.id = id;
  list.hidden = true;
  for (const c of s.charges) {
    const item = el("li", "recurring-charge");
    item.append(el("span", "recurring-charge-date", fullDate(c.purchased_on)));
    item.append(el("span", "recurring-charge-amount", c.amount_display));
    list.append(item);
  }
  return list;
}

// The row's top line is a button that opens and closes the list of charges
// under it. Each row keeps its own state.
function disclosure(s, id, ...parts) {
  const button = el("button", "recurring-line");
  button.type = "button";
  button.setAttribute("aria-expanded", "false");
  button.setAttribute("aria-controls", id);
  button.append(...parts, chevron());
  const charges = chargeList(s, id);
  button.addEventListener("click", () => {
    const open = button.getAttribute("aria-expanded") !== "true";
    button.setAttribute("aria-expanded", String(open));
    charges.hidden = !open;
  });
  return { button, charges };
}

function activeRow(s, n) {
  const row = el("li", "recurring-row");
  const who = el("div", "recurring-who");
  who.append(el("span", "recurring-merchant", s.merchant), el("span", "recurring-every", s.every_display));
  const { button, charges } = disclosure(
    s,
    `recurring-charges-${n}`,
    who,
    el("span", "recurring-amount", s.amount_display),
  );
  row.append(button);
  if (s.price_change) {
    const c = s.price_change;
    row.append(
      el(
        "p",
        "recurring-change",
        `Went from ${c.from_display} to ${c.to_display} in ${monthName(c.on)}.`,
      ),
    );
  }
  row.append(charges);
  return row;
}

function stoppedRow(s, n) {
  const row = el("li", "recurring-row recurring-row--stopped");
  const { button, charges } = disclosure(
    s,
    `recurring-charges-${n}`,
    el("span", "recurring-merchant", s.merchant),
    el("span", "recurring-every", `Last charged ${shortDate(s.last_on)}`),
  );
  row.append(button, charges);
  return row;
}

function draw(root, data) {
  root.replaceChildren();
  const page = el("div", "recurring-page");
  const active = data.series.filter((s) => s.active);
  const stopped = data.series.filter((s) => !s.active);

  if (!active.length && !stopped.length) {
    page.append(
      el(
        "p",
        "recurring-empty",
        "Nothing repeats yet. Charges that come at a steady rhythm show up here.",
      ),
    );
    root.append(page);
    return;
  }

  if (active.length) {
    page.append(
      el("p", "recurring-lede", `About ${data.monthly_display} a month in charges that repeat.`),
    );
    const list = el("ul", "recurring-list card");
    active.forEach((s, i) => list.append(activeRow(s, `a${i}`)));
    page.append(list);
  }

  if (stopped.length) {
    page.append(el("h2", "recurring-stopped-title", "Stopped"));
    const list = el("ul", "recurring-list recurring-list--stopped card");
    stopped.forEach((s, i) => list.append(stoppedRow(s, `s${i}`)));
    page.append(list);
  }

  // Less than about a year of history: yearly charges can't have shown up twice.
  if (data.history_from) {
    const yearAgo = new Date();
    yearAgo.setFullYear(yearAgo.getFullYear() - 1);
    if (dateOf(data.history_from) > yearAgo) {
      page.append(
        el(
          "p",
          "recurring-note",
          `BlitZave has your charges since ${shortDate(data.history_from)}, so yearly ones won't show yet.`,
        ),
      );
    }
  }
  root.append(page);
}

export function render(root) {
  root.replaceChildren(el("p", "recurring-note", "Loading…"));
  api
    .recurring()
    .then((data) => draw(root, data))
    .catch((err) => {
      root.replaceChildren(el("p", "recurring-note", err.detail || "Couldn't load this page."));
    });
}
