// BlitZave — Savings (#/savings): what's set aside, and what it's for.
//
//   Top       the total across every goal account, and "New goal".
//   Question  when money left a goal account and the amount is close to what
//             a funded goal needed: "Was that the PS5?". Asked once; the
//             engine decides which (refine/goals.goal_questions).
//   Cards     a goal with an account to itself, or a milestone and the
//             accounts that count toward it. When it gets there is a tap down.
//   Pools     an account several goals share. Its money is one pipe: the goals
//             stand in front of it in the order they fill, and dragging one
//             (or the arrow keys on its handle) changes that order.
//
// New and existing goals open as a sheet over this page (goal-form.js), so
// the address keeps up: #/savings?new=goal, #/savings?goal=12.
//
// The engine decides every number: who gets what (refine/goals.py), the
// percents, every *_display string. Reordering asks the engine, and the
// figures roll to its answer.

// Versioned import: a tab left open across an update still holds the old
// api.js, which lacks the goal and export calls (LESSONS.md 13).
import * as api from "../api.js?v=goals";
import { accountName, accountSource } from "../components/account-name.js";
import { completedRow, facts, goalOrb, partHint, partSaved, scheduleText } from "../components/goal-parts.js";
import { chev, esc, fig, flip, foldId, icon, longDate, roll, say, setRoll, settle, tile, trouble } from "../ui.js";
import { openFromAddress, wireSheetLinks } from "./goal-form.js";

const HERE = "/savings";

export async function render(root, params = {}) {
  root.innerHTML = `<div class="skeleton" style="width: 280px; height: 60px"></div>`;
  let view;
  try {
    view = await api.listGoals();
  } catch (err) {
    trouble(root, "Couldn't load your savings", err, () => render(root));
    return;
  }
  draw(root, view);
  const sheets = { at: HERE, view: () => root.view, changed: () => refresh(root) };
  wireSheetLinks(root, sheets);
  openFromAddress(params, sheets);
}

/** Something was saved: draw it again from the engine, and let what moved travel. */
async function refresh(root) {
  const view = await api.listGoals();
  flip(root, () => draw(root, view));
}

function draw(root, view) {
  root.view = view;
  root.innerHTML = view.accounts.length ? page(view) : noGoalAccounts;
  if (!view.accounts.length) return;
  root.querySelectorAll("[data-question]").forEach((card, i) => wireQuestion(root, card, view.questions[i]));
  root.querySelectorAll("[data-pool]").forEach((card) =>
    wirePool(card, view.accounts.find((home) => home.id === card.dataset.pool), () => refresh(root)),
  );
}

// Before any account is a goal account, the page teaches the one idea that
// makes the rest work: goals live in their own accounts.
const noGoalAccounts = `
  <div class="card teach">
    <h2>Give your goals a place to live</h2>
    <p>Goals live in goal accounts: savings accounts at your bank that hold money for something
      specific. A goal you can't go without, like an emergency fund, gets an account to itself.
      Smaller ones, like a trip or a new phone, can share one.</p>
    <p>On Accounts, open a savings account's menu and choose <strong>Goal account</strong>.
      It shows up here, ready for its first goal.</p>
    <a class="btn btn-main lit" href="#/accounts">Go to Accounts</a>
  </div>`;

