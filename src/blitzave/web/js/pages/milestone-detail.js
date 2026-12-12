// BlitZave — a milestone's own page (#/savings/:id): how far it is, and how
// each of its accounts is doing. It follows the design canvas's goal page
// ("BlitZave — App design", GoalDetail): read first, with the form one tap
// away at #/savings/:id?edit=1 (milestone-form.js).
//
// The one bar is the milestone, made of its accounts: one part each, in the
// order they're listed below, with a matching dot on each row. Parts are told
// apart by order, a gap and the dot, never by color alone. Every figure is
// the engine's; cents only size the parts.

import {
  backLinkMarkup,
  completedListMarkup,
  escapeHtml,
  longDate,
  milestoneAccountMarkup,
  percentText,
  scheduleText,
} from "../components/goal-parts.js";

const ICON_PENCIL = `
  <svg class="savings-icon" viewBox="0 0 24 24" aria-hidden="true">
    <path d="M12 20h9" /><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z" />
  </svg>
`;
const ICON_PLUS = `
  <svg class="savings-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14" /></svg>
`;

// Account i of n, from the full color down to a lighter one that still shows
// against the page.
function shadeOf(i, n) {
  return n > 1 ? Math.round(100 - (i * 42) / (n - 1)) : 100;
}

function stackMarkup(milestone) {
  const { accounts } = milestone;
  const whole = Math.max(milestone.budget_cents, milestone.saved_cents);
  const parts = accounts
    .map((account, i) => ({ account, shade: shadeOf(i, accounts.length) }))
    .filter(({ account }) => account.saved_cents > 0);
  const label = [
    `${milestone.saved_display} of ${milestone.budget_display}`,
    ...parts.map(({ account }) => `${account.account_name} ${account.saved_display}`),
  ].join(", ");
  return `
    <div class="goal-stack" role="img" aria-label="${escapeHtml(label)}">
      ${parts
        .map(
          ({ account, shade }) => `
        <span class="goal-stack-part" style="width: ${((account.saved_cents / whole) * 100).toFixed(2)}%; --shade: ${shade}%"
              title="${escapeHtml(`${account.account_name}: ${account.saved_display}`)}"></span>`
        )
        .join("")}
    </div>
  `;
}

function progressLine(milestone, completed) {
  if (!milestone.accounts.length) {
    return completed.length
      ? "Its accounts are under Completed, ready to go back."
      : "Add the accounts that count toward it.";
  }
  if (milestone.state === "done") return "Reached. Well done.";
  return [`${milestone.to_go_display} to go.`, milestone.pace_line].filter(Boolean).join(" ");
}

/** completed: the accounts it had that are complete now, each able to go back. */
export function renderMilestone(root, milestone, completed = []) {
  const { accounts } = milestone;
  root.innerHTML = `
    <div class="goal-page${milestone.state === "done" ? " is-done" : ""}">
      ${backLinkMarkup("#/savings", "Savings")}

      <header class="goal-page-head">
        <div>
          <div class="goal-page-title">
            <h1 class="savings-intro-title">${escapeHtml(milestone.name)}</h1>
            <span class="goal-page-type">Milestone</span>
          </div>
          <p class="goal-page-when">${escapeHtml(scheduleText(milestone))}</p>
        </div>
        <a class="btn btn-ghost" href="#/savings/${milestone.id}?edit=1">${ICON_PENCIL}<span>Edit milestone</span></a>
      </header>

      <section class="goal-page-progress" aria-label="Progress">
        <p class="goal-amounts u-tabular">
          <span class="figure-hero">${escapeHtml(milestone.saved_display)}</span>
          <span class="goal-page-of">of ${escapeHtml(milestone.budget_display)} · ${escapeHtml(percentText(milestone))}</span>
        </p>
        ${stackMarkup(milestone)}
        <p class="goal-page-line">${escapeHtml(progressLine(milestone, completed))}</p>
      </section>

      <div class="goal-page-columns">
        <section class="goal-page-main" aria-labelledby="milestone-accounts-h">
          <h2 class="goal-page-h" id="milestone-accounts-h">Its accounts</h2>
          <div class="card goal-page-card">
            ${
              accounts.length
                ? `<ul class="goal-children">${accounts
                    .map((account, i) => milestoneAccountMarkup(milestone, account, shadeOf(i, accounts.length)))
                    .join("")}</ul>`
                : ""
            }
            <a class="goal-add-here" href="#/savings/new?milestone=${milestone.id}">${ICON_PLUS}<span>Add an account</span></a>
          </div>
        </section>

        <section class="goal-page-side" aria-labelledby="milestone-setup-h">
          <h2 class="goal-page-h" id="milestone-setup-h">How it's set up</h2>
          <dl class="goal-setup">
            <dt>Target</dt><dd class="u-tabular">${escapeHtml(milestone.budget_display)}</dd>
            <dt>By</dt><dd>${escapeHtml(longDate(milestone.target_on) || "No date")}</dd>
            <dt>Counts</dt><dd class="goal-setup-note">Everything its accounts hold</dd>
            <dt>Aims</dt><dd class="goal-setup-note">Optional. They only help you balance its accounts.</dd>
          </dl>
        </section>
      </div>
      ${
        completed.length
          ? `<section class="goal-page-done" aria-labelledby="milestone-done-h">
              <h2 class="goal-page-h" id="milestone-done-h">Completed</h2>
              ${completedListMarkup(completed)}
            </section>`
          : ""
      }
    </div>
  `;
}
