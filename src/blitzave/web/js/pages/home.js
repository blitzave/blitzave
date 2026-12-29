// BlitZave — Home (#/home, the landing page). One sentence, one number, calm
// on top. The ring is the month: a tick for each day so far, a dot for each day
// to come. Inside it is the one thing worth knowing today, and under it the
// sentences behind it. Turn the ring to read any day; "Show the details" moves
// it aside for four figures, this month's budgets, the goals and the next few
// charges, each a tap to its page.
//
// The engine picks the message (refine/home.py) and writes it (words/home.py).
// This page only lays it out: every figure is a *_display string, and a tick's
// length is the engine's `height` for that day (refine/savings.daily_spending).
// Its color is only its place in the month, never how much was spent.

// Versioned import: a tab left open across an update still holds the old
// api.js, which lacks the goal and export calls (LESSONS.md 13).
import * as api from "../api.js?v=goals";
import { SIMPLEFIN_URL } from "../components/reconnect.js";
import { calm, calmName, chev, dateTile, esc, fig, flip, foldId, icon, meter, monthOf, orb, roll, setRoll, trouble } from "../ui.js";

// Kept while the page is open, so coming back from one of the details finds
// them the way they were left.
let detailsOpen = false;
const shut = new Set(); // panels folded away, by title

// A goal reached a progress mark (25/50/75%) or its whole amount: the words say
// it, with one small star over them. Never confetti, badges or counts.
const STAR_RULES = new Set(["progress", "goal_reached"]);
const STAR = `<svg class="disc-star" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2 L13.8 10.2 L22 12 L13.8 13.8 L12 22 L10.2 13.8 L2 12 L10.2 10.2 Z"></path></svg>`;

// -------------------------------- The ring --------------------------------

function ticks(days, spending) {
  return Array.from({ length: days }, (_, i) => {
    const day = spending[i];
    const cls = !day ? " is-ahead" : i === spending.length - 1 ? " is-today" : "";
    const turn = ((i / days) * 360).toFixed(2);
    return `<i class="tick${cls}" style="--a: ${turn}deg; --h: ${day ? day.height : 0}; --p: ${Math.round((i / (days - 1)) * 100)}%"></i>`;
  }).join("");
}

/** The ring is a dial. Ticks near the finger swell, and the middle reads out
 * the day; letting go puts the answer back. A click (or Enter) opens that
 * day's transactions. */
