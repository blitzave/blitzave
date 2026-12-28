// BlitZave — one account (#/accounts/:id): its name, its balance, whether it
// adds up, and its own transactions. "Rename" opens a box right here, and the
// chip beside it says what the account is for and changes that.

import * as api from "../api.js?v=accounts";
import { isCard, jobName, nameError, openJobSheet } from "../components/account-job.js";
import { nameToSend, shortName } from "../components/account-name.js";
import { mountTransactions } from "../components/transactions-list.js";
import { navigate } from "../router.js";
import { askIn, chev, esc, icon, longDate, say, trouble } from "../ui.js";

export async function render(root, params = {}) {
  root.innerHTML = `<div class="skeleton" style="width: 260px; height: 96px"></div>`;
  let account;
  try {
    account = (await api.listAccounts()).find((a) => a.id === params.id);
  } catch (err) {
    trouble(root, "Couldn't load this account", err, () => render(root, params));
    return;
  }
  if (!account) {
    root.innerHTML = `
      <div class="card empty-state"><p class="empty-state-title">We couldn't find that account</p>
        <p class="empty-state-body">It may have been removed. Your other accounts are a step back.</p>
        <a class="btn btn-soft lit" href="#/accounts">Back to Accounts</a></div>`;
    return;
  }
  draw(root, account);
}

function draw(root, account) {
  const id = esc(account.id);
  root.innerHTML = `
    <h2 class="detail-name" data-flip="name-${id}" data-flip-size></h2>
    <div class="detail-bal num" data-flip="bal-${id}" data-flip-size></div>
    <div data-arrive>
      <div data-about></div>
      <div data-rows></div>
      <div data-remove></div>
    </div>`;
  about(root, account);
  mountTransactions(root.querySelector("[data-rows]"), { account });
  // Only an account SimpleFIN no longer returns can be removed here; one it
  // still tracks is removed in SimpleFIN. A sync never deletes an account: it
  // stays, with its history, until this button removes it (a bank linked again
  // takes its old account over instead).
  if (account.tracked === false) removal(root.querySelector("[data-remove]"), account);
}

/** Everything above the transactions, so a new name redraws only this. */
function about(root, account) {
  const name = shortName(account);
  root.querySelector(".detail-name").textContent = name;
  root.querySelector(".detail-bal").textContent = account.balance_display;
  // The engine's own sentence: does the balance add up? A gap is never a
  // failure, so it gets a plain mark, never a color.
  const adds = account.reconciliation;
  const asOf = account.balance_as_of ? `As of ${longDate(account.balance_as_of.slice(0, 10))}.` : "";
  const box = root.querySelector("[data-about]");
  box.innerHTML = `
    <p class="ok">${icon(adds?.status === "matches" ? "check" : "info", `ic-s${adds?.status === "matches" ? "" : " is-plain"}`)}<span>${esc([adds?.sentence, asOf].filter(Boolean).join(" "))}</span></p>
    ${account.sync_health?.note ? `<p class="fine detail-note">${esc(account.sync_health.note)}</p>` : ""}
    <div class="detail-tools">
      <button type="button" class="btn btn-soft lit" data-rename aria-label="Rename ${esc(name)}">Rename</button>
      <button type="button" class="pick-chip" data-job aria-label="What it's for: ${esc(jobName(account))}">${esc(jobName(account))}${chev}</button>
    </div>`;
  box.querySelector("[data-rename]").addEventListener("click", () => rename(root, account));
  box.querySelector("[data-job]").addEventListener("click", async () => {
    // What lives here decides whether its job can change.
    const goals = isCard(account) ? [] : (await api.listGoals().catch(() => ({ accounts: [] }))).accounts.find((home) => home.id === account.id)?.goals;
    openJobSheet(account, { goals: goals || [], changed: () => render(root, { id: account.id }) });
  });
}

// Enter saves, Escape leaves the name as it was. Emptied, the box shows
// SimpleFIN's name, which is what saving would use.
function rename(root, account) {
  const tools = root.querySelector(".detail-tools");
  const form = document.createElement("form");
  form.className = "detail-rename";
  form.noValidate = true;
  form.innerHTML = `
    <div><input class="input" id="account-rename-input" aria-label="Name" aria-describedby="account-rename-hint" autocomplete="off" maxlength="80"
      value="${esc(shortName(account))}" placeholder="${esc(account.simplefin_name || "")}">
      <button type="submit" class="btn btn-main lit">Save</button><button type="button" class="btn btn-quiet" data-cancel>Cancel</button></div>
    <p class="fine" id="account-rename-hint">SimpleFIN calls it ${esc(account.simplefin_name)}. Leave this empty to use that.</p>
    <p class="field-error" role="alert" hidden></p>`;
  tools.replaceWith(form);
  const input = form.querySelector("input");
  const close = () => {
    about(root, account);
    root.querySelector("[data-rename]").focus({ preventScroll: true });
  };
  form.querySelector("[data-cancel]").addEventListener("click", close);
  input.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    event.preventDefault();
    close();
  });
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const name = nameToSend(account, input.value);
    if (name === undefined) return close();
    const button = form.querySelector('[type="submit"]');
    button.disabled = true;
    try {
      // The answer is the whole account: the balance check's sentence uses the name too.
      account = await api.patchAccount(account.id, { name });
      say(`Now called ${shortName(account)}`);
      close();
    } catch (err) {
      button.disabled = false;
      const error = form.querySelector(".field-error");
      error.textContent = nameError(err);
      error.hidden = false;
    }
  });
  input.focus({ preventScroll: true });
  input.select();
}

// Power underneath: removing is a quiet button at the very bottom, and it
// asks once, in place, before anything goes.
function removal(box, account) {
  box.innerHTML = `
    <div class="card detail-remove"><p>SimpleFIN no longer returns this account. Its history stays until you remove it.</p>
      <div class="tx-acts"><button type="button" class="btn btn-well lit" data-remove-account>Remove account</button></div></div>`;
  const button = box.querySelector("[data-remove-account]");
  button.addEventListener("click", () =>
    askIn(button.parentElement, {
      text: "Remove this account and all its transactions? A safety copy is saved first.",
      yes: "Remove account",
      run: async () => {
        try {
          await api.removeAccount(account.id);
        } catch (err) {
          const detail = err.detail || "";
          say(
            err.status !== 409
              ? detail || "Couldn't remove it. Try again."
              : detail.includes("goals")
                ? "A goal lives in this account. Move or delete it first, then remove the account."
                : "SimpleFIN is returning this account again, so it stays.",
            { kind: "problem" },
          );
          return false;
        }
        say(`${shortName(account)} is gone. A safety copy was saved first`);
        navigate("/accounts");
        return true;
      },
    }),
  );
}