function page(view) {
  // An account a milestone owns is shown inside the milestone, once.
  const owned = (home) => home.goals.some((goal) => goal.milestone_id != null);
  const milestones = view.milestones || [];
  const single = view.accounts.filter(
    (home) => home.goals.length === 1 && home.goals[0].goal_level === "critical" && !owned(home),
  );
  const shared = view.accounts.filter((home) => home.goals.length && !owned(home) && !single.includes(home));
  const free = view.accounts.filter((home) => !home.goals.length);
  const milestoneIds = new Set(view.completed.filter((goal) => goal.is_milestone).map((goal) => goal.id));
  const done = view.completed.filter(
    (goal) => goal.completed_on.startsWith(String(new Date().getFullYear())) && !milestoneIds.has(goal.milestone_id),
  );
  const count = view.accounts.length;
  return `
    <div class="lead">
      <div><span class="fig num">${fig(view.total_display)}</span>
        <p class="sub">Set aside across ${count} goal ${count === 1 ? "account" : "accounts"}</p></div>
      <div class="acts">
        <a class="btn btn-soft lit" href="#/savings?new=milestone" data-sheet>New milestone</a>
        <a class="btn btn-main lit" href="#/savings?new=goal" data-sheet>${icon("plus", "ic-s")}New goal</a>
      </div>
    </div>
    ${(view.questions || []).map(questionCard).join("")}
    ${single.length || milestones.length ? `<div class="duo">${single.map(goalCard).join("")}${milestones.map(milestoneCard).join("")}</div>` : ""}
    ${shared.map(poolCard).join("")}
    ${free.map(freeCard).join("")}
    ${done.length ? `<h2 class="h2">Completed this year</h2>${completedRow(done, HERE)}` : ""}`;
}

// ------------------------- One goal, one account -------------------------

const goalLine = (goal) =>
  goal.state === "done"
    ? "Fully funded. It's there whenever you need it."
    : goal.state === "in_progress" ? `${goal.to_go_display} to go` : "Ready for its first deposit";

function goalTop(goal, name, line) {
  return `
    <div class="goal-top">${goalOrb(goal)}
      <div><h2>${name}</h2><span class="fig num">${esc(goal.saved_display)} <em>of ${esc(goal.budget_display)}</em></span>
        <p class="note">${esc(line)}</p></div></div>`;
}

function more(label, inside) {
  const id = foldId();
  return `
    <button type="button" class="goal-more" aria-expanded="false" aria-controls="${id}" data-fold>${label}${chev}</button>
    <div class="fold" id="${id}"><div class="in"><div style="padding-top: 14px">${inside}</div></div></div>`;
}

const accountLink = (home) => `<a href="#/accounts/${encodeURIComponent(home.id)}">${esc(accountName(home))}</a>`;

function goalCard(home) {
  const goal = home.goals[0];
  return `
    <article class="card goal" data-flip="goal-${goal.id}">
      ${goalTop(goal, esc(goal.name), goalLine(goal))}
      ${more(
        goal.pace_line ? "When it gets there" : "About this goal",
        `${goal.pace_line ? `<p class="note rise" style="padding-bottom: 12px">${esc(goal.pace_line)}</p>` : ""}
         ${facts([["Lives in", accountLink(home)], ["Bank", esc(accountSource(home))], ["Target date", esc(scheduleText(goal) || "None")]])}
         <div class="goal-foot"><a class="btn btn-well lit" href="#/savings?goal=${goal.id}" data-sheet>Edit goal</a></div>`,
      )}
    </article>`;
}

function milestoneCard(milestone) {
  const { accounts } = milestone;
  const page = `#/savings/${milestone.id}`;
  const line = !accounts.length
    ? "Add the accounts that count toward it"
    : milestone.state === "done" ? "Reached. Well done." : `${milestone.to_go_display} to go`;
  const parts = accounts
    .map(
      (account, i) => `
      <div class="subline rise" style="--n: ${i}"><div><b>${esc(account.account_name)}</b><br><small>${esc(partHint(milestone, account))}</small></div>
        <b class="num">${esc(partSaved(account))}</b></div>`,
    )
    .join("");
  return `
    <article class="card goal" data-flip="goal-${milestone.id}">
      ${goalTop(milestone, `<a href="${page}">${esc(milestone.name)}</a>`, line)}
      ${more(
        accounts.length ? (accounts.length === 1 ? "Its account" : `Its ${accounts.length} accounts`) : "About this milestone",
        `${milestone.pace_line ? `<p class="note rise" style="padding-bottom: 12px">${esc(milestone.pace_line)}</p>` : ""}${parts}
         <div class="goal-foot"><a class="btn btn-well lit" href="${page}">Open ${esc(milestone.name)}</a></div>`,
      )}
    </article>`;
}

// ------------------------ One account, several goals ------------------------

