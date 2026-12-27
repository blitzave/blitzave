// BlitZave — Accounts (#/accounts). What you have, grouped by the job each
// account does, and beside it your cards as a small stack: pull one up and
// its latest charges are underneath.
//
// A new account leads the page with one question, since BlitZave guessed its
// job from its name: "Looks like checking. Is that right?". Any answer moves
// it to its group.
//
// A row opens the account's own page, and its name and balance travel there.
// Its menu renames it in place, or changes what it's for (account-job.js).
//
// The two totals are the engine's, the same ones Home shows. A group only
// says one when it holds every account that total counts.

// Versioned import: a tab left open across an update still holds the old
// api.js, which lacks the goal, export and skipped-accounts calls (LESSONS.md 13).
import * as api from "../api.js?v=accounts";
import { isCard, jobBody, jobName, joinNames, nameError, openJobSheet } from "../components/account-job.js";
import { accountLabel, accountName, bankLine, bankName, nameToSend, shortName, simplefinName } from "../components/account-name.js";
import { calm, calmName, chev, closeMenus, esc, fig, flip, foldId, icon, say, shortDate, tile, trouble } from "../ui.js";

const open = (account) => `#/accounts/${encodeURIComponent(account.id)}`;

export async function render(root) {
  root.innerHTML = `<div class="accounts"><div class="skeleton" style="height: 220px"></div><div class="skeleton" style="height: 220px"></div></div>`;
  let page;
  try {
    page = await load();
  } catch (err) {
    trouble(root, "Couldn't load your accounts", err, () => render(root));
    return;
  }
  draw(root, page);
}

async function load() {
  // Only the accounts are the page. The rest are courtesies it works without.
  const [accounts, goals, home, left] = await Promise.all([
    api.listAccounts(),
    api.listGoals().catch(() => null),
    api.home().catch(() => null),
    api.listSkippedAccounts().catch(() => ({ skipped: [] })),
  ]);
  return {
    accounts,
    home,
    skipped: left.skipped,
    goals: new Map((goals?.accounts || []).map((h) => [h.id, h.goals])),
    milestones: new Map((goals?.milestones || []).map((m) => [m.id, m.name])),
  };
}

async function refresh(root) {
  const page = await load();
  flip(root, () => draw(root, page));
}

function draw(root, page) {
  const { accounts, home } = page;
  if (!accounts.length) {
    root.innerHTML = `
      <div class="card empty-state"><p class="empty-state-title">Nothing connected yet</p>
        <p class="empty-state-body">Sync with your bank to bring your accounts in.</p>
        <button type="button" class="btn btn-main lit" data-sync>Sync accounts</button></div>${leftOut(page.skipped)}`;
    root.querySelector("[data-sync]").addEventListener("click", () => document.getElementById("sync-btn").click());
    return;
  }

  const asked = accounts.filter((a) => a.job_guessed);
  const known = accounts.filter((a) => !a.job_guessed);
  const having = known.filter((a) => !isCard(a));
  const everyday = having.filter((a) => ["checking", "savings"].includes(a.asset_type));
  const goal = having.filter((a) => a.asset_type === "targeted");
  const other = having.filter((a) => !everyday.includes(a) && !goal.includes(a));
  const cards = known.filter(isCard);
  // A total counts every account of its kind, so it's only said beside all of them.
  const whole = (kind) => !asked.some((a) => !isCard(a) && (a.asset_type === "targeted") === (kind === "goal"));

  root.innerHTML = `
    <div class="accounts${cards.length ? "" : " no-cards"}">
      <div>
        ${asked.length ? askGroup(asked, page) : ""}
        ${group("Checking and savings", everyday, page, whole("cash") && !other.length ? home?.cash_display : "")}
        ${group("Goal accounts", goal, page, whole("goal") ? home?.saved_for_goals_display : "")}
        ${group("Other accounts", other, page, "")}
        ${leftOut(page.skipped)}
      </div>
      ${cards.length ? `<aside aria-label="Cards"><div class="wallet"></div><div class="card face-chips" data-recent></div></aside>` : ""}
    </div>`;
  wireRows(root, page);
  if (cards.length) wallet(root.querySelector("aside"), cards);
}

