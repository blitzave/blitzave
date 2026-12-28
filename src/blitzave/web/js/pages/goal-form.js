// BlitZave — the goal sheets: a new goal, one you have, or one that's done.
// Each opens over the page it belongs to (Savings, or a milestone's own page)
// and the address keeps up, so a link or a reload finds it again:
//
//   #/savings?new=goal               a new goal (&account=ACT-…, &level=critical)
//   #/savings?new=milestone          a new milestone (milestone-form.js)
//   #/savings?goal=12                a goal, or a completed one
//   #/savings/7?new=account          an account to add to milestone 7
//   #/savings/7?edit=1               milestone 7 itself
//
// #/savings/7 on its own is milestone 7's page (milestone-detail.js); for any
// other goal it opens the goal's sheet over Savings. Older addresses
// (#/savings/new?…) lead to the same sheets.
//
// The form asks in the order that keeps goals healthy: what it is, how
// important, where it lives, when. The list of accounts does the teaching. A
// goal you can't go without can only pick an empty goal account, and one
// that's taken shows who holds it, so the rules are visible before anyone
// trips over them. Strict (maintainer call, 2026-11-06): with no empty goal
// account, such a goal can't be saved. The engine's 409s are the backstop.
//
// Money is never computed here: the amount goes to the engine as typed, and
// every figure shown is a *_display string from GET /api/goals.

// Versioned import: a tab left open across an update still holds the old
// api.js, which lacks the goal and export calls (LESSONS.md 13).
import * as api from "../api.js?v=goals";
import { accountName, accountSource } from "../components/account-name.js";
import { completedFacts, completedRow, completedText } from "../components/goal-parts.js";
import { navigate } from "../router.js";
import { closeSheet, openSheet, sheetIsOpen } from "../sheet.js";
import { askIn, chev, esc, foldId, onSegments, say, segments, setFold, trouble } from "../ui.js";
import { renderMilestone } from "./milestone-detail.js";
import { milestoneSheet } from "./milestone-form.js";

const LEVELS = {
  critical: "An emergency fund, a down payment, education. It gets an account to itself.",
  regular: "Trips, gadgets, treats. It shares an account and fills in line with the others.",
};
const PERIODS = [1, 2, 3, 4, 6, 12];

// ------------------------------- Addresses -------------------------------

/** #/savings/new and #/savings/:id. */
export async function render(root, params = {}) {
  if (params.id === undefined) {
    const { kind, milestone, ...rest } = params;
    const query = new URLSearchParams({ new: milestone ? "account" : kind === "milestone" ? "milestone" : "goal", ...rest });
    window.location.replace(`#/savings${milestone ? `/${milestone}` : ""}?${query}`);
    return;
  }
  let view;
  try {
    view = await api.listGoals();
  } catch (err) {
    trouble(root, "Couldn't load that goal", err, () => render(root, params));
    return;
  }
  const id = Number(params.id);
  const find = (from) => (from.milestones || []).find((milestone) => milestone.id === id);
  if (!find(view)) {
    window.location.replace(`#/savings?goal=${id}`);
    return;
  }
  const at = `/savings/${id}`;
  const draw = () => renderMilestone(root, find(view), view.completed.filter((goal) => goal.milestone_id === id));
  draw();
  const sheets = {
    at,
    milestone: id,
    view: () => view,
    changed: async () => {
      view = await api.listGoals();
      if (find(view)) draw();
      else navigate("/savings"); // it was completed or deleted
    },
  };
  wireSheetLinks(root, sheets);
  openFromAddress(params, sheets);
}

/** Links marked data-sheet open their sheet right here: the page under it
 * stays as it is, and the address follows. */
export function wireSheetLinks(root, sheets) {
  root.addEventListener("click", (event) => {
    const link = event.target.closest("a[data-sheet]");
    if (!link || event.metaKey || event.ctrlKey || event.shiftKey) return;
    event.preventDefault();
    const hash = link.getAttribute("href");
    window.history.replaceState(null, "", hash);
    openFromAddress(Object.fromEntries(new URLSearchParams(hash.split("?")[1])), sheets);
  });
}

/** Opens the sheet an address asks for, if it asks for one. `sheets` is the
 * page under it: its path, its view of the goals, and how to redraw it. */
