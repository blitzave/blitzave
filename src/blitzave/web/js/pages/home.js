// BlitZave — Home (#/home, the landing page). The design canvas's chosen
// "ring": one sentence, one number, calm on top. The ring is the month: a bar
// for each day so far, a faint mark for each day to come. Inside it, the one
// thing worth knowing today; below it, one supporting sentence and three
// figures that open the detail one tap down.
//
// The engine picks the message (refine/home.py) and writes it (words/home.py).
// This page only lays it out: every figure is a *_display string, and a bar's
// length is the engine's `height` for that day (refine/savings.daily_spending).
// A bar's color is only its place in the month, never how much was spent.

// Versioned import: a tab left open across an update still holds the old
// api.js, which lacks the goal and export calls (LESSONS.md 13).
import * as api from "../api.js?v=goals";
import { openGooseDrawer } from "../components/goose-drawer.js?v=2";
import { startRingGlow } from "../components/ring-glow.js";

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

  const goals = home.goals_underway;

  root.innerHTML = `
    <section class="home-page" aria-labelledby="home-today">
      <div class="home-ring">
        <canvas class="home-ring-glow" aria-hidden="true"></canvas>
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
      <p class="home-support">${escapeHtml(home.support)}</p>
      ${home.sync_note ? `<a class="home-sync-note" href="#/accounts">${escapeHtml(home.sync_note)}</a>` : ""}
      <nav class="home-snapshots" aria-label="This month">
        <a class="home-snapshot" href="#/transactions"><strong class="u-tabular">${escapeHtml(home.spent_display)}</strong><span>spent so far</span></a>
        <a class="home-snapshot" href="#/savings"><strong class="u-tabular">${escapeHtml(home.set_aside_display)}</strong><span>set aside</span></a>
        <a class="home-snapshot" href="#/savings"><strong class="u-tabular">${goals}</strong><span>${goals === 1 ? "goal underway" : "goals underway"}</span></a>
      </nav>
      <button class="btn btn-ghost home-goose" type="button">${ICON_GOOSE}<span>Ask Goose about your money</span></button>
      <p class="home-footnote">Everything here stays on this laptop.</p>
    </section>
  `;
  root.querySelector(".home-goose").addEventListener("click", () => openGooseDrawer());
  startRingGlow(root.querySelector(".home-ring-glow"));
}