// --------------------------------- Groups ---------------------------------

function group(title, accounts, page, total) {
  if (!accounts.length) return "";
  const id = foldId();
  return `
    <section class="card group">
      <button type="button" class="group-head" aria-expanded="true" aria-controls="${id}" data-fold><h2>${title}</h2><span class="fig num">${esc(total || "")}</span>${chev}</button>
      <div class="fold is-open is-settled" id="${id}"><div class="in"><div class="list">${accounts.map((a) => row(a, page)).join("")}</div></div></div>
    </section>`;
}

/** What lives in a goal account, in a few words. */
function livesHere(account, page) {
  if (account.asset_type !== "targeted") return "";
  const goals = page.goals.get(account.id) || [];
  if (!goals.length) return "No goals yet";
  const milestone = page.milestones.get(goals[0].milestone_id);
  return milestone ? `Part of ${milestone}` : joinNames(goals.map((g) => g.name));
}

function row(account, page) {
  const name = shortName(account);
  const notes = [bankLine(account), account.sync_health?.note, livesHere(account, page)].filter(Boolean);
  const id = esc(account.id);
  return `
    <div class="acct" data-acct="${id}" data-lift data-flip="acct-${id}">
      <a class="acct-open press" href="${open(account)}">${tile(isCard(account) ? "card" : account.asset_type === "targeted" ? "goal" : "bank")}
        <span><span class="name" data-flip="name-${id}" data-flip-size>${esc(name)}</span><span class="notes">${notes.map((note) => `<small>${esc(note)}</small>`).join("")}</span></span>
        <span class="bal num" data-flip="bal-${id}" data-flip-size>${esc(account.balance_display)}</span></a>
      <div data-menu><button type="button" class="round" data-menu-button aria-label="More for ${esc(name)}" aria-haspopup="menu" aria-expanded="false">${icon("more")}</button>
        <div class="menu" role="menu"><a class="menu-item" role="menuitem" href="${open(account)}">Open</a>
          <button type="button" class="menu-item" role="menuitem" data-rename>Rename</button>
          <button type="button" class="menu-item" role="menuitem" data-job>Change what it's for</button></div></div>
    </div>`;
}

const guess = (account) => (account.liability_type === "credit_card" ? "a credit card" : jobName(account).toLowerCase());

/** New accounts whose job is still a guess lead the page, each with its question. */
function askGroup(accounts, page) {
  return `
    <section class="card group"><div class="group-head is-plain"><h2>Not sorted yet</h2></div><div class="list">${accounts
      .map(
        (a) => `
        <div class="asked">${row(a, page)}
          <div class="asked-line"><p>Looks like ${esc(guess(a))}. Is that right?</p>
            <button type="button" class="btn btn-well btn-small lit" data-right="${esc(a.id)}">That's right</button>
            <button type="button" class="btn btn-quiet btn-small" data-change="${esc(a.id)}">Change it</button></div></div>`,
      )
      .join("")}</div></section>`;
}

/** One calm line naming what BlitZave didn't bring in, or nothing at all. */
function leftOut(skipped) {
  if (!skipped.length) return "";
  const names = skipped.map((a) => (a.bank_name ? `${a.name} at ${a.bank_name}` : a.name));
  return `<p class="fine left-out">Left out: ${esc(joinNames(names))}. BlitZave tracks checking, savings and credit card accounts.</p>`;
}

