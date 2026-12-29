// BlitZave — Categories (#/categories): this month's budgets, Totals
// (?view=totals) and Tags (?view=tags), both in components/category-totals.js.
//
// A budget row says what's left; opened, it says how the month is going, what
// each closed month came to, and lets the budget move: a tap at a time, or
// typed. Below them, folded: categories with no budget, what counts as money
// in, and what belongs to Savings. One sheet makes, renames and deletes.
//
// Money rule: every figure is a *_display string from the API. The only sums
// done here are a bar's height, and the budget a person is choosing.

import * as api from "../api.js?v=totals";
import { mountTags, mountTotals } from "../components/category-totals.js?v=trends";
import { monthBeside, monthName, monthStepper, showMonth, thisMonth } from "../components/months.js";
import { unsorted } from "../components/transactions-list.js";
import { closeSheet, openSheet } from "../sheet.js";
import { askIn, chev, esc, flip, foldId, icon, longDate, meter, monthOf, onSegments, roll, say, segments, setRoll, tile, trouble } from "../ui.js";

const KINDS = [
  ["expense", "Spending"],
  ["income", "Money in"],
  ["savings", "Savings"],
];
const PERIODS = [1, 2, 3, 4, 6, 12];
const every = (months) => (months === 1 ? "a month" : months === 12 ? "a year" : `every ${months} months`);
const STEP = 1000; // ten dollars at a tap
/** The budget being chosen: as the API reads it, and as it's shown until the API answers. */
const plain = (cents) => (cents / 100).toFixed(2);
const shown = (cents) => (cents / 100).toLocaleString("en-US", { style: "currency", currency: "USD" });

const VIEWS = [
  ["budgets", "Budgets"],
  ["totals", "Totals"],
  ["tags", "Tags"],
];

export function render(root, params = {}) {
  let stop = () => {};
  const show = (view) => {
    stop();
    root.innerHTML = `
      <div class="tools">${segments("view", "View", VIEWS, view)}${view === "budgets" ? monthStepper() : ""}</div>
      <div data-view></div>`;
    onSegments(root, "view", (next) => {
      history.replaceState(null, "", next === "budgets" ? "#/categories" : `#/categories?view=${next}`);
      show(next);
    });
    stop = () => {};
    if (view === "totals") mountTotals(root, params);
    else if (view === "tags") mountTags(root);
    else stop = mountBudgets(root);
  };
  show(VIEWS.some(([key]) => key === params.view) ? params.view : "budgets");
}

// -------------------------------- Budgets --------------------------------

