// BlitZave — a milestone's own page (#/savings/:id): how far it is, and how
// each of its accounts is doing.
//
// The one bar is the milestone, made of its accounts: one part each, in the
// order they're listed below, with a matching mark on each row. Parts are told
// apart by order, a gap and the mark, never by color alone. Every figure is
// the engine's; cents only size the parts.

import { completedRow, facts, fullDate, partHint, partSaved, partSource, percentText } from "../components/goal-parts.js";
import { esc, fig, icon, meter } from "../ui.js";

// Account i of n, from the full color down to a lighter one that still shows.
const shadeOf = (i, n) => (n > 1 ? Math.round(100 - (i * 55) / (n - 1)) : 100);

function stack(milestone) {
  const { accounts } = milestone;
  const whole = Math.max(milestone.budget_cents, milestone.saved_cents, 1);
  const label = [
    `${milestone.saved_display} of ${milestone.budget_display}`,
    ...accounts.map((account) => `${account.account_name} ${partSaved(account)}`),
  ].join(", ");
  return `
    <div class="stack" role="img" aria-label="${esc(label)}">${accounts
      .map((account, i) =>
        account.saved_cents > 0
          ? `<span style="width: ${((account.saved_cents / whole) * 100).toFixed(2)}%; --shade: ${shadeOf(i, accounts.length)}%" title="${esc(`${account.account_name}: ${account.saved_display}`)}"></span>`
          : "",
      )
      .join("")}</div>`;
}

function line(milestone, completed) {
  if (!milestone.accounts.length) {
    return completed.length ? "Its accounts are under Completed, ready to go back." : "Add the accounts that count toward it.";
  }
  if (milestone.state === "done") return "Reached. Well done.";
  return [`${milestone.to_go_display} to go.`, milestone.pace_line].filter(Boolean).join(" ");
}

function part(milestone, account, i) {
  const quiet = [partSource(account), partHint(milestone, account)].filter(Boolean).join(". ");
  const name = esc(account.account_name);
  return `
    <li class="part">
      <i style="--shade: ${shadeOf(i, milestone.accounts.length)}%" aria-hidden="true"></i>
      <span><a class="name" href="#/accounts/${encodeURIComponent(account.account_id)}">${name}</a><small class="num">${esc(quiet)}</small></span>
      <span class="amt num">${esc(partSaved(account))}</span>
      ${account.budget_display ? meter(account.saved_percent) : ""}
      <a class="part-edit" href="#/savings/${milestone.id}?goal=${account.goal_id}" data-sheet aria-label="Edit ${name} in ${esc(milestone.name)}">Edit</a>
    </li>`;
}

/** `completed`: the accounts it had that are complete now, each able to go back. */
export function renderMilestone(root, milestone, completed = []) {
  const at = `/savings/${milestone.id}`;
  root.innerHTML = `
    <div class="lead">
      <div><h1 class="detail-name">${esc(milestone.name)}</h1>
        <span class="fig num">${fig(milestone.saved_display)}</span>
        <p class="sub num">of ${esc(milestone.budget_display)}, ${esc(percentText(milestone))} there</p></div>
      <div class="acts"><a class="btn btn-soft lit" href="#${at}?edit=1" data-sheet>Edit milestone</a></div>
    </div>
    ${stack(milestone)}
    <p class="stack-line num">${esc(line(milestone, completed))}</p>
    <section class="card parts" aria-label="Its accounts">
      <ul>${milestone.accounts.map((account, i) => part(milestone, account, i)).join("")}</ul>
      <a class="add-row" href="#${at}?new=account" data-sheet>
        <span class="orb is-empty" style="color: var(--accent)">${icon("plus")}</span>Add an account</a>
    </section>
    <section class="card setup" aria-label="How it's set up">
      ${facts([
        ["Target", esc(milestone.budget_display)],
        ["By", esc(fullDate(milestone.target_on) || "No date")],
        ["Counts", "Everything its accounts hold"],
        ["Aims", "Optional, to help you balance its accounts"],
      ])}
    </section>
    ${completed.length ? `<h2 class="h2">Completed</h2>${completedRow(completed, at)}` : ""}`;
}
