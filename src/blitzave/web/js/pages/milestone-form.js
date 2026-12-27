// BlitZave — a milestone's sheet, new (#/savings?new=milestone) or existing
// (#/savings/:id?edit=1). One big target, like Retirement, that owns whole
// goal accounts. The form is small on purpose: a name, a target, a date if
// you want one. Its accounts live on its own page (milestone-detail.js).
//
// Money is never computed here: the target goes to the engine as typed.

import * as api from "../api.js?v=goals";
import { navigate } from "../router.js";
import { closeSheet } from "../sheet.js";
import { esc, foldId, say, setFold } from "../ui.js";
import { askDelete, datePicker, friendlyError, isoDate, saved, sheetOver, wireDatePicker } from "./goal-form.js";

export function milestoneSheet(milestone, sheets) {
  const editing = Boolean(milestone);
  const dateId = foldId();
  const state = {
    name: milestone?.name || "",
    amount: (milestone?.budget_display || "").replace(/^\$/, ""),
    dated: Boolean(milestone?.target_on),
    target: milestone?.target_on || "",
  };

  sheetOver(sheets, editing ? milestone.name : "One big target, across accounts", (body) => {
    body.innerHTML = `
      ${editing ? "" : `<p class="sheet-lede">Like an emergency fund kept at two banks. Set the target here, then add the accounts that count toward it.</p>`}
      <form class="form" novalidate>
        <div class="two">
          <label><span>Name</span><input class="input" id="milestone-name" maxlength="80" autocomplete="off" placeholder="Safety net" value="${esc(state.name)}"></label>
          <label><span>Target</span><span class="dollar" style="margin: 0"><input class="input num" id="milestone-amount" inputmode="decimal" autocomplete="off" placeholder="30,000" value="${esc(state.amount)}"></span></label>
        </div>
        <div>
          <div class="row-switch"><strong id="milestone-dated">Aim for a date</strong>
            <button type="button" class="switch" role="switch" aria-checked="${state.dated}" aria-labelledby="milestone-dated" aria-controls="${dateId}" data-dated></button></div>
          <div class="fold${state.dated ? " is-open" : ""}" id="${dateId}"><div class="in">${datePicker("milestone-target", state.target)}</div></div>
        </div>
        <p class="field-error" role="alert" data-error hidden></p>
        <div class="sheet-foot">
          ${editing
            ? `<button type="button" class="btn btn-quiet aside" id="milestone-delete">Delete</button>
               <button type="button" class="btn btn-well lit" id="milestone-complete">It's complete</button>`
            : `<button type="button" class="btn btn-quiet" data-cancel>Cancel</button>`}
          <button type="submit" class="btn btn-main lit" id="milestone-save">${editing ? "Save" : "Save milestone"}</button>
        </div>
      </form>`;
    const q = (selector) => body.querySelector(selector);
    const saveButton = q("#milestone-save");
    const problem = (text) => {
      q("[data-error]").hidden = !text;
      q("[data-error]").textContent = text;
    };
    const ready = () => {
      saveButton.disabled = !state.name.trim() || !state.amount.trim() || (state.dated && !state.target);
    };
    q("#milestone-name").addEventListener("input", (event) => ((state.name = event.target.value), ready()));
    q("#milestone-amount").addEventListener("input", (event) => ((state.amount = event.target.value), ready()));
    wireDatePicker(document.getElementById(dateId), (iso) => ((state.target = iso), ready()));
    q("[data-dated]").addEventListener("click", (event) => {
      state.dated = !state.dated;
      setFold(event.currentTarget, state.dated);
      event.currentTarget.setAttribute("aria-checked", String(state.dated));
      event.currentTarget.removeAttribute("aria-expanded");
      if (state.dated && !state.target) q("[data-by]:last-child").click();
      ready();
    });

    q("form").addEventListener("submit", async (event) => {
      event.preventDefault();
      if (saveButton.disabled) return;
      saveButton.disabled = true;
      const name = state.name.trim();
      const plan = { budget_amount: state.amount.trim(), schedule: "once", target_on: state.dated ? state.target : null };
      try {
        if (editing) {
          await api.updateCategory(milestone.id, { name, ...plan });
          await saved(sheets, `${name} is saved`);
        } else {
          const made = await api.createCategory(name, "savings", { ...plan, is_milestone: true });
          closeSheet();
          say(`${name} is saved`);
          navigate(`/savings/${made.id}`);
        }
      } catch (err) {
        problem(friendlyError(err));
        ready();
      }
    });
    q("[data-cancel]")?.addEventListener("click", closeSheet);
    q("#milestone-complete")?.addEventListener("click", async () => {
      try {
        await api.updateCategory(milestone.id, { completed_on: isoDate(new Date()) });
      } catch (err) {
        problem(friendlyError(err));
        return;
      }
      await saved(sheets, `${milestone.name} is complete. Its accounts are free for what's next`);
    });
    q("#milestone-delete")?.addEventListener("click", () =>
      askDelete(body, milestone, `Delete ${milestone.name}? The money stays in its accounts; only the milestone goes.`, sheets, problem),
    );
    ready();
    if (!editing) setTimeout(() => q("#milestone-name").focus({ preventScroll: true }), 240);
  });
}