function mountBudgets(root) {
  const box = root.querySelector("[data-view]");
  const state = { month: thisMonth(), categories: [], loose: 0 };
  let turn = 0;
  const waiting = new Map(); // category id → a budget that's still being tapped

  box.innerHTML = `<div class="skeleton" style="height: 420px"></div>`;
  root.querySelector(".months").addEventListener("click", (event) => {
    const by = Number(event.target.closest("[data-step]")?.dataset.step || 0);
    if (!by || monthBeside(state.month, by) > thisMonth()) return;
    state.month = monthBeside(state.month, by);
    load(by);
  });
  box.addEventListener("click", press);
  box.addEventListener("pointerover", read);
  load();
  return () => waiting.forEach((late) => late.now());

  async function load(by = 0) {
    const mine = ++turn;
    showMonth(root, state.month, by);
    try {
      await fetchAll(mine);
    } catch (err) {
      if (mine === turn) trouble(box, "Couldn't load your categories", err, () => load());
      return;
    }
    if (mine !== turn) return;
    const open = new Set([...box.querySelectorAll('.budget [data-fold][aria-expanded="true"]')].map((b) => b.closest("[data-id]").dataset.id));
    const groups = new Set([...box.querySelectorAll('.group-head[aria-expanded="true"]')].map((b) => b.dataset.group));
    flip(root, () => draw(open, groups));
  }

  async function fetchAll(mine) {
    const month = monthOf(state.month);
    const [categories, summary, rows] = await Promise.all([
      api.listCategories(),
      api.categorySummary(month.start, month.end),
      api.listTransactions({ ...month, limit: 500 }).catch(() => ({ transactions: [] })),
    ]);
    if (mine !== turn) return;
    const figures = new Map(summary.categories.map((c) => [c.id, c]));
    state.categories = categories.map((c) => ({ ...c, ...figures.get(c.id) }));
    state.loose = rows.transactions.filter(unsorted).length;
  }

  function find(id) {
    return state.categories.find((c) => String(c.id) === String(id));
  }

  // --------------------------------- Page ---------------------------------

  function draw(open, groups) {
    const byName = (a, b) => a.name.localeCompare(b.name);
    const of = (kind) => state.categories.filter((c) => c.kind === kind).sort(byName);
    const spending = of("expense");
    // Biggest budget first; one that's used exactly, like rent, has nothing left to say.
    const budgeted = spending.filter((c) => c.budget_cents != null).sort((a, b) => done(a) - done(b) || b.budget_cents - a.budget_cents);
    const free = spending.filter((c) => c.budget_cents == null).sort((a, b) => (b.spent_cents || 0) - (a.spent_cents || 0));
    if (!state.categories.length) {
      box.innerHTML = `
        <div class="card empty-state"><p class="empty-state-title">Categories are how BlitZave learns where things go</p>
          <p class="empty-state-body">Add a few and start sorting. You can always rename them later.</p>
          <button type="button" class="btn btn-main lit" data-new>New category</button></div>`;
      return;
    }
    box.innerHTML = `
      ${budgeted.length ? `<div class="card">${budgeted.map((c) => budgetRow(c, open.has(String(c.id)))).join("")}</div>` : ""}
      ${state.loose ? looseNote() : ""}
      ${group("free", "No budget yet", free, groups.has("free") || !budgeted.length, (c) => budgetRow(c, open.has(String(c.id))))}
      ${group("income", "Money in", of("income"), groups.has("income"), plainRow)}
      ${group("savings", "Goals and savings", of("savings"), groups.has("savings"), plainRow, `<a class="btn btn-quiet" href="#/savings">Open Savings</a>`)}
      <button type="button" class="btn btn-quiet cat-new" data-new>${icon("plus", "ic-s")}New category</button>`;
  }

  function looseNote() {
    const line = state.loose === 1 ? "1 transaction isn't sorted yet" : `${state.loose} transactions aren't sorted yet`;
    return `
      <div class="card sorted-note" data-flip="loose">${tile("question")}<div><strong>${line}</strong><small>Sort ${state.loose === 1 ? "it" : "them"} once and BlitZave remembers.</small></div>
        <a class="btn btn-well lit" href="#/transactions?category=none&month=${state.month}">Review</a></div>`;
  }

  function group(key, title, rows, isOpen, one, foot = "") {
    if (!rows.length) return "";
    const id = foldId();
    return `
      <section class="card group cat-group" data-flip="group-${key}">
        <button type="button" class="group-head" aria-expanded="${isOpen}" aria-controls="${id}" data-fold data-group="${key}"><h2>${title}</h2><span class="fig num">${rows.length}</span>${chev}</button>
        <div class="fold${isOpen ? " is-open is-settled" : ""}" id="${id}"><div class="in">${rows.map(one).join("")}${foot ? `<p class="cat-foot">${foot}</p>` : ""}</div></div>
      </section>`;
  }

  function more(c, items = "", side = "") {
    return `
    <div data-menu><button type="button" class="round" data-menu-button aria-label="More for ${esc(c.name)}" aria-haspopup="menu" aria-expanded="false">${icon("more")}</button>
      <div class="menu${side}" role="menu">${items}<button type="button" class="menu-item" role="menuitem" data-edit>Rename or change</button></div></div>`;
  }

  function href(c) {
    return `#/transactions?category=${c.id}&month=${state.month}`;
  }

  function plainRow(c) {
    return `
    <div class="budget cat-plain" data-id="${c.id}" data-lift><span class="name">${esc(c.name)}</span>
      ${more(c, `<a class="menu-item" role="menuitem" href="${href(c)}">See its transactions</a>`)}</div>`;
  }

  // --------------------------------- A row ---------------------------------

  function budgetRow(c, isOpen) {
    const id = foldId();
    const w = words(c);
    return `
      <div class="budget" data-id="${c.id}" data-flip="cat-${c.id}" data-lift>
        <button type="button" class="budget-line" aria-expanded="${isOpen}" aria-controls="${id}" data-fold>
          <span class="name">${esc(c.name)}</span>${w.used == null ? "<span></span>" : meter(w.used, w.mark)}
          <span class="left num" data-left>${w.left}</span>${chev}</button>
        <div class="fold${isOpen ? " is-open is-settled" : ""}" id="${id}"><div class="in"><div class="budget-more">
          <div class="rise">
            <p data-spent>${w.spent}</p>
            <div class="budget-set" data-set>${c.budget_cents == null ? `<button type="button" class="btn btn-well btn-small lit" data-type>Set a budget</button>` : stepper(c)}</div>
            <p data-line>${w.line}</p>
            <div class="budget-acts"><a class="btn btn-quiet" href="${href(c)}">See its transactions</a>
              ${more(c, c.budget_cents == null ? "" : `<button type="button" class="menu-item" role="menuitem" data-drop-budget>Remove the budget</button>`, " is-left")}</div>
          </div>
          ${past(c)}
        </div></div></div>
      </div>`;
  }

  function stepper(c) {
    return `
      <div class="step" role="group" aria-label="Budget for ${esc(c.name)}"><button type="button" class="round" data-bump="-1" aria-label="Lower the budget for ${esc(c.name)}">${icon("minus")}</button>
        <button type="button" class="step-type" data-type title="Type an amount">${roll(c.budget_display)}</button>
        <button type="button" class="round" data-bump="1" aria-label="Raise the budget for ${esc(c.name)}">${icon("plus")}</button></div>
      <div data-menu><button type="button" class="pick-chip" data-menu-button aria-haspopup="menu" aria-expanded="false" aria-label="How often: ${every(c.period_months || 1)}">${every(c.period_months || 1)}${chev}</button>
        <div class="menu is-left" role="menu">${PERIODS.map((n) => `<button type="button" class="menu-item" role="menuitemradio" aria-checked="${n === (c.period_months || 1)}" data-every="${n}">${every(n)}${n === (c.period_months || 1) ? icon("check", "ic-s tick-mark") : ""}</button>`).join("")}</div></div>`;
  }

  /** What each closed month (or round) came to, against the budget now. */
  function past(c) {
    const closed = (c.rounds?.closed_rounds || []).slice(-7);
    if (!closed.length || c.budget_cents == null) return "";
    const total = `Closed this year: ${esc(c.rounds.closed_this_year_display)}.`;
    if (closed.length < 3) return `<div data-closed="${closed.length}"><p class="past-read">${closed.map((r) => `${esc(r.label)} came to ${esc(r.spent_display)}.`).join(" ")} ${total}</p></div>`;
    return `
      <div data-closed="${closed.length}"><p class="past-read num" data-idle="${total} The dashed line is your budget.">${total} The dashed line is your budget.</p>
        <div class="past"><span class="past-line"></span>${closed
          .map((r, i) => `<button type="button" class="past-col" style="--n: ${i}" data-past="${i}" aria-label="${esc(`${r.label}: ${r.spent_display}`)}"><b></b>${esc(r.label.includes("\u2013") ? r.label : r.label.slice(0, 3))}</button>`)
          .join("")}</div></div>`;
  }

  /** Bars and the dashed line share one scale, so moving the budget moves both. */
  function scale(el, c, cap = c.budget_cents) {
    const bars = [...el.querySelectorAll(".past-col")];
    if (!bars.length) return;
    const closed = c.rounds.closed_rounds.slice(-7);
    const top = Math.max(cap, ...closed.map((r) => r.spent_cents)) * 1.04 || 1;
    bars.forEach((bar, i) => bar.style.setProperty("--v", ((Math.max(closed[i].spent_cents, 0) / top) * 100).toFixed(1)));
    el.querySelector(".past-line").style.setProperty("--at", ((cap / top) * 100).toFixed(1));
  }

  /** A row catches up with the engine where it stands, open or closed. */
  function update(c) {
    const el = box.querySelector(`.budget[data-id="${c.id}"]`);
    if (!el) return;
    const w = words(c);
    el.querySelector("[data-left]").innerHTML = w.left;
    el.querySelector("[data-spent]").innerHTML = w.spent;
    el.querySelector("[data-line]").innerHTML = w.line;
    setRoll(el.querySelector(".step .roll"), c.budget_display);
    el.querySelector(".meter > b")?.style.setProperty("--v", Math.min(w.used || 0, 100));
    // The engine counts past months from when a budget was set, so a changed
    // one starts them again.
    const closed = el.querySelector("[data-closed]");
    if (closed && Number(closed.dataset.closed) !== (c.rounds?.closed_rounds || []).slice(-7).length) {
      closed.outerHTML = past(c) || `<div data-closed="0"><p class="past-read">Past months count from when a budget is set, so they start again from here.</p></div>`;
    }
    scale(el, c);
  }

  // -------------------------------- Presses --------------------------------

  /** Pointing at a past month, or tapping it, reads it out. */
  function read(event) {
    const bar = event.target.closest(".past-col");
    const el = event.target.closest(".budget");
    const line = el?.querySelector(".past-read[data-idle]");
    if (!line) return;
    if (!bar) {
      if (line.dataset.at) line.textContent = line.dataset.idle;
      line.dataset.at = "";
      return;
    }
    if (line.dataset.at === bar.dataset.past) return;
    const round = find(el.dataset.id).rounds.closed_rounds.slice(-7)[bar.dataset.past];
    line.dataset.at = bar.dataset.past;
    line.innerHTML = `${esc(round.label)}: <b>${esc(round.spent_display)}</b>, closed at ${esc(round.result_display)}`;
  }

  function press(event) {
    const at = (selector) => event.target.closest(selector);
    if (at("[data-new]")) return categorySheet(null, () => load());
    const el = at("[data-id]");
    if (!el) return undefined;
    const c = find(el.dataset.id);
    if (at(".past-col")) read(event);
    else if (at("[data-edit]")) categorySheet(c, () => load());
    else if (at("[data-bump]")) bump(el, c, Number(at("[data-bump]").dataset.bump));
    else if (at("[data-type]")) typeBudget(el, c);
    else if (at("[data-every]")) save(c, { budget_amount: plain(c.budget_cents), period_months: Number(at("[data-every]").dataset.every) }, { redraw: true });
    else if (at("[data-drop-budget]")) save(c, { budget_amount: null }, { redraw: true });
    else if (at("[data-fold]")) scale(el, c);
    return undefined;
  }

  /** Ten dollars at a tap. It's saved once the taps stop. */
  function bump(el, c, by) {
    const late = waiting.get(c.id);
    const from = late ? late.cents : c.budget_cents;
    const cents = Math.max(STEP, Math.round((from + by * STEP) / 1));
    if (cents === from) return;
    clearTimeout(late?.timer);
    setRoll(el.querySelector(".step .roll"), shown(cents));
    scale(el, c, cents);
    const now = () => {
      clearTimeout(waiting.get(c.id)?.timer);
      waiting.delete(c.id);
      save(c, { budget_amount: plain(cents), period_months: c.period_months || 1 });
    };
    waiting.set(c.id, { cents, now, timer: setTimeout(now, 700) });
  }

  function typeBudget(el, c) {
    const set = el.querySelector("[data-set]");
    const before = [...set.childNodes];
    const form = document.createElement("form");
    form.className = "budget-type";
    form.innerHTML = `
      <label class="dollar"><span class="sr">Budget for ${esc(c.name)}</span><input class="input" inputmode="decimal" autocomplete="off" value="${c.budget_cents == null ? "" : plain(c.budget_cents)}" placeholder="0.00"></label>
      <button type="submit" class="btn btn-main lit">Save</button><button type="button" class="btn btn-quiet" data-cancel>Cancel</button>`;
    set.replaceChildren(form);
    const input = form.querySelector("input");
    input.focus({ preventScroll: true });
    input.select();
    const back = () => set.replaceChildren(...before);
    form.querySelector("[data-cancel]").addEventListener("click", back);
    input.addEventListener("keydown", (event) => {
      if (event.key !== "Escape") return;
      event.preventDefault();
      back();
    });
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const typed = input.value.trim().replace(/[$,\s]/g, "");
      if (!typed && c.budget_cents == null) return back();
      const button = form.querySelector('[type="submit"]');
      button.disabled = true;
      const done = await save(c, typed ? { budget_amount: typed, period_months: c.period_months || 1 } : { budget_amount: null }, { redraw: true });
      if (!done) button.disabled = false;
      return undefined;
    });
  }

  /** Saves a budget, then lets the engine say what it means for the month. */
  async function save(c, change, { redraw = false, undoing = false } = {}) {
    const before = c.budget_cents == null ? { budget_amount: null } : { budget_amount: plain(c.budget_cents), period_months: c.period_months || 1 };
    const body = change.budget_amount == null ? { budget_amount: null } : { ...change, schedule: "recurring" };
    try {
      await api.updateCategory(c.id, body);
    } catch (err) {
      say(problem(err, "Couldn't save that budget. Try again."), { kind: "problem" });
      update(c);
      return false;
    }
    const mine = ++turn;
    try {
      await fetchAll(mine);
    } catch {
      load(); // the budget is saved; the page says it couldn't catch up
      return true;
    }
    if (mine !== turn) return true;
    const now = find(c.id);
    if (redraw || undoing) await load();
    else update(now);
    say(
      undoing && now.budget_cents != null ? `${now.name} is back to ${now.budget_display} ${every(now.period_months || 1)}` : now.budget_cents == null ? `${now.name} has no budget now` : `${now.name} is now ${now.budget_display} ${every(now.period_months || 1)}`,
      undoing ? {} : { act: { label: "Undo", run: () => save(now, before, { undoing: true }) } },
    );
    return true;
  }
}