export function openFromAddress(params, sheets) {
  const view = sheets.view();
  if (!view) return;
  const milestones = view.milestones || [];
  if (params.new === "milestone") milestoneSheet(null, sheets);
  else if (params.edit && sheets.milestone) milestoneSheet(milestones.find((m) => m.id === sheets.milestone), sheets);
  else if (params.new === "account") goalSheet(null, params, sheets, milestones.find((m) => m.id === sheets.milestone));
  else if (params.new && view.accounts.length) goalSheet(null, params, sheets);
  else if (params.goal) {
    const id = Number(params.goal);
    const goal = view.accounts.flatMap((home) => home.goals).find((g) => g.id === id);
    const done = view.completed.find((g) => g.id === id);
    if (goal) goalSheet(goal, params, sheets);
    else if (done) completedSheet(done, sheets);
    else {
      say("That goal isn't here anymore", { kind: "info" });
      window.history.replaceState(null, "", `#${sheets.at}`);
    }
  }
}

/** Opens a sheet over `sheets`. However it closes, the address goes back to
 * the page under it. */
export function sheetOver(sheets, title, renderBody) {
  if (sheetIsOpen()) closeSheet();
  const address = window.location.hash;
  openSheet({
    title,
    render: renderBody,
    onClose: () => {
      if (window.location.hash === address) window.history.replaceState(null, "", `#${sheets.at}`);
    },
  });
}

/** Saved: the sheet goes, the page under it catches up, and it's said once. */
export async function saved(sheets, words) {
  closeSheet();
  say(words);
  await sheets.changed();
}

// ---------------------------------- Words ----------------------------------

