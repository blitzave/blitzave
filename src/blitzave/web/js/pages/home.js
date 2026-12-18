// BlitZave — Home (#/home, the landing page). The design canvas's chosen
// "ring": one sentence, one number, calm on top. The ring is the month: a bar
// for each day so far, a faint mark for each day to come. Inside it, the one
// thing worth knowing today; below it, one supporting sentence and three
// figures that open the detail one tap down.
//
// Beneath the answer sits a quiet overview board: four figures, this month's
// budgets, the goals, and the next few charges. Each is a tap to its page. A
// card with nothing to show is left out; a failed fetch leaves its card out
// too, since the answer above is what Home is for.
//
// The engine picks the message (refine/home.py) and writes it (words/home.py).
// This page only lays it out: every figure is a *_display string, and a bar's
// length is the engine's `height` for that day (refine/savings.daily_spending).
// A bar's color is only its place in the month, never how much was spent.

// Versioned import: a tab left open across an update still holds the old
// api.js, which lacks the goal and export calls (LESSONS.md 13).
import * as api from "../api.js?v=goals";
import { openGooseDrawer } from "../components/goose-drawer.js?v=2";

const ICON_GOOSE = `
  <svg viewBox="0 0 24 24" aria-hidden="true">
    <path d="M7.9 20A9 9 0 1 0 4 16.1L2 22Z" />
  </svg>`;

// The ring, in the drawing's own units (it's 400 wide, its center at 200).
const BAR_FROM = 170; // every bar starts here and grows outward
const BAR_SHORTEST = 5; // a day with nothing spent still has its place
const BAR_LONGEST = 40;

/** One line per day of the month, starting at the top and going clockwise. */
function ringDays(home) {
  return Array.from({ length: home.days_in_month }, (_, i) => {
    const turn = `rotate(${((i / home.days_in_month) * 360).toFixed(2)} 200 200)`;
    const spent = home.daily_spending[i];
    const line = (length) => `x1="200" x2="200" y1="${200 - BAR_FROM}" y2="${(200 - BAR_FROM - length).toFixed(1)}"`;
    if (!spent) return `<line class="home-ring-ahead" ${line(BAR_SHORTEST)} transform="${turn}" />`;
    const length = BAR_SHORTEST + spent.height * (BAR_LONGEST - BAR_SHORTEST);
    const through = Math.round((i / (home.days_in_month - 1)) * 100);
    return `
      <g transform="${turn}">
        <line class="home-ring-day" ${line(length)} style="--through: ${through}%">
          <title>${escapeHtml(home.month_label)} ${spent.day}: ${escapeHtml(spent.spent_display)}</title>
        </line>
      </g>`;
  }).join("");
}

// A goal reached a progress mark (25/50/75%) or its whole amount: the words say
// it, and a tiny star shimmers a few times beside them. Never confetti,
// badges or counts (TODOS.md: celebrations are words only, plus this star).
const STAR_RULES = new Set(["progress", "goal_reached"]);
const STAR = `
  <svg class="home-star" viewBox="0 0 24 24" aria-hidden="true">
    <path d="M12 2 L13.8 10.2 L22 12 L13.8 13.8 L12 22 L10.2 13.8 L2 12 L10.2 10.2 Z" />
  </svg>`;

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

// ------------------------------ The board ------------------------------
// Only sorting, filtering and slicing happen here. Every figure and percent
// shown is a string or number the engine sent.

const TILES = [
  { key: "cash_display", label: "In checking and savings", href: "#/accounts" },
  { key: "saved_for_goals_display", label: "Set aside for goals", href: "#/savings" },
  { key: "owed_display", label: "On your cards", href: "#/accounts" },
  { key: "spent_display", label: "Spent this month", href: "#/transactions" },
];