// --------------------------------- Words ---------------------------------

/** A budget over more than a month is measured against its own round (Oct–Dec,
 * say), not the month on screen. */
const longRound = (c) => (c.period_months > 1 ? c.rounds?.current_round || null : null);
const facts = (c) => longRound(c) || c;
const done = (c) => facts(c).remaining_cents === 0;

/** The words around the engine's figures: what's left, never a verdict. */
function words(c) {
  const round = longRound(c);
  const now = facts(c);
  const sum = `<b>${esc(now.spent_display ?? "$0.00")}</b>`;
  const over = round ? "" : c.month_elapsed_percent >= 100;
  const when = round ? `in this round, ${esc(round.label)}` : over ? "in all" : "so far";
  if (c.budget_cents == null) {
    return { used: null, mark: null, left: c.spent_cents ? `${sum} spent` : "Nothing yet", spent: `${esc(now.spent_display ?? "$0.00")} spent ${when}`, line: "" };
  }
  const paid = done(c);
  const left = esc(now.remaining_magnitude_display);
  const ends = round ? round.end : monthOf(new Date().toLocaleDateString("en-CA")).end;
  return {
    used: round ? round.used_percent : c.budget_used_percent,
    mark: paid || over ? null : round ? round.elapsed_percent : c.month_elapsed_percent,
    left: paid ? `<b>Paid</b> ${esc(c.budget_display)}` : `<b>${left}</b> ${now.remaining_cents < 0 ? "over" : "left of"} ${esc(c.budget_display)}`,
    spent: `${esc(now.spent_display)} spent ${when}`,
    line: paid || !now.projected_display ? "" : `At this pace, about ${esc(now.projected_display)} by ${longDate(ends)}.`,
  };
}

