// BlitZave — a goal, new (#/savings/new) or existing (#/savings/:id).
//
// The form asks in the order that keeps goals healthy (design canvas, third
// pass): what it is → how important → where it lives → when. The account
// list does the teaching. A critical goal can only pick an empty goal
// account, and one that's taken shows who holds it, so the rules are visible
// before anyone trips over them. Strict (maintainer call, 2026-11-06): with
// no empty goal account, a critical goal can't be saved. The engine's 409s
// are the backstop, not the guide.
//
// Query params for a new goal: ?account=ACT-…&level=regular|critical, or
// ?milestone=ID to add an account to that milestone. That one asks only what
// it needs: which account, its name, and an aim if you want one. What level
// it is and when it's due are the milestone's business.
//
// #/savings/:id for a milestone is its own page (milestone-detail.js), and
// its form with ?edit=1 (milestone-form.js).
//
// Money is never computed here: the amount goes to the engine as typed, and
// every figure shown is a *_display string from GET /api/goals.

// Versioned import: a tab left open across an update still holds the old
// api.js, which lacks the goal and export calls (LESSONS.md 13).
import * as api from "../api.js?v=goals";
import { navigate } from "../router.js";
import { accountName, accountSource } from "../components/account-name.js";
import {
  backLinkMarkup,
  capitalized,
  completedListMarkup,
  completedText,
  escapeHtml,
} from "../components/goal-parts.js";
import { renderMilestone } from "./milestone-detail.js";
import { renderMilestoneForm } from "./milestone-form.js";

const LEVELS = [
  {
    value: "critical",
    title: "Critical",
    body: "Can't go without it. An emergency fund, months of runway, a down payment, education.",
  },
  { value: "regular", title: "Regular", body: "Nice to have. Trips, gadgets, treats." },
];
const PERIODS = [1, 2, 3, 4, 6, 12];

