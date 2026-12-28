// BlitZave — the list of transactions, one month at a time. Two pages use it:
//
//   mountTransactions(root, { filters })     Transactions: every account, by day
//   mountTransactions(root, { account })     one account's own page: one short list
//
// A row's category is a chip: pick another and it's filed there and then, with
// an Undo. Opening a row (transaction-more.js) shows what the bank wrote, tags,
// and the rest: file every one like it, split it, link it to its other side.
// Two linked transactions are one row, because no money was spent or earned.
//
// The month is asked for whole (the engine's most is 500 rows at a time), so
// All, Spending, Money in and Transfers only choose which rows show.
//
// Money rule: every figure a person reads is an amount_display string.
// amount_cents is only ever asked which way the money went.

import * as api from "../api.js?v=transactions";
import { openSheet } from "../sheet.js";
import { calmName, categoryIcon, chev, esc, foldId, icon, monthOf, onSegments, pickSegment, say, segments, shortDate, tile, trouble } from "../ui.js";
import { accountLabel, shortName } from "./account-name.js";
import { renderLinkedPairs } from "./linked-pairs.js";
import { monthBeside, monthName, monthStepper, showMonth, thisMonth } from "./months.js";
import { fillMore, fillPair } from "./transaction-more.js";

const MOST = 500; // the engine's largest page
const UNSORTED = "none"; // the category filter's "Not sorted yet"

const KINDS = [
  ["all", "All"],
  ["spending", "Spending"],
  ["in", "Money in"],
  ["moved", "Transfers"],
];
const linked = (item) => item.kind === "pair" || item.transfer_id != null;
const SHOWS = {
  all: () => true,
  spending: (item) => !linked(item) && item.amount_cents < 0,
  in: (item) => !linked(item) && item.amount_cents > 0,
  moved: linked,
};
/** Spending no category claims yet. Money in needs none, and a transfer isn't spending. */
export const unsorted = (item) => SHOWS.spending(item) && !item.splits.length;

const SORTS = [
  ["date", "Newest first"],
  ["amount", "Largest first"],
  ["description", "By name"],
];

function dayName(iso) {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" });
}

// ---------------------------------- The list ----------------------------------

/** `filters` can start it at a month, a day, a category, a tag or an account:
 * other pages link in that way. Returns { reload }. */
