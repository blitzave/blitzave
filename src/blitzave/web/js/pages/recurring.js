// BlitZave — recurring page.
// One calm sentence, then the charges that come back on their own: what, how
// often, how much. A price change gets one quiet line under its row. Charges
// that have stopped sit below, quieter. Never a count, never an alarm.
//
// Money rule: every figure is a *_display string straight from the API.
// Each row is one link to Transactions, filtered to that merchant.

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

// A row is one link: the merchant's key, and its name as shown, in the hash.
function rowLink(s) {
  const link = el("a", "recurring-link");
  link.href = `#/transactions?merchant=${encodeURIComponent(s.key)}&name=${encodeURIComponent(s.merchant)}`;
  return link;
}

function activeRow(s) {
  const row = el("li", "recurring-row");
  const link = rowLink(s);
  row.append(link);
  const line = el("div", "recurring-line");
  const who = el("div", "recurring-who");
  who.append(el("span", "recurring-merchant", s.merchant), el("span", "recurring-every", s.every_display));
  line.append(who, el("span", "recurring-amount", s.amount_display));
  link.append(line);
  if (s.price_change) {
    const c = s.price_change;
    link.append(
      el(
        "p",
        "recurring-change",
        `Went from ${c.from_display} to ${c.to_display} in ${monthName(c.on)}.`,
      ),
    );
  }
  return row;
}

function stoppedRow(s) {
  const row = el("li", "recurring-row recurring-row--stopped");
  const link = rowLink(s);
  row.append(link);
  const line = el("div", "recurring-line");
  line.append(
    el("span", "recurring-merchant", s.merchant),
    el("span", "recurring-every", `Last charged ${shortDate(s.last_on)}`),
  );
  link.append(line);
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
    active.forEach((s) => list.append(activeRow(s)));
    page.append(list);
  }

  if (stopped.length) {
    page.append(el("h2", "recurring-stopped-title", "Stopped"));
    const list = el("ul", "recurring-list recurring-list--stopped card");
    stopped.forEach((s) => list.append(stoppedRow(s)));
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