function isoDate(d) {
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function sixMonthsOut() {
  const d = new Date();
  d.setMonth(d.getMonth() + 6);
  return isoDate(d);
}

function joinNames(names) {
  if (names.length <= 1) return names.join("");
  return `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}

function showToast(message, kind = "default") {
  const stack = document.getElementById("toast-stack");
  if (!stack) return;
  const toast = document.createElement("div");
  toast.className = kind === "danger" ? "toast toast-danger" : "toast";
  toast.textContent = message;
  stack.appendChild(toast);
  requestAnimationFrame(() => toast.classList.add("is-visible"));
  setTimeout(() => {
    toast.classList.remove("is-visible");
    setTimeout(() => toast.remove(), 220);
  }, 3400);
}

// The engine's refusals, said the way a friend would.
function friendlyError(err) {
  const detail = err && err.detail;
  if (Array.isArray(detail)) {
    const text = detail.map((d) => d.msg || "").join(" ");
    if (/budget|amount|cents/i.test(text)) {
      return "That amount didn't read as money. Try something like 1200 or 1,200.50.";
    }
    return "Something in the form didn't add up. Check each field and try again.";
  }
  const text = String(detail || "");
  if (text.includes("to itself")) {
    return "That account holds another goal now. A critical goal needs an account to itself.";
  }
  if (text.includes("targeted savings")) {
    return "That account isn't a goal account anymore. Pick another one.";
  }
  if (text.includes("open milestone")) {
    return "That milestone is complete. Take it back to saving first.";
  }
  if (text.includes("holds goal accounts")) {
    return "It still has the accounts below. Delete those first, then it can go.";
  }
  if (text.includes("a goal outside a milestone needs an amount")) {
    return "Outside a milestone, a goal needs an amount of its own. Add one and save again.";
  }
  if (text.includes("milestone")) {
    return text.charAt(0).toUpperCase() + text.slice(1) + (/[.!?]$/.test(text) ? "" : ".");
  }
  if (text.includes("already exists")) {
    return "You already have a category with that name. Give this goal a different one.";
  }
  if (text.includes("still used by transactions")) {
    return "Some transactions are filed under this goal. Recategorize them first, then delete it.";
  }
  return text || "Couldn't save that. Try again.";
}

export async function render(root, params = {}) {
  root.innerHTML = `
    <div class="goal-form-page">
      <div class="skeleton" style="width: 40%; height: 2em;"></div>
      <div class="skeleton skeleton-text" style="width: 60%; margin-top: 16px;"></div>
    </div>
  `;

  let view;
  try {
    view = await api.listGoals();
  } catch (err) {
    root.innerHTML = `
      <div class="empty-state">
        <p class="empty-state-title">Couldn't load your goal accounts</p>
        <p class="empty-state-body">${escapeHtml((err && err.detail) || "Something went wrong reaching BlitZave.")}</p>
        <a class="btn btn-ghost" href="#/savings">Back to Savings</a>
      </div>
    `;
    return;
  }

  if (params.id === undefined) {
    if (params.kind === "milestone") renderMilestoneForm(root, null);
    else renderForm(root, view, null, params);
    return;
  }

  const id = Number(params.id);
  const milestone = (view.milestones || []).find((m) => m.id === id);
  if (milestone) {
    if (params.edit) renderMilestoneForm(root, milestone);
    else renderMilestone(root, milestone, completedIn(view, milestone));
    return;
  }
  const active = view.accounts.flatMap((home) => home.goals).find((g) => g.id === id);
  const done = view.completed.find((g) => g.id === id);
  if (active) renderForm(root, view, active, params);
  else if (done) renderCompleted(root, done, view);
  else {
    root.innerHTML = `
      <div class="empty-state">
        <p class="empty-state-title">That goal isn't here anymore</p>
        <p class="empty-state-body">It may have been deleted, or turned back into a plain category.</p>
        <a class="btn btn-ghost" href="#/savings">Back to Savings</a>
      </div>
    `;
  }
}

// --- the form ---------------------------------------------------------------------

function renderForm(root, view, goal, params) {
  const editing = goal !== null;
  const milestones = view.milestones || [];
  const milestoneOf = (id) => milestones.find((m) => m.id === id) || null;
  // The milestone this new account joins, when that's what we're here for.
  const addingTo = editing ? null : milestoneOf(Number(params.milestone));
  const state = editing
    ? {
        name: goal.name,
        amount: goal.budget_display || "",
        milestone: goal.milestone_id ?? null,
        level: goal.goal_level,
        account: goal.account_id,
        mode: goal.schedule === "recurring" ? "recurring" : "once",
        target: goal.target_on || sixMonthsOut(),
        // A one-time goal can go without a date (an emergency fund, say).
        noDate: goal.schedule !== "recurring" && !goal.target_on,
        period: goal.period_months || 3,
        end: goal.ends_on || "",
      }
    : {
        name: "",
        amount: "",
        milestone: addingTo ? addingTo.id : null,
        level: addingTo
          ? "critical"
          : params.level === "critical" || params.level === "regular" ? params.level : null,
        account: params.account || null,
        mode: "once",
        target: sixMonthsOut(),
        noDate: false,
        period: 3,
        end: "",
      };
  const selfId = editing ? goal.id : null;
  const inMilestone = () => state.level === "critical" && state.milestone !== null;
  const needsAmount = () => !inMilestone();
  // The milestone this belongs to, or is joining. Back leads there, or to Savings.
  const parent = addingTo || (editing ? milestoneOf(goal.milestone_id) : null);
  const backTo = parent ? `/savings/${parent.id}` : "/savings";
  let saving = false;
  let error = "";

  // What each account can take, worked out from who already lives there.
  function homes() {
    const toward = (inMilestone() && milestoneOf(state.milestone)?.name) || "this one";
    return view.accounts.map((home) => {
      const others = home.goals.filter((g) => g.id !== selfId);
      const critical = others.find((g) => g.goal_level === "critical");
      const owner = critical && milestoneOf(critical.milestone_id);
      let note;
      if (owner) note = `Part of ${owner.name}`;
      else if (critical) note = `${critical.name}'s own account`;
      else if (others.length) note = `Shared by ${joinNames(others.map((g) => g.name))}`;
      else if (editing && home.id === goal.account_id) note = "It lives here now.";
      else if (home.balance_display) note = `No goals yet. Its ${home.balance_display} counts toward ${toward}.`;
      else note = "No goals yet.";
      const open = state.level === "critical" ? others.length === 0 : !critical;
      return { home, others, note, open };
    }).sort((a, b) => b.open - a.open); // the ones it can have come first
  }

  function placeNote(choices) {
    const chosen = choices.find((c) => c.home.id === state.account && c.open);
    if (!chosen || state.level !== "regular") return "";
    if (editing && goal.account_id === state.account) return "It keeps its place in line.";
    if (!chosen.others.length) return "It's the only goal here, so it fills first.";
    return `It joins the end of the line, after ${joinNames(chosen.others.map((g) => g.name))}. You can change the order on Savings.`;
  }

  function draw() {
    const choices = homes();
    // A level change can close the account that was picked.
    if (state.account && !choices.some((c) => c.home.id === state.account && c.open)) {
      if (state.level) state.account = null;
    }
    const anyOpen = choices.some((c) => c.open);
    const canSave =
      !saving && state.level && state.account && anyOpen && state.name.trim() &&
      (state.amount.trim() || !needsAmount());
    const focusedId = document.activeElement && document.activeElement.id;

    root.innerHTML = `
      <div class="goal-form-page">
        ${backLinkMarkup(`#${backTo}`, parent ? parent.name : "Savings")}
        <header class="savings-intro">
          <p class="eyebrow">${editing ? "Goal" : addingTo ? "Milestone" : "New goal"}</p>
          <h1 class="savings-intro-title">${
            editing
              ? escapeHtml(goal.name)
              : addingTo
                ? `Add an account to ${escapeHtml(addingTo.name)}`
                : "Something you're saving toward"
          }</h1>
          ${
            editing
              ? `<p class="savings-intro-lede u-tabular">${introMarkup()}</p>`
              : addingTo
                ? `<p class="savings-intro-lede">Everything it holds counts toward the milestone's ${escapeHtml(addingTo.budget_display)}.</p>`
                : ""
          }
        </header>

        <form class="goal-form card" novalidate>
          ${
            addingTo
              ? homeGroupMarkup(choices, anyOpen) + (anyOpen ? nameRowMarkup() : "")
              : `${nameRowMarkup()}
                 ${levelGroupMarkup()}
                 ${state.level === "critical" && milestones.length ? milestoneGroupMarkup() : ""}
                 ${state.level ? homeGroupMarkup(choices, anyOpen) : ""}`
          }

          ${
            state.level && anyOpen && !inMilestone()
              ? `
          <fieldset class="goal-form-group">
            <legend class="field-label">When</legend>
            <div class="goal-segmented" role="radiogroup" aria-label="When">
              <button type="button" role="radio" id="goal-mode-once" aria-checked="${state.mode === "once"}"
                      class="goal-segment${state.mode === "once" ? " is-selected" : ""}" data-mode="once">One time</button>
              <button type="button" role="radio" id="goal-mode-recurring" aria-checked="${state.mode === "recurring"}"
                      class="goal-segment${state.mode === "recurring" ? " is-selected" : ""}" data-mode="recurring">Recurring</button>
            </div>
            ${
              state.mode === "once"
                ? `
              <label class="field goal-form-date"${state.noDate ? " hidden" : ""}>
                <span class="field-label">Target date</span>
                <input class="input" type="date" id="goal-target" value="${escapeHtml(state.target)}" />
                ${editing ? "" : `<span class="field-hint">Starts six months out. Change it to whenever you need it.</span>`}
              </label>
              <label class="goal-no-date">
                <input type="checkbox" id="goal-no-date" ${state.noDate ? "checked" : ""} />
                <span>No target date</span>
              </label>
              ${state.noDate ? `<p class="field-hint goal-no-date-hint">It's an amount to keep, not one due by a day. Good for an emergency fund.</p>` : ""}`
                : `
              <div class="field">
                <span class="field-label">Every</span>
                <div class="goal-periods">
                  ${PERIODS.map(
                    (p) => `<button type="button" class="chip goal-period${state.period === p ? " chip-accent" : ""}"
                                    id="goal-period-${p}" data-period="${p}" aria-pressed="${state.period === p}">
                              ${p === 1 ? "month" : `${p} months`}</button>`
                  ).join("")}
                </div>
                <span class="field-hint">Rounds follow the calendar, so ${state.period === 12 ? "each round is a calendar year" : state.period === 1 ? "each round is a calendar month" : `a ${state.period}-month round starts in January`}.</span>
              </div>
              <label class="field goal-form-date">
                <span class="field-label">End date (optional)</span>
                <input class="input" type="date" id="goal-end" value="${escapeHtml(state.end)}" />
              </label>`
            }
          </fieldset>`
              : ""
          }

          ${error ? `<p class="field-error goal-form-error" role="alert">${escapeHtml(error)}</p>` : ""}

          <div class="goal-form-actions">
            ${
              editing
                ? `<div class="goal-form-secondary">
                    <button type="button" class="btn btn-ghost" id="goal-bought">${parent ? "Mark as complete" : "Mark as bought"}</button>
                    <button type="button" class="btn btn-quiet goal-delete" id="goal-delete">Delete goal</button>
                  </div>`
                : "<span></span>"
            }
            <div class="goal-form-primary">
              <a class="btn btn-quiet" href="#${backTo}">Cancel</a>
              ${
                addingTo && !anyOpen
                  ? `<a class="btn btn-primary" href="#/accounts">Go to Accounts</a>`
                  : `<button type="submit" class="btn btn-primary" id="goal-save" ${canSave ? "" : "disabled"}>
                      ${saving ? "Saving…" : editing ? "Save changes" : addingTo ? "Add account" : "Save goal"}
                    </button>`
              }
            </div>
          </div>
        </form>
      </div>
    `;

    wire();
    if (focusedId) document.getElementById(focusedId)?.focus();
  }

  // How far it is, in which account, and the milestone it's part of.
  function introMarkup() {
    const lives = view.accounts.find((a) => a.id === goal.account_id);
    const saved = goal.budget_display
      ? `${escapeHtml(goal.saved_display)} of ${escapeHtml(goal.budget_display)} so far`
      : `${escapeHtml(goal.saved_display)} so far`;
    const where = lives
      ? `, in <a class="link" href="#/accounts/${encodeURIComponent(lives.id)}">${escapeHtml(accountName(lives))}</a>`
      : "";
    return `${saved}${where}.${parent ? ` Part of ${escapeHtml(parent.name)}.` : ""}`;
  }

  function nameRowMarkup() {
    return `
      <div class="goal-form-row">
        <div class="field">
          <label class="field-label" for="goal-name">Name</label>
          <input class="input" id="goal-name" autocomplete="off" maxlength="80"
                 placeholder="${inMilestone() ? "Online savings, credit union" : "PS5, Japan trip, emergency fund"}"
                 aria-describedby="goal-name-hint" value="${escapeHtml(state.name)}" />
          <span class="field-hint" id="goal-name-hint">${
            inMilestone() ? "What it's called in Transactions. The account keeps its own name." : ""
          }</span>
        </div>
        <div class="field goal-form-amount">
          <label class="field-label" for="goal-amount">${inMilestone() ? "Your aim for it (optional)" : "Amount"}</label>
          <span class="goal-money-input">
            <span class="goal-money-prefix" aria-hidden="true">$</span>
            <input class="input u-tabular" id="goal-amount" inputmode="decimal" autocomplete="off"
                   placeholder="${inMilestone() ? "15,000" : "1,200"}"
                   aria-describedby="goal-amount-hint" value="${escapeHtml(String(state.amount).replace(/^\$/, ""))}" />
          </span>
          <span class="field-hint" id="goal-amount-hint">${inMilestone() ? "Only helps you balance the accounts." : ""}</span>
        </div>
      </div>
    `;
  }

  function levelGroupMarkup() {
    return `
      <fieldset class="goal-form-group">
        <legend class="field-label">How important is it?</legend>
        <div class="goal-choice-grid">
          ${LEVELS.map(
            (l) => `
            <label class="goal-choice${state.level === l.value ? " is-selected" : ""}">
              <input type="radio" name="goal-level" id="goal-level-${l.value}" value="${l.value}"
                     ${state.level === l.value ? "checked" : ""} />
              <span class="goal-choice-title">${l.title}</span>
              <span class="goal-choice-body">${l.body}</span>
            </label>`
          ).join("")}
        </div>
      </fieldset>
    `;
  }

  function milestoneGroupMarkup() {
    const leaving = editing && goal.milestone_id !== null && state.milestone === null;
    return `
      <fieldset class="goal-form-group">
        <legend class="field-label">Part of a milestone?</legend>
        <select class="select" id="goal-milestone" aria-label="Milestone">
          <option value="">No, a goal of its own</option>
          ${milestones
            .map((m) => `<option value="${m.id}"${state.milestone === m.id ? " selected" : ""}>${escapeHtml(m.name)}</option>`)
            .join("")}
        </select>
        <p class="field-hint">${
          leaving
            ? "On its own, it needs an amount of its own. Add one above."
            : state.milestone !== null
              ? "The milestone's target is what counts."
              : "A milestone is one big target spread across whole accounts, like an emergency fund kept at two banks."
        }</p>
      </fieldset>
    `;
  }

  function homeGroupMarkup(choices, anyOpen) {
    const blocked = addingTo
      ? `It needs a goal account of its own, and there isn't a free one right now. On Accounts,
         open an account's menu and choose <strong>Goal account</strong>. It shows up here after that.`
      : state.level === "critical"
        ? `Every goal account already holds goals, and a critical goal needs one to itself.
           Open a new savings account at your bank, or pick one you already have, and mark it
           as a <strong>Goal account</strong> on <a class="link" href="#/accounts">Accounts</a>.
           It shows up here after that.`
        : `Every goal account here belongs to a critical goal. Mark another savings account
           as a <strong>Goal account</strong> on <a class="link" href="#/accounts">Accounts</a>
           to give this goal a home.`;
    const place = placeNote(choices);
    return `
      <fieldset class="goal-form-group">
        <legend class="field-label">${addingTo ? "Which account?" : "Where it lives"}</legend>
        <div class="goal-homes">
          ${choices
            .map(
              (c) => `
            <label class="goal-home${c.open ? "" : " is-closed"}${state.account === c.home.id && c.open ? " is-selected" : ""}">
              <input type="radio" name="goal-home" id="goal-home-${escapeHtml(c.home.id)}" value="${escapeHtml(c.home.id)}"
                     ${state.account === c.home.id && c.open ? "checked" : ""} ${c.open ? "" : "disabled"} />
              <span class="goal-home-text">
                <span class="goal-home-name">${escapeHtml(accountName(c.home))}${
                  accountSource(c.home) ? ` <span class="goal-home-source">· ${escapeHtml(accountSource(c.home))}</span>` : ""
                }</span>
                <span class="goal-home-note">${escapeHtml(c.note)}</span>
              </span>
              <span class="goal-home-balance u-tabular">${escapeHtml(c.home.balance_display ?? "")}</span>
            </label>`
            )
            .join("")}
        </div>
        ${anyOpen ? "" : `<p class="goal-form-blocked">${blocked}</p>`}
        ${place ? `<p class="field-hint goal-form-place">${escapeHtml(place)}</p>` : ""}
      </fieldset>
    `;
  }

  function wire() {
    const form = root.querySelector(".goal-form");
    const saveBtn = root.querySelector("#goal-save");
    const refreshSave = () => {
      const choices = homes();
      saveBtn.disabled = !(
        !saving && state.level && state.account && choices.some((c) => c.open) &&
        state.name.trim() && (state.amount.trim() || !needsAmount())
      );
    };

    root.querySelector("#goal-name")?.addEventListener("input", (e) => {
      state.name = e.target.value;
      refreshSave();
    });
    root.querySelector("#goal-amount")?.addEventListener("input", (e) => {
      state.amount = e.target.value;
      refreshSave();
    });
    root.querySelectorAll('input[name="goal-level"]').forEach((input) =>
      input.addEventListener("change", () => {
        state.level = input.value;
        if (state.level === "regular") state.milestone = null;
        error = "";
        draw();
      })
    );
    root.querySelectorAll('input[name="goal-home"]').forEach((input) =>
      input.addEventListener("change", () => {
        state.account = input.value;
        error = "";
        draw();
      })
    );
    root.querySelector("#goal-milestone")?.addEventListener("change", (e) => {
      state.milestone = e.target.value ? Number(e.target.value) : null;
      error = "";
      draw();
    });
    root.querySelectorAll("[data-mode]").forEach((btn) =>
      btn.addEventListener("click", () => {
        state.mode = btn.dataset.mode;
        draw();
      })
    );
    root.querySelectorAll("[data-period]").forEach((btn) =>
      btn.addEventListener("click", () => {
        state.period = Number(btn.dataset.period);
        draw();
      })
    );
    root.querySelector("#goal-target")?.addEventListener("input", (e) => {
      state.target = e.target.value;
    });
    root.querySelector("#goal-no-date")?.addEventListener("change", (e) => {
      state.noDate = e.target.checked;
      error = "";
      draw();
    });
    root.querySelector("#goal-end")?.addEventListener("input", (e) => {
      state.end = e.target.value;
    });

    form.addEventListener("submit", (e) => {
      e.preventDefault();
      save();
    });
    root.querySelector("#goal-bought")?.addEventListener("click", markBought);
    root.querySelector("#goal-delete")?.addEventListener("click", remove);
  }

  async function save() {
    if (!inMilestone() && state.mode === "once" && !state.noDate && !state.target) {
      error = "Pick a target date, or tick No target date.";
      draw();
      return;
    }
    const plan =
      state.mode === "once"
        ? { schedule: "once", target_on: state.noDate ? null : state.target }
        : { schedule: "recurring", period_months: state.period, ...(state.end ? { ends_on: state.end } : {}) };
    const amount = state.amount.trim();
    let body;
    if (inMilestone()) {
      // The milestone's target counts; a child's own amount is an optional aim.
      body = {
        goal_level: "critical",
        account_id: state.account,
        milestone_id: state.milestone,
        ...(amount
          ? { budget_amount: amount, schedule: "once" }
          : editing ? { budget_amount: null } : {}),
      };
    } else {
      body = {
        budget_amount: amount,
        ...plan,
        goal_level: state.level,
        account_id: state.account,
        ...(editing && goal.milestone_id !== null ? { milestone_id: null } : {}),
      };
    }
    saving = true;
    error = "";
    draw();
    try {
      if (editing) {
        await api.updateCategory(goal.id, { name: state.name.trim(), ...body });
        showToast(`${state.name.trim()} is saved.`);
      } else {
        await api.createCategory(state.name.trim(), "savings", body);
        showToast(
          addingTo
            ? `${state.name.trim()} counts toward ${addingTo.name} now.`
            : `${state.name.trim()} has a home.`
        );
      }
      navigate(inMilestone() ? `/savings/${state.milestone}` : "/savings");
    } catch (err) {
      saving = false;
      error = friendlyError(err);
      // An account may have filled up since the page loaded: show it as it is now.
      if (err && err.status === 409) {
        try {
          view = await api.listGoals();
        } catch {
          // Keep the list we have.
        }
      }
      draw();
    }
  }

  async function markBought() {
    try {
      await api.updateCategory(goal.id, { completed_on: isoDate(new Date()) });
      showToast(`${goal.name} is marked as ${parent ? "complete" : "bought"}. Its account is free for what's next.`);
      navigate(backTo);
    } catch (err) {
      error = friendlyError(err);
      draw();
    }
  }

  async function remove() {
    if (!window.confirm(`Delete ${goal.name}? The money stays in its account; only the goal goes.`)) return;
    try {
      await api.deleteCategory(goal.id);
      showToast(`${goal.name} is deleted.`);
      navigate(backTo);
    } catch (err) {
      error = friendlyError(err);
      draw();
    }
  }

  draw();
}