function wireRing(ring, home) {
  const days = home.days_in_month;
  const dial = ring.querySelector("input");
  const all = [...ring.querySelectorAll(".tick")];
  let shown = null; // the day being read, from 0
  let turning = false; // a finger is on the ring
  let pressed = false; // a mouse button went down on it
  let timer = null;

  const point = (event) => {
    const box = ring.getBoundingClientRect();
    const x = event.clientX - box.left - box.width / 2;
    const y = event.clientY - box.top - box.height / 2;
    const turn = (Math.atan2(x, -y) / (2 * Math.PI) + 1) % 1;
    return { at: turn * days, far: Math.hypot(x, y) / (box.width / 2) };
  };
  const swell = (at) =>
    all.forEach((tick, i) => {
      if (at === null) return tick.style.removeProperty("--s");
      const gap = Math.min(Math.abs(i - at), days - Math.abs(i - at));
      tick.style.setProperty("--s", Math.exp(-(gap * gap) / 2.2).toFixed(3));
    });
  const read = (at, how = "") => {
    const near = Math.round(at) % days;
    const day = Math.min(near, home.day - 1); // the days to come have nothing to read
    swell(near === day ? at : day);
    if (shown === day) return;
    shown = day;
    const spent = home.daily_spending[day];
    ring.classList.add("is-live");
    ring.querySelector("[data-day]").textContent = `${home.month_label} ${spent.day}`;
    setRoll(ring.querySelector(".disc-day .roll"), spent.spent_display);
    ring.querySelector("[data-what]").textContent = !spent.spent_cents ? "Nothing went out" : how === "mouse" ? "Click to see the day" : "";
    dial.value = day + 1;
    dial.setAttribute("aria-valuetext", `${home.month_label} ${spent.day}: ${spent.spent_display}`);
  };
  const letGo = (wait) => {
    clearTimeout(timer);
    if (shown === null) return;
    timer = setTimeout(() => {
      swell(null);
      shown = null;
      ring.classList.remove("is-live");
    }, wait);
  };
  const seeDay = () => {
    if (shown === null || !home.daily_spending[shown].spent_cents) return;
    const month = home.date.slice(0, 7);
    window.location.hash = `/transactions?month=${month}&day=${month}-${String(shown + 1).padStart(2, "0")}`;
  };

  ring.addEventListener("pointermove", (event) => {
    document.body.classList.remove("is-still");
    const { at, far } = point(event);
    if (turning) read(at);
    else if (event.pointerType === "mouse" && !event.buttons) far > 0.73 && far < 1.22 ? read(at, "mouse") : letGo(0);
  });
  ring.addEventListener("pointerdown", (event) => {
    if (point(event).far < 0.72) return; // the middle is a button of its own
    if (event.pointerType === "mouse") {
      pressed = true;
      return;
    }
    turning = true;
    clearTimeout(timer);
    ring.setPointerCapture(event.pointerId);
    read(point(event).at);
  });
  const up = () => {
    if (pressed) seeDay();
    else if (turning) letGo(1500);
    pressed = turning = false;
  };
  ring.addEventListener("pointerup", up);
  ring.addEventListener("pointercancel", () => ((pressed = turning = false), letGo(0)));
  ring.addEventListener("pointerleave", () => !turning && letGo(0));
  dial.addEventListener("input", () => read(Number(dial.value) - 1));
  dial.addEventListener("keydown", (event) => event.key === "Enter" && seeDay());
  dial.addEventListener("blur", () => letGo(0));

  /** The month so far, once round to today. */
  return function play() {
    if (calm()) return;
    const start = performance.now();
    ring.classList.add("is-playing");
    const step = (now) => {
      const t = (now - start) / 900;
      const over = t >= 1 || shown !== null; // or a day is being read, and the ring is the reader's
      if (over) ring.classList.remove("is-playing");
      if (shown === null) swell(over ? null : (1 - (1 - t) ** 2) * (home.day - 1));
      if (!over) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  };
}

// ------------------------------- The details -------------------------------
// Only sorting, filtering and slicing happen here. Every figure and percent
// shown is a string or number the engine sent. A card with nothing to show is
// left out, and so is one whose fetch failed: the answer is what Home is for.

const FIGURES = [
  { key: "cash_display", label: "Checking and savings", href: "#/accounts" },
  { key: "saved_for_goals_display", label: "Set aside for goals", href: "#/savings" },
  { key: "owed_display", label: "On your cards", href: "#/accounts" },
  { key: "spent_display", label: "Spent this month", href: "#/transactions" },
];

function strip(home) {
  const shown = FIGURES.filter((f) => home[f.key] != null);
  if (!shown.length) return "";
  return `
    <nav class="card strip later" style="--n: 0" aria-label="Your money at a glance">
      ${shown.map((f) => `<a href="${f.href}"><span class="k">${f.label}</span><span class="fig num">${fig(home[f.key])}</span></a>`).join("")}
    </nav>`;
}

function panel(title, rows, foot = "") {
  const id = foldId();
  const open = !shut.has(title);
  return `
    <section class="card panel" data-panel="${title}">
      <h2><button type="button" class="panel-head" aria-expanded="${open}" aria-controls="${id}" data-fold>${title}${chev}</button></h2>
      <div class="fold${open ? " is-open is-settled" : ""}" id="${id}"><div class="in">${rows.join("")}${foot}</div></div>
    </section>`;
}

const foot = (words, link, href) =>
  `<p class="panel-foot rise"><span>${words}</span><a class="link" href="${href}">${link}</a></p>`;

function budgetsPanel(summary, month) {
  const rows = (summary?.categories || [])
    // A budget used to the cent (rent, once it's paid) has nothing left to say here.
    .filter((c) => c.kind === "expense" && c.budget_cents > 0 && c.remaining_cents !== 0)
    .sort((a, b) => b.spent_cents - a.spent_cents)
    .slice(0, 4)
    .map((c, i) => {
      const over = c.remaining_cents < 0;
      return `
        <a class="line-btn rise" style="--n: ${i}" href="#/transactions?category=${encodeURIComponent(c.id)}&month=${month}">
          <span class="name">${esc(c.name)}</span>
          <span class="amt num"><b>${esc(c.remaining_magnitude_display)}</b> ${over ? "over" : "of"} ${esc(c.budget_display)}</span>
          ${meter(c.budget_used_percent, c.month_elapsed_percent)}
        </a>`;
    });
  return rows.length ? panel("Left to spend", rows, foot("", "All budgets", "#/categories")) : "";
}

function goalsPanel(goals) {
  const single = (goals?.accounts || []).flatMap((a) => a.goals || []).filter((g) => g.state !== "done" && g.milestone_id == null);
  const milestones = (goals?.milestones || []).filter((m) => m.state !== "done");
  const rows = [...single, ...milestones].slice(0, 4).map(
    (g, i) => `
      <a class="line-btn has-orb rise" style="--n: ${i}" href="#/savings">
        ${orb(g.saved_percent)}
        <span class="name">${esc(g.name)}<small class="num">${esc(g.to_go_display)} to go</small></span>
      </a>`,
  );
  return rows.length ? panel("Goals", rows) : "";
}

function comingPanel(recurring, today) {
  const rows = (recurring?.series || [])
    .filter((s) => s.active && s.next_on && s.next_on >= today)
    .sort((a, b) => (a.next_on < b.next_on ? -1 : a.next_on > b.next_on ? 1 : 0))
    .slice(0, 4)
    .map(
      (s, i) => `
        <a class="line-btn has-orb rise" style="--n: ${i}" href="#/recurring">
          ${dateTile(s.next_on)}
          <span class="name">${esc(calmName(s.merchant))}</span>
          <span class="amt num"><b>${esc(s.amount_display)}</b></span>
        </a>`,
    );
  const each = recurring?.monthly_display ? `About ${esc(recurring.monthly_display)} a month repeats.` : "";
  return rows.length ? panel("Coming up", rows, foot(each, "Recurring", "#/recurring")) : "";
}

/** The three cards, or "" when none has anything to show. */
async function trio(home) {
  const { start, end } = monthOf(home.date);
  const answers = await Promise.allSettled([api.categorySummary(start, end), api.listGoals(), api.recurring()]);
  const [summary, goals, recurring] = answers.map((r) => (r.status === "fulfilled" ? r.value : null));
  return budgetsPanel(summary, home.date.slice(0, 7)) + goalsPanel(goals) + comingPanel(recurring, home.date);
}

// ---------------------------------- Page ----------------------------------

/** Moves the ring aside and brings the details in, or puts them away. */
function toggleDetails(page) {
  const button = page.querySelector("[data-details]");
  const show = (open) => {
    detailsOpen = open;
    page.classList.toggle("is-open", open);
    button.setAttribute("aria-expanded", String(open));
    button.firstChild.textContent = open ? "Hide the details" : "Show the details";
  };
  if (!detailsOpen) {
    flip(page, () => show(true));
    return;
  }
  page.classList.add("is-leaving");
  setTimeout(
    () => {
      document.getElementById("scroller").scrollTop = 0;
      flip(page, () => (show(false), page.classList.remove("is-leaving")), { wait: 340 });
    },
    calm() ? 0 : 110,
  );
}

let playRing = () => {};

// The mark in the sidebar was pressed (main.js). From another page, Home opens on the ring.
window.addEventListener("bz-today", () => {
  const page = document.querySelector(".home:has([data-details])");
  if (!page) detailsOpen = false;
  else if (detailsOpen) toggleDetails(page);
  else playRing();
});

/** The one quiet line about the last sync. A bank that didn't update leads to
 * Accounts; the link itself leads to what puts it right. */
function syncNote({ sync_note: note, connection_problem: problem }) {
  if (!note) return "";
  if (!problem) return `<a class="say-note link" href="#/accounts">${esc(note)}</a>`;
  const act =
    problem === "payment"
      ? `<a class="note-act" href="${SIMPLEFIN_URL}" target="_blank" rel="noopener noreferrer">Open SimpleFIN${icon("out", "ic-s")}</a>`
      : `<button type="button" class="note-act" data-reconnect>Reconnect</button>`;
  return `<p class="say-note" data-link-note>${esc(note)} ${act}</p>`;
}

// A sync just found the link gone, or working again: Home says so, or stops saying so.
window.addEventListener("bz-bank", (event) => {
  const page = document.querySelector(".home");
  if (page && (event.detail.problem || page.querySelector("[data-link-note]"))) render(page.parentElement);
});

export async function render(root) {
  root.innerHTML = `
    <div class="home"><div class="stage">
      <div class="ring is-waiting" aria-hidden="true">${ticks(31, [])}<div class="disc"></div></div>
      <div class="say" style="min-height: 126px"></div>
    </div></div>`;
  let home;
  try {
    home = await api.home();
  } catch (err) {
    trouble(root, "Home didn't load", err, () => render(root));
    return;
  }

  // The engine sends its sentences as one string; each gets a line of its own.
  // No lookbehind in the pattern: macOS 13.0 to 13.2 can't read one, and Home wouldn't open there.
  const sentences = String(home.support || "").replace(/([.!?]) (?=[A-Z])/g, "$1\n").split("\n");
  const lines = [sentences[0], sentences.slice(1).join(" ")].filter(Boolean);
  root.innerHTML = `
    <section class="home${detailsOpen ? " is-open" : ""}" aria-labelledby="home-today">
      <div class="stage">
        <div class="ring" data-flip="ring" data-flip-size>
          ${ticks(home.days_in_month, home.daily_spending)}
          <input class="sr" type="range" min="1" max="${home.day}" value="${home.day}" aria-label="Days of ${esc(home.month_label)}" aria-valuetext="Turn to see a day">
          <div class="disc">
            <button type="button" class="disc-press" tabindex="-1" aria-hidden="true"></button>
            <div class="disc-now">
              <span class="disc-date">${esc(home.month_label)}, day ${home.day}</span>
              ${STAR_RULES.has(home.rule) ? STAR : ""}
              <h1 class="home-headline" id="home-today">${esc(home.headline)}</h1>
            </div>
            <div class="disc-day" aria-hidden="true">
              <span class="disc-date" data-day></span>${roll("$0.00")}<span class="disc-what" data-what></span>
            </div>
          </div>
        </div>
        <div class="say">
          ${lines.map((line) => `<p data-arrive>${esc(line)}</p>`).join("")}
          <button type="button" class="btn btn-soft lit" data-flip="more" data-details aria-expanded="${detailsOpen}">${detailsOpen ? "Hide the details" : "Show the details"}${chev}</button>
          ${syncNote(home)}
        </div>
      </div>
      ${strip(home)}
      <div class="trio later" style="--n: 1.4" hidden></div>
    </section>`;

  const page = root.querySelector(".home");
  playRing = wireRing(page.querySelector(".ring"), home);
  page.querySelector("[data-details]").addEventListener("click", () => toggleDetails(page));
  page.querySelector(".disc-press").addEventListener("click", () => toggleDetails(page));
  page.querySelector("[data-reconnect]")?.addEventListener("click", () => window.__bz.reconnect());
  page.addEventListener("fold", (event) => {
    const { panel: title } = event.target.closest("[data-panel]").dataset;
    if (event.detail.open) shut.delete(title);
    else shut.add(title);
  });
  // The three cards fill in when their fetches settle; nothing above waits. If
  // the page was left meanwhile, the result is dropped.
  const slot = page.querySelector(".trio");
  trio(home).then((html) => {
    if (!html || !slot.isConnected) return;
    slot.innerHTML = html;
    slot.hidden = false;
  });
}
