// BlitZave — Goose, a floating bar at the bottom of every page. Vibecoded
// (AGENTS.md "Two zones"): every word and figure on a card comes from the engine
// (POST /api/goose, see assistant.py). This file lays the cards out and sends
// back what the user chose. It never formats money and never talks to a model.
//
// Closed, it is a pill. Click it, or press Cmd/Ctrl+K, and it opens into an
// input bar with a few questions to start from. An answer appears in a card
// layered above the bar, over a dim scrim. Esc or a click outside closes it.

// Versioned import: Goose's calls are newer than the api.js an open tab may
// still hold (LESSONS.md 13).
import * as api from "../api.js?v=goose";

const ICON_CHAT = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7.9 20A9 9 0 1 0 4 16.1L2 22Z" /></svg>`;
const ICON_SEND = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 19V5M5 12l7-7 7 7" /></svg>`;
const ICON_CLOSE = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>`;

// Questions Goose can plan (assistant.py): a spending summary, and two lists.
const SUGGESTIONS = ["How's my grocery spending?", "What came in last month?", "Anything over $100?"];

const FOCUSABLE = "a[href], button:not([disabled]), input:not([disabled]), summary, [tabindex]:not([tabindex='-1'])";

let dock = null;
let settings = null;
let available = () => true;

function esc(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function shortDate(iso) {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

const isMac = /Mac|iPhone|iPad/.test(navigator.platform || "");
const SHORTCUT = isMac ? "⌘K" : "Ctrl K";

const q = (selector) => dock.querySelector(selector);
const layer = () => q(".goose-layer");
const body = () => q(".goose-body");
const isOpen = () => !q(".goose-panel").hidden;

/** Builds the pill and the panel inside `parent` (the main column) and wires
 * the shortcut. `isAvailable` says whether Goose may open now (not during setup). */
export function mountGoose(parent, isAvailable = () => true) {
  available = isAvailable;
  dock = document.createElement("div");
  dock.className = "goose-dock";
  dock.innerHTML = `
    <button class="goose-pill" type="button" aria-label="Ask Goose about your money" aria-keyshortcuts="${isMac ? "Meta+K" : "Control+K"}">
      ${ICON_CHAT}<span>Ask Goose about your money</span><kbd aria-hidden="true">${SHORTCUT}</kbd>
    </button>
    <div class="goose-scrim" hidden></div>
    <div class="goose-panel" role="dialog" aria-modal="true" aria-label="Goose" hidden>
      <div class="goose-above">
        <section class="goose-layer" hidden>
          <header class="goose-head">
            ${ICON_CHAT}
            <h2>Goose</h2>
            <button class="btn btn-quiet" type="button" data-model>Model</button>
            <button class="btn btn-quiet goose-close" type="button" aria-label="Close">${ICON_CLOSE}</button>
          </header>
          <div class="goose-body"></div>
        </section>
        <p class="goose-note" hidden></p>
        <div class="goose-suggestions">
          ${SUGGESTIONS.map((s) => `<button class="goose-suggestion" type="button">${esc(s)}</button>`).join("")}
        </div>
      </div>
      <form class="goose-bar">
        ${ICON_CHAT}
        <input class="goose-input" name="question" maxlength="500" required autocomplete="off"
               aria-label="Ask Goose about your money" placeholder="Ask about your money…" />
        <button class="goose-send" type="submit" aria-label="Send">${ICON_SEND}</button>
      </form>
      <p class="goose-hint">Click anywhere outside, or press Esc, to close</p>
    </div>
  `;
  parent.append(dock);

  q(".goose-pill").addEventListener("click", open);
  q(".goose-scrim").addEventListener("click", close);
  q(".goose-close").addEventListener("click", close);
  q("[data-model]").addEventListener("click", openSettings);
  q(".goose-bar").addEventListener("submit", (event) => {
    event.preventDefault();
    ask(q(".goose-input").value.trim());
  });
  dock.querySelectorAll(".goose-suggestion").forEach((button) =>
    button.addEventListener("click", () => ask(button.textContent)),
  );
  // The panel is a modal: a click on the bare dock (the gaps) closes too.
  q(".goose-panel").addEventListener("click", (event) => {
    if (event.target === event.currentTarget || event.target === q(".goose-above")) close();
  });
  dock.addEventListener("keydown", keepTabInside);

  document.addEventListener("keydown", (event) => {
    if ((event.metaKey || event.ctrlKey) && !event.altKey && event.key.toLowerCase() === "k") {
      event.preventDefault();
      if (available()) open();
    } else if (event.key === "Escape" && isOpen()) {
      event.preventDefault();
      close();
    }
  });
}

export async function open() {
  if (!dock || isOpen()) {
    q(".goose-input")?.focus();
    return;
  }
  q(".goose-pill").hidden = true;
  q(".goose-scrim").hidden = false;
  q(".goose-panel").hidden = false;
  q(".goose-input").focus();
  // A model may have been chosen in Settings since this was last open.
  if (!settings?.provider) await start();
  q(".goose-input").focus();
}

export function close() {
  if (!dock || !isOpen()) return;
  q(".goose-panel").hidden = true;
  q(".goose-scrim").hidden = true;
  q(".goose-pill").hidden = false;
  q(".goose-pill").focus();
}

/** Tab and Shift+Tab stay among the panel's own controls while it is open. */
function keepTabInside(event) {
  if (event.key !== "Tab" || !isOpen()) return;
  const items = [...q(".goose-panel").querySelectorAll(FOCUSABLE)].filter((el) => el.offsetParent !== null);
  if (!items.length) return;
  // Moved by hand, not left to the browser: Safari skips buttons when Tab
  // moves on, which would let focus slip out past the input.
  const at = items.indexOf(document.activeElement);
  const step = event.shiftKey ? -1 : 1;
  const next = at === -1 ? (event.shiftKey ? items.length - 1 : 0) : (at + step + items.length) % items.length;
  event.preventDefault();
  items[next].focus();
}

async function start() {
  try {
    settings = await api.gooseSettings();
  } catch (err) {
    showLayer(`<p class="goose-quiet">${esc(err.detail)}</p>`);
    return;
  }
  const note = q(".goose-note");
  note.hidden = !(settings.remote && settings.disclosure);
  note.textContent = settings.disclosure || "";
  if (!settings.provider) showSetUp();
}

/** Puts something in the layer and shows it; the starter questions step aside. */
function showLayer(html) {
  body().innerHTML = html;
  layer().hidden = false;
  q(".goose-suggestions").hidden = true;
}

// ------------------------------- Asking -------------------------------

async function ask(question) {
  if (!question) return;
  q(".goose-input").value = question;
  const send = q(".goose-send");
  send.disabled = true;
  showLayer(`
    <p class="goose-question">${esc(question)}</p>
    <div class="goose-answer" aria-live="polite"><p class="goose-quiet">Working it out…</p></div>
  `);
  const answer = q(".goose-answer");
  try {
    const { cards } = await api.ask(question);
    answer.replaceChildren(...cards.map((card) => renderCard(card, question)));
  } catch (err) {
    if (err.status === 409) {
      showSetUp(err.detail);
      return;
    }
    answer.innerHTML = `<section class="card goose-card"><p class="goose-text">${esc(err.detail)}</p></section>`;
  } finally {
    send.disabled = false;
  }
}

function chips(card) {
  const list = (card.chips || []).map((chip) => `<span class="chip">${esc(chip)}</span>`).join("");
  return list ? `<div class="goose-chips">${list}</div>` : "";
}

function rows(card, checkable) {
  const items = card.rows
    .map(
      (row, i) => `
        <li><label class="goose-row">
          ${checkable ? `<input type="checkbox" checked data-row="${i}" />` : ""}
          <span class="goose-row-date">${esc(shortDate(row.purchased_on))}</span>
          <span class="goose-row-what">
            <span class="goose-row-desc">${esc(row.description)}</span>
            <span class="goose-row-account">${esc(row.account)}</span>
          </span>
          ${row.status === "pending" ? '<span class="goose-row-pending">Pending</span>' : ""}
          <span class="goose-row-amount u-tabular">${esc(row.amount_display)}</span>
        </label></li>`,
    )
    .join("");
  return items ? `<ul class="goose-rows">${items}</ul>` : "";
}

function renderCard(card, question) {
  const el = document.createElement("section");
  el.className = "card goose-card";

  if (card.type === "summary") {
    const months = card.months
      .map((m) => `<li><span>${esc(m.label)}</span><span class="u-tabular">${esc(m.amount_display)}</span></li>`)
      .join("");
    el.innerHTML = `
      <p class="goose-sentence">${esc(card.text)}</p>
      <p class="goose-figure"><strong class="u-tabular">${esc(card.figure)}</strong><span>${esc(card.figure_label)}</span></p>
      ${chips(card)}
      ${months ? `<details class="goose-months"><summary>Each month</summary><ul>${months}</ul></details>` : ""}
    `;
    return el;
  }

  if (card.type === "clarify") {
    el.innerHTML = `
      <p class="goose-text">${esc(card.text)}</p>
      <div class="goose-actions">${card.options
        .map((o) => `<button class="btn btn-ghost" type="button">${esc(o)}</button>`)
        .join("")}</div>
    `;
    el.querySelectorAll("button").forEach((button, i) =>
      button.addEventListener("click", () => ask(`${question} (${card.options[i]})`)),
    );
    return el;
  }

  if (card.type === "proposal") {
    el.innerHTML = `
      <p class="goose-text">${esc(card.text)}</p>
      ${chips(card)}
      ${rows(card, true)}
      <div class="goose-actions">
        <button class="btn btn-primary" type="button" data-apply>Apply</button>
        <button class="btn btn-ghost" type="button" data-cancel>Cancel</button>
      </div>
    `;
    wireProposal(el, card);
    return el;
  }

  // "transactions" and "message": words, chips, and any rows.
  el.innerHTML = `<p class="goose-text">${esc(card.text)}</p>${chips(card)}${card.rows ? rows(card, false) : ""}`;
  return el;
}

function wireProposal(el, card) {
  const actions = el.querySelector(".goose-actions");
  const apply = el.querySelector("[data-apply]");
  const boxes = [...el.querySelectorAll("[data-row]")];
  boxes.forEach((box) =>
    box.addEventListener("change", () => {
      apply.disabled = !boxes.some((b) => b.checked);
    }),
  );
  // Cancel writes nothing; the preview just closes on the engine's side later.
  el.querySelector("[data-cancel]").addEventListener("click", () => el.remove());

  apply.addEventListener("click", async () => {
    const chosen = boxes.filter((b) => b.checked).map((b) => Number(b.dataset.row));
    apply.disabled = true;
    try {
      const result = await api.applyProposal(card.proposal_id, chosen);
      boxes.forEach((b) => (b.disabled = true));
      actions.innerHTML = `
        <p class="goose-text">${esc(result.text)}</p>
        <button class="btn btn-ghost" type="button" data-undo>Undo</button>
      `;
      actions.querySelector("[data-undo]").addEventListener("click", async (event) => {
        event.target.disabled = true;
        try {
          actions.innerHTML = `<p class="goose-text">${esc((await api.undoProposal(card.proposal_id)).text)}</p>`;
        } catch (err) {
          actions.innerHTML = `<p class="goose-text">${esc(err.detail)}</p>`;
        }
      });
    } catch (err) {
      actions.innerHTML = `<p class="goose-text">${esc(err.detail)}</p>`;
    }
  });
}

// ------------------------------ The model ------------------------------
// Chosen in Settings (#/settings), the one place for it: Goose needs a model
// before its first question, and asking without one lands here too.

function showSetUp(note = "") {
  showLayer(`
    <div class="goose-setup">
      <p class="goose-quiet">${esc(note || "Goose needs a model first: Ollama on this device, or Claude.")}</p>
      <a class="btn btn-primary" href="#/settings" data-settings>Choose one in Settings</a>
    </div>
  `);
  body().querySelector("[data-settings]").addEventListener("click", close);
}

function openSettings() {
  close();
  window.location.hash = "/settings";
}