function rowNote(goal, above) {
  if (goal.state === "done") return "Funded. Ready when you are";
  if (goal.state === "in_progress") return `${goal.to_go_display} to go`;
  return above ? `Fills after ${above.name}` : "Fills first";
}

function pipeGoal(goal, i) {
  const cls = `${goal.state === "done" ? " is-done" : ""}${goal.saved_percent > 18 ? " is-lit" : ""}`;
  return `
    <div class="pipe-goal${cls}" style="--w: ${goal.budget_cents}" data-flip="pipe-${goal.id}" data-pipe="${goal.id}">
      <b style="--v: ${Math.min(goal.saved_percent, 100)}"></b><span><em class="long">${esc(goal.name)}</em><em class="short">${i + 1}</em></span></div>`;
}

function queueRow(goal, i, goals) {
  const id = foldId();
  return `
    <li class="queue-row${i ? "" : " is-first"}" data-goal="${goal.id}" data-flip="row-${goal.id}">
      <div class="queue-line">
        ${goals.length > 1 ? `<button type="button" class="grip" aria-label="Move ${esc(goal.name)}. Drag, or use the arrow keys">${icon("grip", "ic-s")}</button>` : `<span style="width: 6px"></span>`}
        <button type="button" class="queue-open" aria-expanded="false" aria-controls="${id}" data-fold>
          ${goalOrb(goal, String(i + 1))}
          <span class="name">${esc(goal.name)}<small class="num" data-note>${esc(rowNote(goal, goals[i - 1]))}</small></span>
          <span class="amt num">${roll(goal.saved_display)}<small>of ${esc(goal.budget_display)}</small></span>${chev}
        </button>
      </div>
      <div class="fold" id="${id}"><div class="in"><div class="queue-more">
        <p class="rise" data-pace>${esc(goal.pace_line || goalLine(goal))}</p>
        <p class="rise" style="--n: 1; color: var(--ink-3)">${esc(scheduleText(goal) || "No target date yet")}</p>
        <p class="rise" style="--n: 2"><a href="#/savings?goal=${goal.id}" data-sheet>Edit goal</a></p>
      </div></div></div>
    </li>`;
}

function poolCard(home) {
  const { goals } = home;
  const shared = `shared by ${goals.length} goals`;
  const source = accountSource(home);
  return `
    <article class="card pool" data-pool="${esc(home.id)}" data-flip="pool-${esc(home.id)}" aria-label="${esc(accountName(home))}">
      <div class="pool-head">${tile("bank")}
        <div><h2>${esc(accountName(home))}</h2><p>${esc(goals.length > 1 ? (source ? `${source}, ${shared}` : shared[0].toUpperCase() + shared.slice(1)) : source)}</p></div>
        <span class="fig num">${esc(home.balance_display ?? "No balance yet")}</span></div>
      <div class="pipe" aria-hidden="true">${goals.map(pipeGoal).join("")}</div>
      <ol class="queue" aria-label="Goals in the order they fill">${goals.map(queueRow).join("")}</ol>
      <p class="pool-left num" data-left${home.unassigned_cents > 0 ? "" : " hidden"}>${leftText(home)}</p>
      <p class="sr-only" aria-live="polite" data-spoken></p>
      <a class="add-row" href="#/savings?new=goal&account=${encodeURIComponent(home.id)}&level=regular" data-sheet>
        <span class="orb is-empty" style="color: var(--accent)">${icon("plus")}</span>Add a goal here</a>
    </article>`;
}

const leftText = (home) =>
  `<b>${esc(home.unassigned_display ?? "")}</b> more than these goals need. It goes to the next goal you add here.`;

