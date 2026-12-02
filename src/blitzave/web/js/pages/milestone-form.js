// BlitZave — a milestone, new (#/savings/new?kind=milestone) or existing
// (#/savings/:id). One big target, like Retirement, that owns whole goal
// accounts. The form is small on purpose: a name, a target, an optional
// date. Its accounts are added from here and shown on Savings.
//
// Money is never computed here: the target goes to the engine as typed and
// every figure shown is a *_display string from GET /api/goals. The engine's
// refusals (409 rules, 422 shapes) are shown in its own calm words.

import * as api from "../api.js?v=goals";
import { navigate } from "../router.js";

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function isoDate(d) {
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function showToast(message) {
  const stack = document.getElementById("toast-stack");
  if (!stack) return;
  const toast = document.createElement("div");
  toast.className = "toast";
  toast.textContent = message;
  stack.appendChild(toast);
  requestAnimationFrame(() => toast.classList.add("is-visible"));
  setTimeout(() => {
    toast.classList.remove("is-visible");
    setTimeout(() => toast.remove(), 220);
  }, 3400);
}

function friendlyError(err) {
  const detail = err && err.detail;
  if (Array.isArray(detail)) {
    const text = detail.map((d) => d.msg || "").join(" ");
    return /budget|amount|cents/i.test(text)
      ? "That amount didn't read as money. Try something like 1200000 or 1,200,000."
      : "Something in the form didn't add up. Check each field and try again.";
  }
  const text = String(detail || "");
  if (text.includes("holds goal accounts")) {
    return "This milestone still holds goal accounts. Move them out or delete them first, then it can go.";
  }
  if (text.includes("already exists")) {
    return "You already have a category with that name. Give this milestone a different one.";
  }
  return text || "Couldn't save that. Try again.";
}

export function renderMilestoneForm(root, view, milestone) {
  const editing = milestone !== null;
  const state = {
    name: editing ? milestone.name : "",
    amount: editing ? String(milestone.budget_display || "").replace(/^\$/, "") : "",
    noDate: editing ? !milestone.target_on : true,
    target: (editing && milestone.target_on) || isoDate(new Date(Date.now() + 365 * 86400000)),
  };
  let saving = false;
  let error = "";

  function draw() {
    const canSave = !saving && state.name.trim() && state.amount.trim() && (state.noDate || state.target);
    const focusedId = document.activeElement && document.activeElement.id;
    const accounts = editing ? milestone.accounts : [];
    root.innerHTML = `
      <div class="goal-form-page">
        <header class="savings-intro">
          <p class="eyebrow">${editing ? "Milestone" : "New milestone"}</p>
          <h1 class="savings-intro-title">${editing ? escapeHtml(milestone.name) : "One big target, spread across accounts"}</h1>
          <p class="savings-intro-lede u-tabular">${
            editing
              ? `${escapeHtml(milestone.saved_display)} of ${escapeHtml(milestone.budget_display)} so far.`
              : "Like retirement: a 401(k) and an IRA working toward one number. Set the target here, then add the accounts that count toward it."
          }</p>
        </header>

        <form class="goal-form card" novalidate>
          <div class="goal-form-row">
            <label class="field">
              <span class="field-label">Name</span>
              <input class="input" id="milestone-name" autocomplete="off" maxlength="80"
                     placeholder="Retirement, a house" value="${escapeHtml(state.name)}" />
            </label>
            <label class="field goal-form-amount">
              <span class="field-label">Target</span>
              <span class="goal-money-input">
                <span class="goal-money-prefix" aria-hidden="true">$</span>
                <input class="input u-tabular" id="milestone-amount" inputmode="decimal" autocomplete="off"
                       placeholder="1,200,000" value="${escapeHtml(state.amount)}" />
              </span>
            </label>
          </div>

          <fieldset class="goal-form-group">
            <legend class="field-label">When</legend>
            <label class="field goal-form-date"${state.noDate ? " hidden" : ""}>
              <span class="field-label">Target date</span>
              <input class="input" type="date" id="milestone-target" value="${escapeHtml(state.target)}" />
            </label>
            <label class="goal-no-date">
              <input type="checkbox" id="milestone-no-date" ${state.noDate ? "checked" : ""} />
              <span>No target date</span>
            </label>
          </fieldset>

          ${
            editing
              ? `<fieldset class="goal-form-group">
                  <legend class="field-label">Its accounts</legend>
                  ${
                    accounts.length
                      ? `<ul class="goal-form-owned">${accounts
                          .map(
                            (a) => `<li class="goal-milestone-row">
                              <span class="goal-milestone-row-text">
                                <a class="goal-row-name" href="#/savings/${a.goal_id}">${escapeHtml(a.account_name)}</a>
                                ${a.budget_display ? `<span class="goal-milestone-aim u-tabular">Your aim for this account: ${escapeHtml(a.budget_display)}</span>` : ""}
                              </span>
                              <span class="goal-milestone-balance u-tabular">${escapeHtml(a.balance_display)}</span>
                            </li>`
                          )
                          .join("")}</ul>
                        <p class="field-hint">Open an account to change its aim, or to move it out of this milestone.</p>`
                      : `<p class="field-hint">No accounts yet.</p>`
                  }
                  <a class="link" id="milestone-add" href="#/savings/new?milestone=${milestone.id}">Add an account</a>
                </fieldset>`
              : ""
          }

          ${error ? `<p class="field-error goal-form-error" role="alert">${escapeHtml(error)}</p>` : ""}

          <div class="goal-form-actions">
            ${
              editing
                ? `<div class="goal-form-secondary">
                    <button type="button" class="btn btn-ghost" id="milestone-complete">Mark as complete</button>
                    <button type="button" class="btn btn-quiet goal-delete" id="milestone-delete">Delete milestone</button>
                  </div>`
                : "<span></span>"
            }
            <div class="goal-form-primary">
              <a class="btn btn-quiet" href="#/savings">Cancel</a>
              <button type="submit" class="btn btn-primary" id="milestone-save" ${canSave ? "" : "disabled"}>
                ${saving ? "Saving…" : editing ? "Save changes" : "Save milestone"}
              </button>
            </div>
          </div>
        </form>
      </div>
    `;
    wire();
    if (focusedId) document.getElementById(focusedId)?.focus();
  }

  function wire() {
    const saveBtn = root.querySelector("#milestone-save");
    const refreshSave = () => {
      saveBtn.disabled = !(
        !saving && state.name.trim() && state.amount.trim() && (state.noDate || state.target)
      );
    };
    root.querySelector("#milestone-name").addEventListener("input", (e) => {
      state.name = e.target.value;
      refreshSave();
    });
    root.querySelector("#milestone-amount").addEventListener("input", (e) => {
      state.amount = e.target.value;
      refreshSave();
    });
    root.querySelector("#milestone-target").addEventListener("input", (e) => {
      state.target = e.target.value;
      refreshSave();
    });
    root.querySelector("#milestone-no-date").addEventListener("change", (e) => {
      state.noDate = e.target.checked;
      draw();
    });
    root.querySelector(".goal-form").addEventListener("submit", (e) => {
      e.preventDefault();
      save();
    });
    root.querySelector("#milestone-complete")?.addEventListener("click", complete);
    root.querySelector("#milestone-delete")?.addEventListener("click", remove);
  }

  async function save() {
    const plan = {
      budget_amount: state.amount.trim(),
      schedule: "once",
      target_on: state.noDate ? null : state.target,
    };
    saving = true;
    error = "";
    draw();
    try {
      if (editing) {
        await api.updateCategory(milestone.id, { name: state.name.trim(), ...plan });
        showToast(`${state.name.trim()} is saved.`);
        navigate("/savings");
      } else {
        const made = await api.createCategory(state.name.trim(), "savings", { ...plan, is_milestone: true });
        showToast(`${state.name.trim()} is ready. Add the accounts that count toward it.`);
        navigate(`/savings/${made.id}`);
      }
    } catch (err) {
      saving = false;
      error = friendlyError(err);
      draw();
    }
  }

  async function complete() {
    try {
      await api.updateCategory(milestone.id, { completed_on: isoDate(new Date()) });
      showToast(`${milestone.name} is marked complete. Its accounts are free for what's next.`);
      navigate("/savings");
    } catch (err) {
      error = friendlyError(err);
      draw();
    }
  }

  async function remove() {
    if (!window.confirm(`Delete ${milestone.name}? The money stays in its accounts; only the milestone goes.`)) return;
    try {
      await api.deleteCategory(milestone.id);
      showToast(`${milestone.name} is deleted.`);
      navigate("/savings");
    } catch (err) {
      error = friendlyError(err);
      draw();
    }
  }

  draw();
}