export function isoDate(d) {
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

/** The last day of the month `n` months from now, and that month's name. */
export function monthsOut(n) {
  const now = new Date();
  const day = new Date(now.getFullYear(), now.getMonth() + n + 1, 0);
  return { iso: isoDate(day), label: day.toLocaleDateString(undefined, { month: "long", year: "numeric" }) };
}

function joinNames(names) {
  if (names.length <= 1) return names.join("");
  return `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}

// The engine's refusals, said the way a friend would.
export function friendlyError(err) {
  const detail = err && err.detail;
  if (Array.isArray(detail)) {
    const text = detail.map((d) => d.msg || "").join(" ");
    return /budget|amount|cents/i.test(text)
      ? "That amount didn't read as money. Try something like 1200 or 1,200.50."
      : "Something in the form didn't add up. Check each field and try again.";
  }
  const text = String(detail || "");
  const said = [
    ["to itself", "That account holds another goal now. A goal like this needs an account to itself."],
    ["targeted savings", "That account isn't a goal account anymore. Pick another one."],
    ["open milestone", "That milestone is complete. Take it back to saving first."],
    ["holds goal accounts", "It still has accounts in it. Take those out first, then it can go."],
    ["a goal outside a milestone needs an amount", "Outside a milestone, a goal needs an amount of its own. Add one and save again."],
    ["already exists", "You already have a category with that name. Give this one a different name."],
    ["still used by transactions", "Some transactions are filed under this goal. Recategorize them first, then delete it."],
  ].find(([words]) => text.includes(words));
  if (said) return said[1];
  if (text.includes("milestone")) return text[0].toUpperCase() + text.slice(1) + (/[.!?]$/.test(text) ? "" : ".");
  return text || "Couldn't save that. Try again.";
}

/** "By March 2027": four months to tap, or a day of your own. */
export function datePicker(id, value) {
  return `
    <div class="chips-row">${[3, 6, 9, 12]
      .map((n, i) => {
        const { iso, label } = monthsOut(n);
        return `<button type="button" class="tag rise" style="--n: ${i}" data-by="${iso}" aria-pressed="${iso === value}">${label}</button>`;
      })
      .join("")}</div>
    <label class="field rise" style="--n: 4"><span>Or a day of your own</span>
      <input class="input" type="date" id="${id}" value="${esc(value)}"></label>`;
}

/** Tells `set` about a tapped month or a picked day, and keeps the two in step. */
export function wireDatePicker(box, set) {
  const input = box.querySelector('input[type="date"]');
  const tags = [...box.querySelectorAll("[data-by]")];
  const show = (iso) => tags.forEach((tag) => tag.setAttribute("aria-pressed", String(tag.dataset.by === iso)));
  tags.forEach((tag) =>
    tag.addEventListener("click", () => {
      input.value = tag.dataset.by;
      show(input.value);
      set(input.value);
    }),
  );
  input.addEventListener("input", () => {
    show(input.value);
    set(input.value);
  });
}

// ---------------------------------- A goal ----------------------------------

/** `goal` is null for a new one; `addingTo` is the milestone an account is
 * being added to, which already settles how important it is and when. */
function goalSheet(goal, params, sheets, addingTo = null) {
  const editing = goal !== null;
  const milestones = sheets.view().milestones || [];
  const milestoneOf = (id) => milestones.find((m) => m.id === id) || null;
  const parent = addingTo || (editing ? milestoneOf(goal.milestone_id) : null);
  const state = editing
    ? {
        name: goal.name,
        amount: (goal.budget_display || "").replace(/^\$/, ""),
        level: goal.goal_level,
        milestone: goal.milestone_id ?? null,
        account: goal.account_id,
        dated: Boolean(goal.target_on),
        target: goal.target_on || "",
        repeats: goal.schedule === "recurring",
        period: goal.period_months || 3,
        end: goal.ends_on || "",
      }
    : {
        name: "",
        amount: "",
        level: addingTo || params.level === "critical" ? "critical" : "regular",
        milestone: addingTo ? addingTo.id : null,
        account: params.account || null,
        dated: false,
        target: "",
        repeats: false,
        period: 3,
        end: "",
      };
  let picked = Boolean(state.account); // the person chose it, not us
  let saving = false;

  const inMilestone = () => state.level === "critical" && state.milestone !== null;

  // What each account can take, worked out from who already lives there.
  function homes() {
    const toward = (inMilestone() && milestoneOf(state.milestone)?.name) || "this one";
    return sheets
      .view()
      .accounts.map((home) => {
        const others = home.goals.filter((g) => g.id !== goal?.id);
        const critical = others.find((g) => g.goal_level === "critical");
        const owner = critical && milestoneOf(critical.milestone_id);
        let note = "No goals yet";
        if (owner) note = `Part of ${owner.name}`;
        else if (critical) note = `${critical.name} has it to itself`;
        else if (others.length) note = `Shared by ${joinNames(others.map((g) => g.name))}`;
        else if (editing && home.id === goal.account_id) note = "It lives here now";
        else if (home.balance_display) note = `No goals yet. Its ${home.balance_display} counts toward ${toward}`;
        return { home, others, note, open: state.level === "critical" ? !others.length : !critical };
      })
      .sort((a, b) => b.open - a.open); // the ones it can have come first
  }

  /** The account it would live in: the one picked, or the likeliest. */
  function settleHome(choices) {
    const open = choices.filter((c) => c.open);
    if (!open.some((c) => c.home.id === state.account)) {
      picked = false;
      state.account = null;
    }
    if (!picked) state.account = ((state.level === "regular" && open.find((c) => c.others.length)) || open[0])?.home.id ?? null;
    return open.find((c) => c.home.id === state.account);
  }

  function hint(chosen) {
    if (state.level === "critical" || !chosen) return LEVELS[state.level];
    if (editing && goal.account_id === state.account) return "Trips, gadgets, treats. It keeps its place in line.";
    const where = accountName(chosen.home);
    return chosen.others.length
      ? `Trips, gadgets, treats. It shares ${where} and fills after ${chosen.others[chosen.others.length - 1].name}.`
      : `Trips, gadgets, treats. It's the first goal in ${where}, so it fills first.`;
  }

  const blocked = () =>
    state.level === "critical"
      ? `Every goal account already holds a goal, and this one needs an account to itself.
         Open a savings account at your bank, or pick one you have, and mark it as a
         <strong>Goal account</strong> on <a class="link" href="#/accounts">Accounts</a>. It shows up here after that.`
      : `Every goal account belongs to a goal that has it to itself. Mark another savings account
         as a <strong>Goal account</strong> on <a class="link" href="#/accounts">Accounts</a> to give this one a home.`;

  const ids = { home: foldId(), part: foldId(), date: foldId(), again: foldId() };
  const fold = (name, open, inside) => `<div class="fold${open ? " is-open" : ""}" id="${ids[name]}"><div class="in">${inside}</div></div>`;

  function markup() {
    return `
      ${editing || addingTo ? `<p class="sheet-lede num">${lede()}</p>` : ""}
      <form class="form" novalidate>
        <div class="two">
          <label><span>Name</span><input class="input" id="goal-name" maxlength="80" autocomplete="off"
            placeholder="${addingTo ? "Online savings" : "Camera"}" value="${esc(state.name)}"></label>
          <label><span data-amount-label></span><span class="dollar" style="margin: 0"><input class="input num" id="goal-amount" inputmode="decimal"
            autocomplete="off" placeholder="900" value="${esc(state.amount)}"></span></label>
        </div>
        ${addingTo
          ? ""
          : `<fieldset><legend>How important is it?</legend>
              ${segments("level", "How important is it?", [["critical", "Can't go without it"], ["regular", "Nice to have"]], state.level)}
              <p class="hint" data-hint></p></fieldset>
            ${milestones.length
              ? fold("part", state.level === "critical", `
                <label class="field"><span>Part of a milestone?</span>
                  <select class="select input" id="goal-milestone"><option value="">No, a goal of its own</option>
                    ${milestones.map((m) => `<option value="${m.id}"${state.milestone === m.id ? " selected" : ""}>${esc(m.name)}</option>`).join("")}
                  </select></label>`)
              : ""}`}
        <div class="live-in">
          <button type="button" aria-expanded="false" aria-controls="${ids.home}" data-fold><span>Lives in</span><b data-home></b>${chev}</button>
          ${fold("home", false, `<ul data-homes></ul>`)}
        </div>
        <p class="hint" data-blocked hidden></p>
        <div data-when>
          <div class="row-switch" data-date-row><strong id="goal-dated">Aim for a date</strong>
            <button type="button" class="switch" role="switch" aria-checked="${state.dated}" aria-labelledby="goal-dated" aria-controls="${ids.date}" data-dated></button></div>
          ${fold("date", state.dated, datePicker("goal-target", state.target))}
          <div class="row-switch"><strong id="goal-repeats">Comes around again</strong>
            <button type="button" class="switch" role="switch" aria-checked="${state.repeats}" aria-labelledby="goal-repeats" aria-controls="${ids.again}" data-repeats></button></div>
          ${fold("again", state.repeats, `
            <div class="chips-row" role="group" aria-label="How often">${PERIODS.map((p) =>
              `<button type="button" class="tag" data-period="${p}" aria-pressed="${state.period === p}">${p === 1 ? "Every month" : p === 12 ? "Every year" : `${p} months`}</button>`).join("")}</div>
            <p class="hint" data-round></p>
            <label class="field"><span>Until (if it ends)</span><input class="input" type="date" id="goal-end" value="${esc(state.end)}"></label>`)}
        </div>
        <p class="field-error" role="alert" data-error hidden></p>
        <div class="sheet-foot">
          ${editing
            ? `<button type="button" class="btn btn-quiet aside" id="goal-delete">Delete</button>
               <button type="button" class="btn btn-well lit" id="goal-bought">${parent ? "It's complete" : "I bought it"}</button>`
            : `<button type="button" class="btn btn-quiet" data-cancel>Cancel</button>`}
          <button type="submit" class="btn btn-main lit" id="goal-save">${editing ? "Save" : addingTo ? "Add account" : "Save goal"}</button>
        </div>
      </form>`;
  }

  // How far it is, in which account, and the milestone it's part of.
  function lede() {
    if (addingTo) return `Everything it holds counts toward ${esc(addingTo.budget_display)}.`;
    const lives = sheets.view().accounts.find((home) => home.id === goal.account_id);
    return `${esc(goal.saved_display)}${goal.budget_display ? ` of ${esc(goal.budget_display)}` : ""} so far${
      lives ? `, in ${esc(accountName(lives))}` : ""}.${parent ? ` Part of ${esc(parent.name)}.` : ""}`;
  }

  sheetOver(sheets, editing ? goal.name : addingTo ? `Add an account to ${addingTo.name}` : "Something you're saving toward", (body) => {
    body.innerHTML = markup();
    const q = (selector) => body.querySelector(selector);
    const saveButton = q("#goal-save");

    const problem = (text) => {
      q("[data-error]").hidden = !text;
      q("[data-error]").textContent = text;
    };
    const ready = () => {
      const dateSet = inMilestone() || state.repeats || !state.dated || state.target;
      saveButton.disabled = saving || !state.name.trim() || !state.account || !dateSet || !(state.amount.trim() || inMilestone());
    };

    /** Everything that follows from the choices so far. */
    const show = () => {
      const choices = homes();
      const chosen = settleHome(choices);
      const none = !choices.some((c) => c.open);
      q("[data-amount-label]").textContent = inMilestone() ? "Your aim for it, if any" : "Amount";
      if (q("[data-hint]")) q("[data-hint]").textContent = inMilestone() ? "The milestone's target is what counts." : hint(chosen);
      const partOf = document.getElementById(ids.part);
      partOf?.classList.toggle("is-open", state.level === "critical");
      q("[data-home]").textContent = chosen ? accountName(chosen.home) : none ? "No account free" : "Pick one";
      q("[data-homes]").innerHTML = choices
        .map(
          ({ home, note, open }) => `
          <li><label class="home-row${open ? "" : " is-closed"}">
            <input type="radio" name="goal-home" value="${esc(home.id)}"${home.id === state.account ? " checked" : ""}${open ? "" : " disabled"}>
            <span>${esc(accountName(home))}<small>${esc([note, accountSource(home)].filter(Boolean).join(". "))}</small></span>
            <span class="num">${esc(home.balance_display ?? "")}</span></label></li>`,
        )
        .join("");
      q("[data-blocked]").hidden = !none;
      q("[data-blocked]").innerHTML = none ? blocked() : "";
      q("[data-when]").hidden = inMilestone();
      q("[data-round]").textContent = `Rounds follow the calendar: ${
        state.period === 12 ? "each one is a calendar year" : state.period === 1 ? "each one is a calendar month" : `a ${state.period}-month round starts in January`}.`;
      ready();
    };

    q("#goal-name").addEventListener("input", (event) => ((state.name = event.target.value), ready()));
    q("#goal-amount").addEventListener("input", (event) => ((state.amount = event.target.value), ready()));
    onSegments(body, "level", (level) => {
      state.level = level;
      if (level === "regular") {
        state.milestone = null;
        if (q("#goal-milestone")) q("#goal-milestone").value = "";
      }
      show();
    });
    q("#goal-milestone")?.addEventListener("change", (event) => {
      state.milestone = event.target.value ? Number(event.target.value) : null;
      show();
    });
    q("[data-homes]").addEventListener("change", (event) => {
      state.account = event.target.value;
      picked = true;
      show();
      q(`[name="goal-home"]:checked`)?.focus();
    });
    // A goal has a date or comes around again, not both.
    const flipSwitch = (name, on) => {
      state[name] = on;
      setFold(q(`[data-${name}]`), on);
      q(`[data-${name}]`).setAttribute("aria-checked", String(on));
      q(`[data-${name}]`).removeAttribute("aria-expanded");
    };
    q("[data-dated]").addEventListener("click", () => {
      flipSwitch("dated", !state.dated);
      if (state.dated && state.repeats) flipSwitch("repeats", false);
      if (state.dated && !state.target) q('[data-by]:nth-child(2)').click();
      ready();
    });
    q("[data-repeats]").addEventListener("click", () => {
      flipSwitch("repeats", !state.repeats);
      if (state.repeats && state.dated) flipSwitch("dated", false);
      ready();
    });
    wireDatePicker(document.getElementById(ids.date), (iso) => ((state.target = iso), ready()));
    q("#goal-end").addEventListener("input", (event) => (state.end = event.target.value));
    body.querySelectorAll("[data-period]").forEach((tag) =>
      tag.addEventListener("click", () => {
        state.period = Number(tag.dataset.period);
        body.querySelectorAll("[data-period]").forEach((t) => t.setAttribute("aria-pressed", String(t === tag)));
        show();
      }),
    );

    /** The milestone's target counts there; its account's own amount is an aim. */
    const asSaved = () => {
      const amount = state.amount.trim();
      const home = { goal_level: state.level, account_id: state.account };
      if (inMilestone()) {
        return { ...home, milestone_id: state.milestone, ...(amount ? { budget_amount: amount, schedule: "once" } : editing ? { budget_amount: null } : {}) };
      }
      return {
        ...home,
        budget_amount: amount,
        ...(state.repeats
          ? { schedule: "recurring", period_months: state.period, ...(state.end ? { ends_on: state.end } : {}) }
          : { schedule: "once", target_on: state.dated ? state.target : null }),
        ...(editing && goal.milestone_id != null ? { milestone_id: null } : {}),
      };
    };

    q("form").addEventListener("submit", async (event) => {
      event.preventDefault();
      if (saveButton.disabled) return;
      saving = true;
      problem("");
      ready();
      const name = state.name.trim();
      try {
        if (editing) await api.updateCategory(goal.id, { name, ...asSaved() });
        else await api.createCategory(name, "savings", asSaved());
      } catch (err) {
        saving = false;
        problem(friendlyError(err));
        // An account may have filled up since the page opened: show it as it is now.
        if (err.status === 409) await sheets.changed().catch(() => {});
        show();
        return;
      }
      await saved(sheets, editing ? `${name} is saved` : addingTo ? `${name} counts toward ${addingTo.name} now` : `${name} is in place`);
    });

    q("[data-cancel]")?.addEventListener("click", closeSheet);
    q("#goal-bought")?.addEventListener("click", async () => {
      try {
        await api.updateCategory(goal.id, { completed_on: isoDate(new Date()) });
      } catch (err) {
        problem(friendlyError(err));
        return;
      }
      await saved(sheets, parent ? `${goal.name} is complete` : `Enjoy ${goal.name}. It's under Completed`);
    });
    q("#goal-delete")?.addEventListener("click", () => askDelete(body, goal, `Delete ${goal.name}? The money stays in its account; only the goal goes.`, sheets, problem));
    show();
    if (!editing) setTimeout(() => q("#goal-name").focus({ preventScroll: true }), 240);
  });
}