export function mountTransactions(root, { account = null, filters = {} } = {}) {
  const asked = filters.month && filters.month <= thisMonth() ? filters.month : thisMonth();
  const state = {
    month: asked, // a month still to come falls back to this one
    day: filters.day || "",
    kind: "all",
    q: "",
    categoryId: filters.categoryId || "",
    tagId: filters.tagId || "",
    accountId: account ? account.id : filters.accountId || "",
    sort: "date",
  };
  const ctx = {
    categories: [],
    tags: [],
    accounts: [],
    pairs: new Map(), // one account's page: each linked pair, by its id
    accountName: (raw) => {
      const found = ctx.accounts.find((a) => a.display_name === raw);
      return found ? shortName(found) : raw || "";
    },
    accountLabel: (raw) => {
      const found = ctx.accounts.find((a) => a.display_name === raw);
      return found ? accountLabel(found) : raw || "";
    },
    category: (id) => ctx.categories.find((c) => String(c.id) === String(id)),
    changed, // one row was filed or tagged
    reload: () => load(),
  };

  let rows = [];
  let total = 0;
  let dayTotals = new Map(); // "2026-12-17" → "$50.73", this month only
  let turn = 0; // the newest load wins
  let typing = null;

  const $ = (selector) => root.querySelector(selector);

  root.innerHTML = `
    <div class="tools">
      ${monthStepper()}
      ${account ? "" : segments("kind", "Show", KINDS, "all")}
      <label class="find"><span class="sr">Search the month</span>${icon("search")}<input class="input" type="search" placeholder="Search the month" data-find></label>
      <button type="button" class="round tools-more" aria-label="Filters" title="Filters" aria-expanded="false" aria-controls="tx-filters" data-fold>${icon("sliders")}</button>
    </div>
    <div class="fold" id="tx-filters"><div class="in"><div class="card tx-filters"></div></div></div>
    <div class="tx-chosen" data-chosen hidden></div>
    <div class="days" data-days><div class="skeleton" style="height: 220px"></div></div>`;

  wire();
  start();
  return { reload: () => load() };

  async function start() {
    try {
      const [categories, tags, accounts, pairs] = await Promise.all([
        api.listCategories(),
        api.listTags(),
        api.listAccounts(),
        account ? api.listAdjustments().catch(() => []) : [],
      ]);
      Object.assign(ctx, { categories, tags, accounts, pairs: new Map(pairs.map((pair) => [pair.id, pair])) });
    } catch (err) {
      trouble(root, "Couldn't load transactions", err, () => mountTransactions(root, { account, filters }));
      return;
    }
    drawFilters();
    await load({ first: true });
  }

  async function load({ first = false, more = false, by = 0 } = {}) {
    const mine = ++turn;
    showMonth(root, state.month, by);
    drawChosen();
    const list = $("[data-days]");
    list.setAttribute("aria-busy", "true");
    try {
      const [found, today] = await Promise.all([
        api.listTransactions({
          account_id: state.accountId,
          ...monthOf(state.month),
          q: state.q,
          category_id: state.categoryId === UNSORTED ? "" : state.categoryId,
          tag_id: state.tagId,
          sort: state.sort,
          order: state.sort === "description" ? "asc" : "desc",
          limit: MOST,
          offset: more ? rows.length : 0,
          group_pairs: true,
        }),
        dailyTotals(),
      ]);
      if (mine !== turn) return;
      rows = more ? [...rows, ...found.transactions] : found.transactions;
      total = found.total;
      dayTotals = today;
      drawRows();
      if (first && state.day) lightDay();
    } catch (err) {
      if (mine !== turn) return;
      trouble(list, "Couldn't load transactions", err, () => load({ first }));
    } finally {
      if (mine === turn) list.removeAttribute("aria-busy");
    }
  }

  /** What each day came to, where the engine says so: Home's own figures, for
   * the month it's showing. Any filter, and a day's total isn't these rows'. */
  async function dailyTotals() {
    const plain = !account && !state.q && !state.categoryId && !state.tagId && !state.accountId;
    if (!plain || state.sort !== "date" || state.month !== thisMonth()) return new Map();
    const home = await api.home().catch(() => null);
    return new Map(
      (home?.daily_spending || [])
        .filter((day) => day.spent_cents > 0)
        .map((day) => [`${state.month}-${String(day.day).padStart(2, "0")}`, day.spent_display]),
    );
  }

  // -------------------------------- Tools --------------------------------

  function drawFilters() {
    const option = (value, label, chosen) =>
      `<option value="${esc(value)}"${String(value) === String(chosen) ? " selected" : ""}>${esc(label)}</option>`;
    const pick = (name, label, all, options) => `
      <label class="field"><span class="field-label">${label}</span>
        <select class="select" data-filter="${name}">${all ? option("", all, state[name]) : ""}${options.map(([v, l]) => option(v, l, state[name])).join("")}</select></label>`;
    const named = (list, label = (x) => x.name) =>
      [...list].map((x) => [x.id, label(x)]).sort((a, b) => a[1].localeCompare(b[1]));
    $(".tx-filters").innerHTML = `
      <div class="tx-picks">
        ${account ? pick("kind", "Show", "", KINDS) : ""}
        ${pick("categoryId", "Category", "Every category", [[UNSORTED, "Not sorted yet"], ...named(ctx.categories)])}
        ${pick("tagId", "Tag", "Every tag", named(ctx.tags))}
        ${account ? "" : pick("accountId", "Account", "Every account", named(ctx.accounts, accountLabel))}
        ${pick("sort", "Order", "", SORTS)}
      </div>
      <div class="tx-extra">
        <button type="button" class="btn btn-quiet" data-ask-bank></button>
        <button type="button" class="btn btn-quiet" data-pairs>See every linked pair</button>
      </div>`;
  }

  /** What's being left out, said where the rows are: tap one to let it go. */
  function drawChosen() {
    const chosen = [
      ["categoryId", state.categoryId === UNSORTED ? "Not sorted yet" : ctx.category(state.categoryId)?.name],
      ["tagId", ctx.tags.find((t) => String(t.id) === String(state.tagId))?.name],
      !account && ["accountId", ctx.accounts.filter((a) => a.id === state.accountId).map(accountLabel)[0]],
    ].filter((chip) => chip && chip[1]);
    const box = $("[data-chosen]");
    box.hidden = !chosen.length;
    box.innerHTML = `<span>Showing only</span>${chosen
      .map(([key, name]) => `<button type="button" class="chip chip-accent" data-drop="${key}" aria-label="Stop showing only ${esc(name)}">${esc(name)}${icon("close", "ic-s")}</button>`)
      .join("")}`;
    const ask = $("[data-ask-bank]");
    if (!ask) return;
    ask.textContent = `Ask the bank for ${monthName(state.month, { month: "long" })} again`;
    ask.disabled = window.__bz.syncs === false;
  }

  function step(by) {
    const next = monthBeside(state.month, by);
    if (next > thisMonth()) return;
    state.month = next;
    state.day = "";
    load({ by });
  }

  async function askBank(button) {
    const month = state.month;
    const name = monthName(month);
    button.disabled = true;
    say(`Checking ${name} with your bank`, { kind: "busy" });
    try {
      await api.syncMonth(month);
      say(`${name} is up to date`);
      if (state.month === month) await load();
    } catch (err) {
      say(`Couldn't check ${name} just now. ${typeof err.detail === "string" ? err.detail : "What's here is unchanged."}`, { kind: "problem" });
    } finally {
      button.disabled = false;
    }
  }

  function wire() {
    root.addEventListener("click", (event) => {
      const at = (selector) => event.target.closest(selector);
      if (at("[data-step]")) step(Number(at("[data-step]").dataset.step));
      else if (at("[data-drop]")) {
        state[at("[data-drop]").dataset.drop] = "";
        drawFilters();
        load();
      } else if (at("[data-ask-bank]")) askBank(at("[data-ask-bank]"));
      else if (at("[data-pairs]")) {
        openSheet({ title: "Linked pairs", render: (body) => renderLinkedPairs(body, { onUnlinked: () => load() }) });
      } else if (at("[data-clear]")) clear();
      else if (at("[data-older]")) load({ more: true });
      else if (at("[data-file]")) {
        const choice = at("[data-file]");
        file(choice.closest("[data-tx]").dataset.tx, choice.dataset.file);
      } else if (at("[data-menu-button]")) fillMenu(at("[data-menu-button]")); // before ui.js opens it
      else if (at(".tx-open")) fillRow(at("[data-tx]"));
    });
    root.addEventListener("change", (event) => {
      const filter = event.target.dataset.filter;
      if (!filter) return;
      state[filter] = event.target.value;
      if (filter === "kind") drawRows();
      else load();
    });
    onSegments(root, "kind", (kind) => {
      state.kind = kind;
      drawRows();
    });
    $("[data-find]").addEventListener("input", (event) => {
      clearTimeout(typing);
      typing = setTimeout(() => {
        state.q = event.target.value.trim();
        load();
      }, 220);
    });
  }

  function clear() {
    Object.assign(state, { q: "", kind: "all", categoryId: "", tagId: "", accountId: account ? account.id : "" });
    $("[data-find]").value = "";
    const seg = $('[data-seg="kind"]');
    if (seg) pickSegment(seg, "all");
    drawFilters();
    load();
  }

  // --------------------------------- Rows ---------------------------------

  function drawRows() {
    const shown = rows.filter(SHOWS[state.kind]).filter((item) => state.categoryId !== UNSORTED || unsorted(item));
    const list = $("[data-days]");
    if (!shown.length) {
      list.innerHTML = nothing();
      return;
    }
    const byDay = !account && state.sort === "date";
    const totals = state.kind === "all" || state.kind === "spending" ? dayTotals : new Map();
    list.innerHTML = byDay
      ? [...new Set(shown.map((item) => item.purchased_on))]
          .map(
            (day) => `
            <section class="day" data-day="${day}" aria-label="${esc(dayName(day))}">
              <div class="day-head"><h2>${esc(dayName(day))}</h2><span class="num">${esc(totals.get(day) || "")}</span></div>
              <div class="card">${shown.filter((item) => item.purchased_on === day).map((item) => row(item)).join("")}</div>
            </section>`,
          )
          .join("")
      : `<section class="day"><div class="card">${shown.map((item) => row(item, { dated: true })).join("")}</div></section>`;
    if (rows.length < total) {
      list.insertAdjacentHTML("beforeend", `<p class="tx-older"><button type="button" class="btn btn-soft lit" data-older>Show more of ${esc(monthName(state.month))}</button></p>`);
    }
  }

  function nothing() {
    const narrowed = state.q || state.kind !== "all" || state.categoryId || state.tagId || (!account && state.accountId);
    return narrowed
      ? `<div class="card none"><strong>Nothing matches</strong>Try another word, or show everything.<br>
          <button type="button" class="btn btn-quiet" data-clear>Show everything</button></div>`
      : `<div class="card none"><strong>Nothing in ${esc(monthName(state.month))}</strong>If you expected something here, ask the bank for this month again. It's under the filters.</div>`;
  }

  /** The day another page pointed at, brought into view and lit once. */
  function lightDay() {
    const day = $(`[data-day="${CSS.escape(state.day)}"]`);
    if (!day) return;
    const scroller = document.getElementById("scroller");
    scroller.scrollTop += day.getBoundingClientRect().top - scroller.getBoundingClientRect().top - 90;
    day.classList.add("is-lit");
  }

  function row(item, { dated = false, fresh = false } = {}) {
    const id = foldId();
    const { name, note, glyph, amount, tone } = item.kind === "pair" ? pairWords(item) : item.transfer_id != null ? legWords(item) : words(item);
    const small = [dated ? shortDate(item.purchased_on) : "", item.status === "pending" ? "Pending" : "", note].filter(Boolean).join(", ");
    return `
      <div class="tx" data-tx="${esc(item.id)}" data-lift>
        <div class="tx-line">
          <button type="button" class="tx-open" aria-expanded="false" aria-controls="${id}" data-fold>
            ${tile(glyph)}<span><span class="name">${esc(name)}</span><small>${esc(small)}</small></span></button>
          ${linked(item) ? "" : chip(item, fresh)}
          <span class="num amt${tone}">${esc(amount)}</span>
        </div>
        <div class="fold" id="${id}"><div class="in"><div class="tx-more"></div></div></div>
      </div>`;
  }

  function words(tx) {
    const into = tx.amount_cents > 0;
    const first = tx.splits.length ? ctx.category(tx.splits[0].category_id)?.name : "";
    return {
      name: calmName(tx.merchant_name || tx.description),
      note: account ? "" : ctx.accountName(tx.account_display_name),
      glyph: first ? categoryIcon(first) : into ? "arrive" : "question",
      amount: into ? `+${tx.amount_display}` : tx.amount_display,
      tone: into ? " is-in" : "",
    };
  }

  /** Two linked transactions as one: where the money went, once. */
  function pairWords(pair) {
    const [from, to] = pair.legs; // the debit first: the money left `from`
    if (pair.transfer_kind !== "transfer") {
      return {
        name: calmName(from.merchant_name || from.description),
        note: pair.transfer_kind === "credit" ? "Charged, then credited back" : "Charged, then refunded",
        glyph: "moved",
        amount: to.amount_display,
        tone: " is-quiet",
      };
    }
    const card = ctx.accounts.find((a) => a.display_name === to.account_display_name)?.account_type === "liability";
    return {
      name: `${ctx.accountName(from.account_display_name)} to ${ctx.accountName(to.account_display_name)}`,
      note: card ? "Card payment" : "Between your accounts",
      glyph: "moved",
      amount: to.amount_display,
      tone: " is-quiet",
    };
  }

  /** One side of a transfer, on its own account's page. */
  function legWords(tx) {
    const pair = ctx.pairs.get(tx.transfer_id);
    const other = pair && (pair.debit.id === tx.id ? pair.credit : pair.debit);
    const across = other && ctx.accountName(other.account_display_name);
    return {
      name: across ? `${tx.amount_cents < 0 ? "To" : "From"} ${across}` : calmName(tx.description),
      note: across ? "" : "Transfer",
      glyph: "moved",
      amount: tx.amount_display,
      tone: " is-quiet",
    };
  }

  // -------------------------------- Filing --------------------------------

  function chip(tx, fresh) {
    const [first, ...others] = tx.splits;
    const name = first ? ctx.category(first.category_id)?.name || "Removed category" : tx.amount_cents > 0 ? "Money in" : "Sort it";
    const text = others.length ? `${name} +${others.length}` : name;
    return `
      <div class="pick" data-menu>
        <button type="button" class="pick-chip${first ? "" : " is-blank"}${fresh ? " is-fresh" : ""}" data-menu-button aria-haspopup="menu" aria-expanded="false" aria-label="${esc(`Category: ${text}`)}">${esc(text)}${chev}</button>
        <div class="menu" role="menu" aria-label="File it under"></div>
      </div>`;
  }

  function find(id) {
    return rows.find((item) => item.id === id);
  }

  /** The menu's choices, made when it's first opened: a month of rows would
   * otherwise hold a thousand of them. Money in is offered income first. */
  function fillMenu(button) {
    const menu = button.parentElement.querySelector(".menu");
    const tx = find(button.closest("[data-tx]")?.dataset.tx);
    if (!tx || menu.childElementCount) return;
    const on = tx.splits.length === 1 ? String(tx.splits[0].category_id) : "";
    const into = tx.amount_cents > 0;
    const of = (kinds) =>
      ctx.categories
        .filter((c) => kinds.includes(c.kind))
        .sort((a, b) => a.name.localeCompare(b.name))
        .map(
          (c) => `<button type="button" class="menu-item" role="menuitemradio" aria-checked="${String(c.id) === on}" data-file="${c.id}">${icon(categoryIcon(c.name))}${esc(c.name)}${String(c.id) === on ? icon("check", "ic-s tick-mark") : ""}</button>`,
        );
    const groups = into ? [of(["income"]), of(["expense", "savings"])] : [of(["expense"]), of(["savings", "income"])];
    menu.innerHTML =
      groups.filter((group) => group.length).map((group) => group.join("")).join("<hr>") ||
      `<p class="menu-note">No categories yet. <a class="link" href="#/categories">Make the first</a></p>`;
  }

  function shares(tx) {
    return Object.fromEntries(tx.splits.map((part) => [part.category_id, part.percent / 100]));
  }

  async function file(id, categoryId) {
    const tx = find(id);
    if (tx.splits.length === 1 && String(tx.splits[0].category_id) === categoryId) return;
    const before = shares(tx);
    try {
      changed(await api.patchTransaction(id, { categories: { [categoryId]: 1 } }), { fresh: true });
    } catch (err) {
      say(err.detail || "Couldn't file that. Try again.", { kind: "problem" });
      return;
    }
    const undo = async () => {
      try {
        changed(await api.patchTransaction(id, { categories: before }), { fresh: true });
        say("Back the way it was");
      } catch (err) {
        say(err.detail || "Couldn't undo that. Pick its category again.", { kind: "problem" });
      }
    };
    say(`Filed ${calmName(tx.merchant_name || tx.description)} under ${ctx.category(categoryId).name}`, { act: { label: "Undo", run: undo } });
  }

  /** One transaction came back from the engine changed: its row catches up,
   * open or closed as it was. */
  function changed(updated, { fresh = false } = {}) {
    const pair = rows.find((item) => item.kind === "pair" && item.legs.some((leg) => leg.id === updated.id));
    if (pair) {
      Object.assign(pair.legs.find((leg) => leg.id === updated.id), updated);
      return;
    }
    const tx = find(updated.id);
    if (!tx) return;
    Object.assign(tx, updated);
    const old = root.querySelector(`[data-tx="${CSS.escape(updated.id)}"]`);
    if (!old) return; // another month is on screen by now
    const holder = document.createElement("div");
    holder.innerHTML = row(tx, { dated: Boolean(account) || state.sort !== "date", fresh });
    old.querySelector(".pick")?.replaceWith(holder.querySelector(".pick"));
    old.querySelector(".tile").replaceWith(holder.querySelector(".tile"));
    const more = old.querySelector(".tx-more");
    if (more.childElementCount) fillMore(more, tx, ctx);
  }

  function fillRow(el) {
    const more = el.querySelector(".tx-more");
    if (more.childElementCount) return;
    const item = find(el.dataset.tx);
    if (item.kind === "pair") fillPair(more, item, ctx);
    else fillMore(more, item, ctx);
  }
}