const problem = (err, fallback) =>
  typeof err.detail === "string" ? err.detail : Array.isArray(err.detail) ? err.detail.map((item) => item.msg).join(" ") : fallback;

// ------------------------------- The sheet -------------------------------

/** Makes a category, or renames one, changes what it counts as, deletes it. */
function categorySheet(c, changed) {
  let kind = c?.kind || "expense";
  openSheet({
    title: c ? c.name : "New category",
    render(body) {
      body.innerHTML = `
        <form class="form">
          <label class="field"><span class="field-label">Name</span><input class="input" id="category-name" autocomplete="off" maxlength="60" value="${esc(c?.name || "")}" placeholder="Coffee"></label>
          <div class="field"><span class="field-label">Counts as</span>${segments("kind", "Counts as", KINDS, kind)}</div>
          <p class="field-error" role="alert" hidden></p>
          <div class="sheet-foot">${c ? `<button type="button" class="btn btn-quiet aside" data-delete>Delete</button>` : ""}
            <button type="button" class="btn btn-quiet" data-cancel>Cancel</button><button type="submit" class="btn btn-main lit">${c ? "Save" : "Add it"}</button></div>
        </form>`;
      const name = body.querySelector("#category-name");
      const error = body.querySelector(".field-error");
      const wrong = (html) => {
        error.innerHTML = html;
        error.hidden = false;
      };
      if (!c) name.focus({ preventScroll: true });
      onSegments(body, "kind", (value) => (kind = value));
      body.querySelector("[data-cancel]").addEventListener("click", closeSheet);
      body.querySelector("form").addEventListener("submit", async (event) => {
        event.preventDefault();
        const typed = name.value.trim();
        if (!typed) return wrong("Give it a name first.");
        if (c && typed === c.name && kind === c.kind) return closeSheet();
        const button = body.querySelector('[type="submit"]');
        button.disabled = true;
        try {
          if (c) await api.updateCategory(c.id, { ...(typed === c.name ? {} : { name: typed }), ...(kind === c.kind ? {} : { kind }) });
          else await api.createCategory(typed, kind);
        } catch (err) {
          button.disabled = false;
          return wrong(err.status === 409 ? `There's already a category called ${esc(typed)}.` : esc(problem(err, "Couldn't save that. Try again.")));
        }
        closeSheet();
        say(c ? `${typed} is saved` : `${typed} is ready to use`);
        return changed();
      });
      body.querySelector("[data-delete]")?.addEventListener("click", () =>
        askIn(body.querySelector(".sheet-foot"), {
          text: `Delete ${c.name}? Its transactions stay.`,
          yes: "Delete",
          no: "Keep it",
          run: async () => {
            try {
              await api.deleteCategory(c.id);
            } catch (err) {
              wrong(
                err.status === 409
                  ? `Some transactions are still filed under it. <a class="link" href="#/transactions?category=${c.id}">Move them first</a>.`
                  : esc(problem(err, "Couldn't delete that. Try again.")),
              );
              return false;
            }
            closeSheet();
            say(`${c.name} is deleted`);
            changed();
            return true;
          },
        }),
      );
    },
  });
}
