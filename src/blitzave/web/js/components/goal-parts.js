// BlitZave — the small pieces goals are drawn with, shared by Savings, the
// goal forms and a milestone's own page. Data in, escaped markup out.
//
// Every figure is the engine's (GET /api/goals): the *_display strings, the
// percents and the shares. Cents are used only to size a bar.

import { accountSource } from "./account-name.js";

const STATE_LABELS = { backlog: "Not started", in_progress: "Saving", done: "Funded" };

const MONTHS = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];

const ICON_BACK = `
  <svg class="savings-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M15 18l-6-6 6-6" /></svg>
`;
export const ICON_CHECK = `
  <svg class="savings-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M20 6 9 17l-5-5" /></svg>
`;

export function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function capitalized(text) {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** "2027-05-06" → "May 6, 2027" (calendar text, not money). */
export function longDate(iso) {
  const [y, m, d] = String(iso || "").split("-").map(Number);
  return y && m && d ? `${MONTHS[m - 1]} ${d}, ${y}` : "";
}

export function scheduleText(goal) {
  if (goal.schedule === "once") return goal.target_on ? `By ${longDate(goal.target_on)}` : "No target date";
  if (goal.schedule === "recurring") {
    const every = goal.period_months === 1 ? "Every month" : `Every ${goal.period_months} months`;
    return goal.ends_on ? `${every}, until ${longDate(goal.ends_on)}` : every;
  }
  return "";
}

/** The engine's percent, whole. Never 100% for a goal that isn't funded yet,
    and never 0% once there's money in it. */
export function percentText(goal) {
  const whole = Math.floor(goal.saved_percent);
  if (whole < 1 && goal.saved_cents > 0) return "<1%";
  return `${goal.state !== "done" && whole >= 100 ? 99 : whole}%`;
}

export function stateChip(goal) {
  return `<span class="goal-state goal-state--${goal.state}">${STATE_LABELS[goal.state]}</span>`;
}

/** How far a goal is toward its own amount. */
export function barMarkup(goal) {
  const width = goal.saved_cents > 0 ? Math.max(2, Math.min(100, goal.saved_percent)) : 0;
  return `
    <div class="goal-bar" role="img" aria-label="${escapeHtml(`${goal.saved_display} of ${goal.budget_display}`)}">
      <div class="goal-bar-fill goal-bar-fill--${goal.state}" style="width: ${width}%"></div>
    </div>
  `;
}

export function backLinkMarkup(href, label) {
  return `<a class="link goal-back" href="${escapeHtml(href)}">${ICON_BACK}<span>${escapeHtml(label)}</span></a>`;
}

// --- what's completed --------------------------------------------------------------

/** "bought September 12", with the year only when it isn't this one. A
    milestone, or an account in one, isn't bought: it's completed. */
export function completedText(goal) {
  const word = goal.is_milestone || goal.milestone_id != null ? "completed" : "bought";
  return `${word} ${longDate(goal.completed_on).replace(`, ${new Date().getFullYear()}`, "")}`;
}

/** Completed goals, each a link to its page. An account's aim in a milestone
    was only ever a help, so it isn't shown as if that much was there. */
export function completedListMarkup(goals) {
  return `
    <ul class="savings-done-list">
      ${goals
        .map((goal) => {
          const amount = goal.milestone_id != null ? "" : goal.budget_display;
          const facts = [amount, completedText(goal)].filter(Boolean).join(" · ");
          return `
        <li class="goal-done">
          <span class="goal-done-mark" aria-hidden="true">${ICON_CHECK}</span>
          <span class="goal-done-text">
            <a class="goal-done-name" href="#/savings/${goal.id}">${escapeHtml(goal.name)}</a>
            <span class="goal-done-meta u-tabular">${escapeHtml(capitalized(facts))}</span>
          </span>
        </li>`;
        })
        .join("")}
    </ul>
  `;
}

// --- a milestone's accounts --------------------------------------------------------

// Under the account's name: the goal's own name when it says something more,
// then the bank and SimpleFIN's name for the account.
function accountQuietLine(account) {
  const source = accountSource({ ...account, name: account.account_name });
  const said = `${account.account_name} ${source}`.toLowerCase();
  const goal = said.includes(account.goal_name.toLowerCase()) ? "" : account.goal_name;
  return [goal, source].filter(Boolean).join(" · ");
}

// "73% of what's saved so far". An only account has all of it, so it says nothing.
function shareText(milestone, account) {
  if (milestone.accounts.length < 2 || account.saved_cents === 0) return "";
  const share = account.share_percent === 0 ? "Less than 1%" : `${account.share_percent}%`;
  return `${share} of what's saved so far`;
}

/** One account in a milestone. Its bar always means one thing: how far it is
    toward the aim beside it, so an account with no aim has none and says its
    part of what's saved instead. With a shade it's a row on the milestone's
    own page: a dot matches its part of the bar up there, the name leads to
    the account, and Edit to its aim. */
export function milestoneAccountMarkup(milestone, account, shade = null) {
  const onPage = shade !== null;
  const aim = account.budget_display;
  const share = shareText(milestone, account);
  const quiet = accountQuietLine(account);
  const name = escapeHtml(account.account_name);

  const hints = [];
  if (account.balance_display && account.saved_cents === 0) hints.push("Ready for its first deposit");
  else if (account.state === "done") hints.push("Your aim is met");
  else if (aim) hints.push(`${account.to_go_display} to your aim`);
  if (share && (onPage || !aim)) hints.push(share);
  if (onPage && !aim) hints.push("No aim set");

  return `
    <li class="goal-child">
      ${onPage ? `<span class="goal-child-dot" style="--shade: ${shade}%" aria-hidden="true"></span>` : ""}
      <div class="goal-child-body">
        <div class="goal-child-head">
          <div class="goal-child-id">
            ${
              onPage
                ? `<a class="goal-child-name" href="#/accounts/${encodeURIComponent(account.account_id)}">${name}</a>`
                : `<span class="goal-child-name">${name}</span>`
            }
            ${quiet ? `<span class="goal-child-source">${escapeHtml(quiet)}</span>` : ""}
          </div>
          <span class="goal-row-amounts u-tabular">${
            account.balance_display
              ? `<strong>${escapeHtml(account.saved_display)}</strong>${aim ? ` of ${escapeHtml(aim)}` : ""}`
              : "No balance yet"
          }</span>
        </div>
        ${aim ? barMarkup(account) : ""}
        ${
          hints.length || onPage
            ? `<div class="goal-row-foot">
                ${aim ? stateChip(account) : ""}
                <span class="goal-row-hint u-tabular">${escapeHtml(hints.join(" · "))}</span>
                ${
                  onPage
                    ? `<a class="link goal-child-edit" href="#/savings/${account.goal_id}" aria-label="Edit ${name} in ${escapeHtml(milestone.name)}">Edit</a>`
                    : ""
                }
              </div>`
            : ""
        }
      </div>
    </li>
  `;
}
