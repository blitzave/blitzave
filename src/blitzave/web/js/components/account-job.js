// BlitZave — "What's this account for?": the sheet that gives an account its
// job. Every account that holds money does one: checking, savings, or a home
// for goals. One that holds goals keeps its job until they move, and the
// sheet says so before anyone tries; the engine's 409 is only the backstop.

import * as api from "../api.js?v=accounts";
import { closeSheet, openSheet } from "../sheet.js";
import { esc, onSegments, say, segments } from "../ui.js";
import { shortName } from "./account-name.js";

const MONEY = [
  ["checking", "Checking", "Pay comes in. Everyday spending and card payments go out."],
  ["savings", "Savings", "A short buffer. Rent and groceries wait here until they're due."],
  ["targeted", "Goal account", "Goals live here. Money for something months or years away."],
];
const OWED = [
  ["credit_card", "Credit card", "What you've spent on it and haven't paid back yet."],
  ["loan", "Loan", "Money you're paying back over time."],
];
const LABELS = Object.fromEntries([...MONEY, ...OWED]);

export const isCard = (account) => account.account_type === "liability";
const jobOf = (account) => (isCard(account) ? account.liability_type : account.asset_type);
/** "Checking", "Goal account", "Credit card"… */
export const jobName = (account) => LABELS[jobOf(account)] || "Account";

/** The words an account's own job is saved with. */
export const jobBody = (type, job) => ({
  account_type: type,
  [type === "asset" ? "asset_type" : "liability_type"]: job,
});

export function joinNames(names) {
  return names.length <= 1 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}

/** `goals` are the ones living in it. `changed` runs once a job is saved. */
export function openJobSheet(account, { goals = [], changed }) {
  const held = account.asset_type === "targeted" ? goals : [];
  let type = account.account_type;
  let job = jobOf(account) || (type === "asset" ? "checking" : "credit_card");

  openSheet({
    title: `What's ${shortName(account)} for?`,
    render(body) {
      const one = held.length === 1;
      body.innerHTML = `
        <form class="form">
          ${held.length ? "" : segments("type", "What it holds", [["asset", "Money you have"], ["liability", "Money you owe"]], type)}
          <ul class="jobs" data-jobs></ul>
          ${held.length ? `<p class="hint">${esc(joinNames(held.map((g) => g.name)))} ${one ? "lives" : "live"} here. To give this account another job, move ${one ? "it" : "them"} to another goal account first.</p>` : ""}
          <div class="sheet-foot"><button type="button" class="btn btn-quiet" data-cancel>Cancel</button>
            <button type="submit" class="btn btn-main lit">Save</button></div>
        </form>`;
      const draw = () => {
        const jobs = type === "asset" ? MONEY : OWED;
        if (!jobs.some(([value]) => value === job)) job = jobs[0][0];
        body.querySelector("[data-jobs]").innerHTML = jobs
          .map(([value, name, about]) => {
            const shut = held.length && value !== "targeted";
            return `<li><label class="home-row${shut ? " is-closed" : ""}">
              <input type="radio" name="account-job" value="${value}"${value === job ? " checked" : ""}${shut ? " disabled" : ""}>
              <span>${name}<small>${about}</small></span></label></li>`;
          })
          .join("");
      };
      draw();
      onSegments(body, "type", (value) => {
        type = value;
        draw();
      });
      body.querySelector("[data-jobs]").addEventListener("change", (event) => (job = event.target.value));
      body.querySelector("[data-cancel]").addEventListener("click", closeSheet);
      body.querySelector("form").addEventListener("submit", async (event) => {
        event.preventDefault();
        // An account whose job was only a guess is answered by saving it as it is.
        if (!account.job_guessed && type === account.account_type && job === jobOf(account)) return closeSheet();
        const button = body.querySelector('[type="submit"]');
        button.disabled = true;
        try {
          await api.patchAccount(account.id, jobBody(type, job));
        } catch (err) {
          button.disabled = false;
          say(jobError(err), { kind: "problem" });
          return;
        }
        closeSheet();
        say(`${shortName(account)} is now ${/^[aeiou]/i.test(LABELS[job]) ? "an" : "a"} ${LABELS[job].toLowerCase()}${type === "asset" && job !== "targeted" ? " account" : ""}`);
        changed();
      });
    },
  });
}

function jobError(err) {
  if (err.status === 409 && String(err.detail || "").includes("holds goals")) {
    return "Goals live in this account. Move them to another goal account first.";
  }
  return err.status === 409 ? "That account is already set that way." : err.detail || "Couldn't save that. Try again.";
}

/** Why a name didn't save, in plain words. */
export const nameError = (err) =>
  err.status === 422 ? "That name is a bit long. Try one under 80 characters." : err.detail || "Couldn't save that name. Try again.";
