// BlitZave — the small pieces goals are drawn with, shared by Savings, the
// goal sheets and a milestone's own page. Data in, escaped markup out.
//
// Every figure is the engine's (GET /api/goals): the *_display strings, the
// percents and the shares. Percents are used only to size a bar or a ring.

import { accountSource } from "./account-name.js";
import { esc, longDate, orb, tile } from "../ui.js";

/** "2027-05-06" as "May 6, 2027": a goal's date is often another year's. */
export function fullDate(iso) {
  return iso ? `${longDate(iso)}, ${iso.slice(0, 4)}` : "";
}

/** When it's due, in words. "" when it has no date and never repeats. */
export function scheduleText(goal) {
  if (goal.schedule === "recurring") {
    const every = goal.period_months === 1 ? "Every month" : `Every ${goal.period_months} months`;
    return goal.ends_on ? `${every}, until ${fullDate(goal.ends_on)}` : every;
  }
  return goal.target_on ? `By ${fullDate(goal.target_on)}` : "";
}

/** The engine's percent, whole. Never 100% for a goal that isn't funded yet,
 * and never 0% once there's money in it. */
export function percentText(goal) {
  const whole = Math.floor(goal.saved_percent);
  if (whole < 1 && goal.saved_cents > 0) return "<1%";
  return `${goal.state !== "done" && whole >= 100 ? 99 : whole}%`;
}

/** A goal's ring with its percent, or anything else, in the middle. */
export function goalOrb(goal, inside = percentText(goal)) {
  return orb(goal.saved_percent, {
    cls: goal.state === "done" ? "is-done" : "",
    inside: `<b class="num">${esc(inside)}</b>`,
  });
}

export const facts = (rows) =>
  rows
    .filter(([, value]) => value)
    .map(([label, value], i) => `<div class="subline rise" style="--n: ${i + 1}"><small>${label}</small><b>${value}</b></div>`)
    .join("");

// ------------------------------ What's completed ------------------------------

/** "bought September 12", with the year only when it isn't this one. A
 * milestone, or an account in one, isn't bought: it's completed. */
export function completedText(goal) {
  const word = goal.is_milestone || goal.milestone_id != null ? "completed" : "bought";
  const thisYear = goal.completed_on.startsWith(String(new Date().getFullYear()));
  return `${word} ${thisYear ? longDate(goal.completed_on) : fullDate(goal.completed_on)}`;
}

/** "$350.00, bought October 29". An account's aim in a milestone was only
 * ever a help, so it isn't shown as if that much was there. */
export function completedFacts(goal) {
  const text = [goal.milestone_id != null ? "" : goal.budget_display, completedText(goal)].filter(Boolean).join(", ");
  return text[0].toUpperCase() + text.slice(1);
}

/** Completed goals, each a card that opens its sheet over the page `at`. */
export function completedRow(goals, at) {
  return `
    <div class="done-row">${goals
      .map(
        (goal) => `
        <a class="card" href="#${at}?goal=${goal.id}" data-sheet data-flip="done-${goal.id}">${tile("check", "is-check")}
          <span><strong>${esc(goal.name)}</strong><small class="num">${esc(completedFacts(goal))}</small></span></a>`,
      )
      .join("")}</div>`;
}

// ---------------------------- A milestone's accounts ----------------------------

/** Under an account's name: the goal's own name when it says something more,
 * then the bank and SimpleFIN's name for the account. */
export function partSource(account) {
  const source = accountSource({ ...account, name: account.account_name });
  const said = `${account.account_name} ${source}`.toLowerCase();
  return [said.includes(account.goal_name.toLowerCase()) ? "" : account.goal_name, source].filter(Boolean).join(", ");
}

/** How it's doing: how far to its aim if it has one, or its part of what's
 * saved. An only account has all of it, so its part says nothing. */
export function partHint(milestone, account) {
  if (account.balance_display && account.saved_cents === 0) return "Ready for its first deposit";
  if (account.state === "done") return "Your aim is met";
  if (account.budget_display) return `${account.to_go_display} to your aim of ${account.budget_display}`;
  if (milestone.accounts.length < 2 || !account.saved_cents) return "";
  return `${account.share_percent === 0 ? "Less than 1%" : `${account.share_percent}%`} of what's saved so far`;
}

export const partSaved = (account) => (account.balance_display ? account.saved_display : "No balance yet");