/** The engine's figures onto the rows that are already there. */
function showFigures(card, home) {
  home.goals.forEach((goal, i) => {
    const row = card.querySelector(`[data-goal="${goal.id}"]`);
    const piece = card.querySelector(`[data-pipe="${goal.id}"]`);
    const ring = row.querySelector(".orb");
    ring.style.setProperty("--v", Math.min(goal.saved_percent, 100));
    ring.classList.toggle("is-done", goal.state === "done");
    ring.classList.toggle("is-empty", !goal.saved_percent);
    row.querySelector("[data-note]").textContent = rowNote(goal, home.goals[i - 1]);
    row.querySelector("[data-pace]").textContent = goal.pace_line || goalLine(goal);
    setRoll(row.querySelector(".roll"), goal.saved_display);
    piece.querySelector("b").style.setProperty("--v", Math.min(goal.saved_percent, 100));
    piece.classList.toggle("is-done", goal.state === "done");
    piece.classList.toggle("is-lit", goal.saved_percent > 18);
  });
  const left = card.querySelector("[data-left]");
  left.hidden = !(home.unassigned_cents > 0);
  left.innerHTML = leftText(home);
  card.querySelector("[data-spoken]").textContent = home.goals
    .map((goal, i) => `${i + 1}, ${goal.name}, ${goal.saved_display}`)
    .join("; ");
}

/** Changing the order: by dragging a goal's handle, or the arrow keys on it.
 * Rows change places at once; the engine then says what each goal holds. */
function wirePool(card, home, reload) {
  const queue = card.querySelector(".queue");
  const pipe = card.querySelector(".pipe");
  const rows = () => [...queue.children];
  let drag = null;
  let turn = 0;
  let saved = rows().map((row) => row.dataset.goal).join();

  const number = () =>
    rows().forEach((row, i) => {
      row.classList.toggle("is-first", i === 0);
      row.querySelector(".orb b").textContent = i + 1;
      pipe.querySelector(`[data-pipe="${row.dataset.goal}"] .short`).textContent = i + 1;
    });

  // It's always the neighbour that steps around the goal being moved, so the
  // handle under the finger (or holding the focus) never leaves the page.
  const step = (row, by) => {
    const other = by < 0 ? row.previousElementSibling : row.nextElementSibling;
    if (!other) return false;
    const mine = pipe.querySelector(`[data-pipe="${row.dataset.goal}"]`);
    const theirs = pipe.querySelector(`[data-pipe="${other.dataset.goal}"]`);
    flip(card, () => {
      if (by < 0) (row.after(other), mine.after(theirs));
      else (row.before(other), mine.before(theirs));
      number();
    }, { skip: drag ? row.dataset.flip : null });
    return true;
  };

  const save = async () => {
    const ids = rows().map((row) => Number(row.dataset.goal));
    if (ids.join() === saved) return;
    saved = ids.join();
    const mine = ++turn;
    try {
      const updated = await api.reorderGoals(home.id, ids);
      if (mine !== turn || drag) return; // moved again since
      Object.assign(home, updated);
      showFigures(card, home);
    } catch (err) {
      // A 409 means the line changed elsewhere (a goal was added or bought):
      // start again from what the engine has now.
      if (err.status === 409) say("This line changed since the page opened. Here it is now.", { kind: "info" });
      else say(err.detail || "Couldn't change the order. Try again.", { kind: "problem" });
      reload();
    }
  };

  queue.addEventListener("keydown", (event) => {
    const grip = event.target.closest(".grip");
    const by = { ArrowUp: -1, ArrowDown: 1 }[event.key];
    if (!grip || !by) return;
    event.preventDefault();
    if (step(grip.closest(".queue-row"), by)) save();
  });

  queue.addEventListener("pointerdown", (event) => {
    const grip = event.target.closest(".grip");
    if (!grip || event.button) return;
    event.preventDefault();
    const row = grip.closest(".queue-row");
    row.getAnimations().forEach((run) => run.cancel());
    row.querySelector('[aria-expanded="true"]')?.click(); // an open row is folded to be carried
    drag = { row, y: event.clientY, top: row.offsetTop, last: event.clientY, at: performance.now(), speed: 0, off: 0 };
    grip.setPointerCapture(event.pointerId);
    row.classList.add("is-held");
  });

  const follow = () => {
    const { row } = drag;
    let y = drag.top + (drag.last - drag.y) - row.offsetTop;
    const at = row.offsetTop + y;
    const end = queue.offsetHeight - row.offsetHeight;
    if (at < 0) y -= at * 0.7; // it resists leaving the line
    if (at > end) y -= (at - end) * 0.7;
    drag.off = y;
    row.style.translate = `0 ${y}px`;
  };

  queue.addEventListener("pointermove", (event) => {
    if (!drag) return;
    const now = performance.now();
    drag.speed = 0.6 * drag.speed + 0.4 * (((event.clientY - drag.last) / Math.max(1, now - drag.at)) * 1000);
    drag.last = event.clientY;
    drag.at = now;
    follow();
    const { row } = drag;
    const middle = drag.top + (drag.last - drag.y) + row.offsetHeight / 2;
    const passed = (other) => other && other.offsetTop + other.offsetHeight / 2;
    if (middle < passed(row.previousElementSibling)) step(row, -1);
    else if (middle > passed(row.nextElementSibling)) step(row, 1);
    else return;
    follow();
  });

  const letGo = () => {
    if (!drag) return;
    const { row, off, speed, at } = drag;
    drag = null;
    row.classList.remove("is-held");
    settle(row, off, performance.now() - at > 80 ? 0 : speed);
    save();
  };
  queue.addEventListener("pointerup", letGo);
  queue.addEventListener("pointercancel", letGo);
}