function wireRows(root, page) {
  const find = (id) => page.accounts.find((a) => a.id === id);
  const jobSheet = (account) => openJobSheet(account, { goals: page.goals.get(account.id) || [], changed: () => refresh(root) });
  root.onclick = async (event) => {
    const at = (selector) => event.target.closest(selector);
    const mine = () => find(at("[data-acct]").dataset.acct);
    if (at("[data-rename]")) rename(root, at("[data-acct]"), mine());
    else if (at("[data-job]")) jobSheet(mine());
    else if (at("[data-change]")) jobSheet(find(at("[data-change]").dataset.change));
    else if (at("[data-right]")) {
      const account = find(at("[data-right]").dataset.right);
      at("[data-right]").disabled = true;
      try {
        // Sending the job it already has is all an answer is.
        await api.patchAccount(account.id, jobBody(account.account_type, isCard(account) ? account.liability_type : account.asset_type));
        await refresh(root);
      } catch (err) {
        say(err.detail || "Couldn't save that. Try again.", { kind: "problem" });
        refresh(root);
      }
    }
  };
}

/** The name turns into a box where it stands. Enter or leaving it saves;
 * Escape leaves the name as it was; emptied, it goes back to SimpleFIN's. */
function rename(root, el, account) {
  closeMenus();
  const name = el.querySelector(".name");
  const form = document.createElement("form");
  form.className = "acct-rename";
  form.innerHTML = `<input class="name-edit" aria-label="Name" maxlength="80" autocomplete="off" value="${esc(shortName(account))}" placeholder="${esc(account.simplefin_name || "")}">`;
  name.style.visibility = "hidden";
  el.append(form);
  const input = form.querySelector("input");
  input.focus({ preventScroll: true });
  input.select();
  let done = false;
  const finish = async (typed) => {
    if (done) return;
    done = true;
    const next = typed === undefined ? undefined : nameToSend(account, typed);
    if (next === undefined) {
      form.remove();
      name.style.visibility = "";
      return;
    }
    try {
      const saved = await api.patchAccount(account.id, { name: next });
      say(`Now called ${shortName(saved)}`);
    } catch (err) {
      say(nameError(err), { kind: "problem" });
    }
    refresh(root);
  };
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    finish(input.value);
  });
  input.addEventListener("blur", () => finish(input.value));
  input.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    event.preventDefault();
    finish();
  });
}

// --------------------------------- Wallet ---------------------------------
// The cards, stacked: the one in front is whole, the others show their name.

const SKINS = [
  ["linear-gradient(150deg, #0f5fae, #1670c4 58%, #2a93cc)", "#0f5fae"],
  ["linear-gradient(150deg, #0b5d66, #117f83 58%, #2aa392)", "#0b5d66"],
  ["linear-gradient(150deg, #3c3f9c, #5257bd 58%, #7480d6)", "#3c3f9c"],
  ["linear-gradient(150deg, #263a52, #3a5474 58%, #5f7f9f)", "#263a52"],
  ["linear-gradient(150deg, #67407f, #83569d 58%, #a67cba)", "#67407f"],
];