/** Asked in the sheet's foot, where Delete was. */
export function askDelete(body, goal, text, sheets, problem) {
  askIn(body.querySelector(".sheet-foot"), {
    text,
    yes: "Delete",
    no: "Keep it",
    run: async () => {
      try {
        await api.deleteCategory(goal.id);
      } catch (err) {
        problem(friendlyError(err));
        return false;
      }
      await saved(sheets, `${goal.name} is deleted`);
      return true;
    },
  });
}

// ------------------- What's completed: a goal, or a milestone -------------------

function completedSheet(goal, sheets) {
  const view = sheets.view();
  const parts = goal.is_milestone ? view.completed.filter((g) => g.milestone_id === goal.id) : [];
  const parent = [...(view.milestones || []), ...view.completed].find((m) => m.id === goal.milestone_id);
  const home = view.accounts.find((account) => account.id === goal.account_id);
  // An account can't go back into a milestone that's complete itself.
  const canReopen = !parent || !parent.completed_on;
  const done = completedText(goal);

  let note = "It no longer shares its account's money. If it wasn't bought after all, it can go back to the end of its line.";
  if (goal.is_milestone) {
    note = "Its accounts no longer count toward it. If it isn't finished after all, it can go back to saving, and then so can each account.";
  } else if (parent && canReopen) {
    note = `It no longer counts toward ${parent.name}. If it isn't finished after all, it can go back.`;
  } else if (parent) {
    note = `It was completed with ${parent.name}. If it isn't finished after all, take ${parent.name} back to saving first.`;
  }

  sheetOver(sheets, goal.name, (body) => {
    body.innerHTML = `
      <p class="sheet-lede num">${esc(parent ? `${done[0].toUpperCase()}${done.slice(1)}${home ? `, in ${accountName(home)}` : ""}` : completedFacts(goal))}.</p>
      <div class="form">
        <p class="hint">${esc(note)}</p>
        ${parts.length ? completedRow(parts, sheets.at) : ""}
        <p class="field-error" role="alert" data-error hidden></p>
        <div class="sheet-foot">
          <button type="button" class="btn btn-quiet aside" id="goal-delete">Delete</button>
          ${canReopen ? `<button type="button" class="btn btn-well lit" id="goal-reopen">Back to saving</button>` : ""}
          <button type="button" class="btn btn-main lit" data-close>Done</button>
        </div>
      </div>`;
    const problem = (text) => {
      body.querySelector("[data-error]").hidden = false;
      body.querySelector("[data-error]").textContent = text;
    };
    if (parts.length) wireSheetLinks(body, sheets);
    body.querySelector("[data-close]").addEventListener("click", closeSheet);
    body.querySelector("#goal-reopen")?.addEventListener("click", async () => {
      try {
        await api.updateCategory(goal.id, { completed_on: null });
      } catch (err) {
        problem(friendlyError(err));
        return;
      }
      await saved(sheets, `${goal.name} is saving again`);
    });
    body.querySelector("#goal-delete").addEventListener("click", () =>
      askDelete(body, goal, `Delete ${goal.name}? Only the ${goal.is_milestone ? "milestone" : "goal"} goes; its history stays in your transactions.`, sheets, problem),
    );
  });
}