// ------------------------- "Was that the PS5?" -------------------------

function questionCard(question) {
  return `
    <div class="fold ask is-open" data-question><div class="in"><section class="ask-card" aria-label="Was that the ${esc(question.goal_name)}?">
      <span data-tile>${tile("question")}</span>
      <div aria-live="polite" data-words><strong>Was that the ${esc(question.goal_name)}?</strong>
        <span class="num">${esc(question.amount_display)} left ${esc(question.account_name)} on ${esc(longDate(question.purchased_on))}.</span></div>
      <div class="acts">
        <button type="button" class="btn btn-well lit" data-answer="other">Something else</button>
        <button type="button" class="btn btn-main lit" data-answer="bought">Yes, I bought it</button>
      </div>
    </section></div></div>`;
}

function wireQuestion(root, box, question) {
  const card = box.querySelector(".ask-card");
  const buttons = [...card.querySelectorAll("[data-answer]")];
  const answer = async (bought) => {
    buttons.forEach((button) => (button.disabled = true));
    try {
      await api.answerGoalQuestion(question.transaction_id, question.goal_id, bought ? "bought" : "other");
    } catch (err) {
      // A 409 means it was answered elsewhere or the goal changed: show the
      // page as it is now.
      if (err.status === 409) say("That one's already settled. Here's where things stand.", { kind: "info" });
      else say(err.detail || "Couldn't save that answer. Try again.", { kind: "problem" });
      refresh(root);
      return;
    }
    card.classList.add("is-answered");
    card.querySelector("[data-tile]").innerHTML = `
      <span class="tile pop${bought ? " is-check" : ""}"><svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path class="draw" d="M5 12.5l4.5 4.5L19 7.5"></path></svg></span>`;
    card.querySelector("[data-words]").innerHTML = bought
      ? `<strong>Enjoy it.</strong><span>The goals after ${esc(question.goal_name)} move up.</span>`
      : `<strong>Got it.</strong><span>${esc(question.goal_name)} stays in line, just as it was.</span>`;
    // Long enough to read, then it folds away and the page catches up.
    setTimeout(() => box.classList.remove("is-open"), 1700);
    setTimeout(() => root.isConnected && refresh(root), 2100);
  };
  buttons.forEach((button) => button.addEventListener("click", () => answer(button.dataset.answer === "bought")));
}

// ------------------------- An account with no goal yet -------------------------

function freeCard(home) {
  const holds = home.balance_display ? `Holds <b class="num">${esc(home.balance_display)}</b> with no goal yet.` : "No goal yet.";
  return `
    <div class="card free" data-flip="pool-${esc(home.id)}">${tile("bank")}
      <div><strong>${esc(accountName(home))}</strong><p>${holds}</p></div>
      <a class="btn btn-soft lit" href="#/savings?new=goal&account=${encodeURIComponent(home.id)}" data-sheet>Give it a goal</a></div>`;
}