function wallet(aside, cards) {
  const box = aside.querySelector(".wallet");
  let order = [...cards].reverse(); // back to front: the first card starts in front
  box.innerHTML = cards.map((card, i) => face(card, SKINS[i % SKINS.length])).join("");
  const faces = new Map(cards.map((card, i) => [card, box.children[i]]));
  const step = cards.length === 2 ? 68 : 56;
  box.style.height = `${224 + step * (cards.length - 1)}px`;

  const stack = () =>
    order.forEach((card, i) => {
      const el = faces.get(card);
      const depth = order.length - 1 - i;
      el.style.setProperty("--dy", `${i * step}px`);
      el.style.setProperty("--ds", Math.max(0.8, 1 - depth * (order.length > 3 ? 0.035 : 0.06)));
      el.style.zIndex = i + 1;
      el.setAttribute("aria-pressed", String(!depth));
    });

  /** Up out of the stack, then down in front of it. */
  const pull = (card) => {
    const el = faces.get(card);
    const from = order.indexOf(card);
    if (from === order.length - 1) return;
    const [dy, ds] = [from * step, el.style.getPropertyValue("--ds")];
    order = [...order.filter((c) => c !== card), card];
    stack();
    recent(aside, card);
    if (calm()) return;
    const top = (order.length - 1) * step;
    const up = Math.min(dy - 74, -74);
    const down = getComputedStyle(document.documentElement).getPropertyValue("--smooth").trim();
    el.animate(
      [
        { translate: `0 ${dy}px`, scale: ds, zIndex: from + 1, easing: "cubic-bezier(0.3, 0, 0.2, 1)" },
        { translate: `0 ${up}px`, scale: 0.97, zIndex: from + 1, offset: 0.27, easing: "steps(1, end)" },
        { translate: `0 ${up}px`, scale: 0.97, zIndex: order.length + 1, offset: 0.271, easing: down },
        { translate: `0 ${top}px`, scale: 1, zIndex: order.length + 1 },
      ],
      { duration: 760 },
    );
  };
  cards.forEach((card) => {
    const el = faces.get(card);
    el.addEventListener("click", () => pull(card));
    // It leans toward the pointer, and the light on it follows.
    el.addEventListener("pointermove", (event) => {
      if (event.pointerType !== "mouse" || calm()) return;
      const r = el.getBoundingClientRect();
      const x = (event.clientX - r.left) / r.width - 0.5;
      const y = (event.clientY - r.top) / r.height - 0.5;
      el.style.setProperty("--ry", `${x * 9}deg`);
      el.style.setProperty("--tilt", `${-y * 7}deg`);
      el.style.setProperty("--sheen", `${50 - x * 90}%`);
    });
    el.addEventListener("pointerleave", () => ["--ry", "--tilt", "--sheen"].forEach((k) => el.style.removeProperty(k)));
  });
  stack();
  recent(aside, order[order.length - 1]);
}

function face(card, [skin, under]) {
  const name = shortName(card);
  const digits = accountLabel(card) !== name || accountName(card) !== name ? card.account_number : "";
  return `
    <button type="button" class="face" style="--skin: ${skin}; --under: ${under}" aria-label="${esc(`${name}, ${card.balance_display}`)}">
      <span class="face-top"><span>${esc(bankName(card) || jobName(card))}</span><span class="num">${digits ? `...${esc(digits)}` : ""}</span></span>
      <span class="face-name">${esc(name)}</span>${simplefinName(card) ? `<small class="face-was">${esc(simplefinName(card))}</small>` : ""}
      <span class="face-foot"><small>${card.liability_type === "loan" ? "Still to pay" : "On this card"}</small><span class="fig num">${fig(card.balance_display.replace(/^-/, ""))}</span></span>
    </button>`;
}

let asking = 0;

/** The card in front: its last few charges, and the way to the rest. */
async function recent(aside, card) {
  const box = aside.querySelector("[data-recent]");
  const mine = ++asking;
  let rows = [];
  try {
    rows = (await api.listTransactions({ account_id: card.id, kind: "transaction", limit: 4 })).transactions;
  } catch {
    // The card's own page says what's wrong; here there's just nothing to list.
  }
  if (mine !== asking) return;
  const notes = [card.sync_health?.note].filter(Boolean);
  box.innerHTML = `
    ${notes.map((note) => `<p class="fine">${esc(note)}</p>`).join("")}
    ${rows
      .map(
        (tx) => `<div class="mini"><div>${esc(calmName(tx.merchant_name || tx.description))}<small>${shortDate(tx.purchased_on)}${tx.status === "pending" ? ", pending" : ""}</small></div>
          <b class="num">${esc(tx.amount_cents > 0 ? `+${tx.amount_display}` : tx.amount_display.replace("-", ""))}</b></div>`,
      )
      .join("")}
    <a class="btn btn-quiet" href="${open(card)}">See everything on this card</a>`;
}