// --- what's completed: a goal, a milestone, or an account in one -------------------

function completedIn(view, milestone) {
  return view.completed.filter((goal) => goal.milestone_id === milestone.id);
}

function renderCompleted(root, goal, view) {
  const noun = goal.is_milestone ? "milestone" : "goal";
  const parts = goal.is_milestone ? completedIn(view, goal) : [];
  const parent = [...(view.milestones || []), ...view.completed].find((m) => m.id === goal.milestone_id);
  const home = view.accounts.find((account) => account.id === goal.account_id);
  const backTo = parent ? `/savings/${parent.id}` : "/savings";
  // An account can't go back into a milestone that's complete itself.
  const canReopen = !parent || !parent.completed_on;

  const facts = parent
    ? [completedText(goal), home && `in ${accountName(home)}`]
    : [goal.budget_display, completedText(goal)];
  const lede = capitalized(facts.filter(Boolean).join(", "));

  let note =
    "It no longer shares its account's money. If it wasn't bought after all, it can go back to saving at the end of its account's line.";
  if (goal.is_milestone) {
    note =
      "Its accounts no longer count toward it. If it isn't finished after all, it can go back to saving, and then so can each account.";
  } else if (parent && canReopen) {
    note = `It no longer counts toward ${parent.name}. If it isn't finished after all, it can go back.`;
  } else if (parent) {
    note = `It was completed with ${parent.name}. If it isn't finished after all, take ${parent.name} back to saving first.`;
  }

  root.innerHTML = `
    <div class="goal-form-page">
      ${backLinkMarkup(`#${backTo}`, parent ? parent.name : "Savings")}
      <header class="savings-intro">
        <p class="eyebrow">Completed</p>
        <h1 class="savings-intro-title">${escapeHtml(goal.name)}</h1>
        <p class="savings-intro-lede u-tabular">${escapeHtml(lede)}.</p>
      </header>
      <div class="goal-form card">
        <p class="goal-form-note">${escapeHtml(note)}</p>
        <p class="field-error goal-form-error" role="alert" hidden></p>
        <div class="goal-form-actions">
          <button type="button" class="btn btn-quiet goal-delete" id="goal-delete">Delete ${noun}</button>
          <div class="goal-form-primary">
            <a class="btn btn-quiet" href="#${backTo}">Back</a>
            ${canReopen ? `<button type="button" class="btn btn-ghost" id="goal-reopen">Back to saving</button>` : ""}
          </div>
        </div>
      </div>
      ${
        parts.length
          ? `<section class="goal-page-done" aria-labelledby="goal-parts-h">
              <h2 class="goal-page-h" id="goal-parts-h">Its accounts</h2>
              ${completedListMarkup(parts)}
            </section>`
          : ""
      }
    </div>
  `;
  const errorEl = root.querySelector(".goal-form-error");
  const fail = (err) => {
    errorEl.hidden = false;
    errorEl.textContent = friendlyError(err);
  };
  root.querySelector("#goal-reopen")?.addEventListener("click", async () => {
    try {
      await api.updateCategory(goal.id, { completed_on: null });
      showToast(`${goal.name} is saving again.`);
      // A milestone's page is at this same address, so draw it here.
      if (goal.is_milestone) render(root, { id: goal.id });
      else navigate(backTo);
    } catch (err) {
      fail(err);
    }
  });
  root.querySelector("#goal-delete").addEventListener("click", async () => {
    if (!window.confirm(`Delete ${goal.name}? Only the ${noun} goes; its history stays in your transactions.`)) return;
    try {
      await api.deleteCategory(goal.id);
      showToast(`${goal.name} is deleted.`);
      navigate(backTo);
    } catch (err) {
      fail(err);
    }
  });
}