// "2026-12-22" → "Dec 22", in the browser's locale (the same shape the
// Recurring page uses; that helper isn't exported).
function shortDate(iso) {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

/** The first and last day of the month `iso` falls in, as the summary asks. */
function monthOf(iso) {
  const [y, m] = iso.split("-").map(Number);
  const pad = (n) => String(n).padStart(2, "0");
  return { start: `${y}-${pad(m)}-01`, end: `${y}-${pad(m)}-${pad(new Date(y, m, 0).getDate())}` };
}

function tiles(home) {
  const shown = TILES.filter((t) => home[t.key] != null);
  if (!shown.length) return "";
  return `
    <nav class="home-tiles" aria-label="Your money at a glance">
      ${shown
        .map(
          (t) => `
        <a class="home-tile" href="${t.href}">
          <span class="home-tile-label">${t.label}</span>
          <strong class="home-tile-figure u-tabular">${escapeHtml(home[t.key])}</strong>
        </a>`,
        )
        .join("")}
    </nav>`;
}

// A bar is drawn, not read: the figures beside it say the same in words.
function bar(percent, { marker = null, goal = false } = {}) {
  const fill = Math.max(0, Math.min(Number(percent) || 0, 100));
  const mark =
    marker == null ? "" : `<i class="home-marker" style="left: ${Math.max(0, Math.min(Number(marker), 100))}%"></i>`;
  return `<span class="home-bar${goal ? " home-bar--goal" : ""}" aria-hidden="true"><b style="width: ${fill}%"></b>${mark}</span>`;
}

function amounts(spent, of) {
  return `<span class="home-amount u-tabular">${escapeHtml(spent)}${of ? ` <i>of ${escapeHtml(of)}</i>` : ""}</span>`;
}

function card(title, linkText, href, body) {
  const id = `home-card-${title.replace(/\W+/g, "-").toLowerCase()}`;
  return `
    <section class="home-card" aria-labelledby="${id}">
      <header class="home-card-head">
        <h2 id="${id}">${title}</h2>
        <a href="${href}" aria-label="${linkText}: ${title}">${linkText}</a>
      </header>
      ${body}
    </section>`;
}

// A row is one link, so the whole line is a tap and reads name, then figures.
function rowLink(href, className, inner) {
  return `<li><a class="home-row ${className}" href="${href}">${inner}</a></li>`;
}

function budgetsCard(summary, month) {
  const rows = (summary?.categories || [])
    .filter((c) => c.kind === "expense" && c.budget_cents > 0)
    .sort((a, b) => b.spent_cents - a.spent_cents)
    .slice(0, 5);
  if (!rows.length) return "";
  const list = rows
    .map(
      (c) =>
        rowLink(
          `#/transactions?category=${encodeURIComponent(c.id)}&month=${month}`,
          "",
          `<span class="home-name">${escapeHtml(c.name)}</span>
        ${amounts(c.spent_display, c.budget_display)}
        ${bar(c.budget_used_percent, { marker: c.month_elapsed_percent })}`,
        ),
    )
    .join("");
  return card("This month's budgets", "All", "#/categories", `<ul class="home-list">${list}</ul>`);
}

function goalsCard(goals) {
  if (!goals) return "";
  const single = (goals.accounts || [])
    .flatMap((a) => a.goals || [])
    .filter((g) => g.state !== "done" && g.milestone_id == null);
  const milestones = (goals.milestones || []).filter((m) => m.state !== "done");
  const rows = [...single, ...milestones].slice(0, 5);
  if (!rows.length) return "";
  const list = rows
    .map(
      (g) =>
        rowLink(
          "#/savings",
          "",
          `<span class="home-name">${escapeHtml(g.name)}</span>
        ${amounts(g.saved_display, g.budget_display)}
        ${bar(g.saved_percent, { goal: true })}`,
        ),
    )
    .join("");
  return card("Goals", "All", "#/savings", `<ul class="home-list">${list}</ul>`);
}

function comingCard(recurring, today) {
  const rows = (recurring?.series || [])
    .filter((s) => s.active && s.next_on && s.next_on >= today)
    .sort((a, b) => (a.next_on < b.next_on ? -1 : a.next_on > b.next_on ? 1 : 0))
    .slice(0, 4);
  if (!rows.length) return "";
  const list = rows
    .map(
      (s) =>
        rowLink(
          "#/recurring",
          "home-row--charge",
          `<time class="home-date" datetime="${s.next_on}">${shortDate(s.next_on)}</time>
        <span class="home-name">${escapeHtml(s.merchant)}</span>
        ${amounts(s.amount_display)}`,
        ),
    )
    .join("");
  const note = recurring.monthly_display
    ? `<p class="home-note">About ${escapeHtml(recurring.monthly_display)} a month repeats.</p>`
    : "";
  return card("Coming up", "Recurring", "#/recurring", `<ul class="home-list">${list}</ul>${note}`);
}

/** The three cards, or "" when none has anything to show. */
async function board(home) {
  const { start, end } = monthOf(home.date);
  const [summary, goals, recurring] = await Promise.allSettled([
    api.categorySummary(start, end),
    api.listGoals(),
    api.recurring(),
  ]);
  const value = (r) => (r.status === "fulfilled" ? r.value : null);
  const cards = [
    budgetsCard(value(summary), home.date.slice(0, 7)),
    goalsCard(value(goals)),
    comingCard(value(recurring), home.date),
  ].filter(Boolean);
  if (!cards.length) return "";
  return `<div class="home-board">${cards.join("")}</div>`;
}

export async function render(root) {
  root.innerHTML = `
    <div class="home-page">
      <div class="home-ring home-ring--loading" aria-hidden="true">
        <div class="skeleton" style="width: 60%; height: 1.4em;"></div>
      </div>
    </div>
  `;
  let home;
  try {
    home = await api.home();
  } catch (err) {
    root.innerHTML = `
      <div class="empty-state">
        <p class="empty-state-title">Home didn't load</p>
        <p class="empty-state-body">${escapeHtml((err && err.detail) || "Something went wrong reaching BlitZave.")}</p>
        <button class="btn btn-ghost" type="button" id="home-retry">Try again</button>
      </div>
    `;
    root.querySelector("#home-retry").addEventListener("click", () => render(root));
    return;
  }

  root.innerHTML = `
    <section class="home-page" aria-labelledby="home-today">
      <div class="home-banner">
        <div class="home-ring">
          <svg class="home-ring-art" viewBox="0 0 400 400" aria-hidden="true">
            <circle class="home-ring-face" cx="200" cy="200" r="150" />
            ${ringDays(home)}
          </svg>
          <div class="home-ring-text">
            <span class="home-ring-date">${escapeHtml(home.month_label)}, day ${home.day}</span>
            ${STAR_RULES.has(home.rule) ? STAR : ""}
            <h1 class="home-headline" id="home-today">${escapeHtml(home.headline)}</h1>
          </div>
        </div>
        <div class="home-banner-text">
          <p class="home-support">${escapeHtml(home.support)}</p>
          ${home.sync_note ? `<a class="home-sync-note" href="#/accounts">${escapeHtml(home.sync_note)}</a>` : ""}
        </div>
      </div>
      ${tiles(home)}
      <div class="home-board-slot"></div>
      <button class="btn btn-ghost home-goose" type="button">${ICON_GOOSE}<span>Ask Goose about your money</span></button>
      <p class="home-footnote">Everything here stays on this device.</p>
    </section>
  `;
  // The board fills in when its three fetches settle; the page above doesn't
  // wait. If the page was drawn again or left meanwhile, the slot is gone and
  // the result is dropped.
  const slot = root.querySelector(".home-board-slot");
  board(home).then((html) => {
    if (html && slot.isConnected) slot.innerHTML = html;
  });
  root.querySelector(".home-goose").addEventListener("click", () => openGooseDrawer());
}
