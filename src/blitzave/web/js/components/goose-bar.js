// BlitZave — Goose, in the bottom right corner of every page. Vibecoded
// (AGENTS.md "Two zones"): every word and figure on a card comes from the engine
// (POST /api/goose, see assistant.py). This file lays the cards out and sends
// back what the user chose. It never formats money and never talks to a model.
//
// Small until you want it: a goose you click (or Cmd/Ctrl+K). It runs a bar open
// across the page, with a few questions to start from; the answer comes above it,
// over a dimmed page. Esc or a click outside sends it home. The goose itself, and
// how it moves, is goose.js.

// Versioned import: Goose's calls are newer than the api.js an open tab may
// still hold (LESSONS.md 13).
import * as api from "../api.js?v=goose";
import { calmName, chev, esc, foldId, icon, roll, shortDate } from "../ui.js";
import { hatch } from "./goose.js";

// Questions Goose can plan (assistant.py): a spending summary, and two lists.
const SUGGESTIONS = ["How's my grocery spending?", "What came in last month?", "Anything over $100?"];

const FOCUSABLE = "a[href], button:not([disabled]), input:not([disabled]), [tabindex]:not([tabindex='-1'])";

let goose = null;
let bird = null;
let settings = null;
let available = () => true;

const isMac = /Mac|iPhone|iPad/.test(navigator.platform || "");
const SHORTCUT = isMac ? "⌘K" : "Ctrl K";

const q = (selector) => goose.querySelector(selector);
const body = () => q(".goose-body");
const inner = () => q(".goose-in");

export const isOpen = () => Boolean(goose) && goose.classList.contains("is-open");

/** Builds Goose inside `parent` (the main column) and wires the shortcut.
 * `isAvailable` says whether it may open now (not during setup). */
export function mountGoose(parent, isAvailable = () => true) {
  available = isAvailable;
  const scrim = document.createElement("div");
  scrim.className = "scrim";
  goose = document.createElement("section");
  goose.className = "goose";
  goose.innerHTML = `
    <button type="button" class="goose-idle" aria-label="Ask Goose about your money" aria-keyshortcuts="${isMac ? "Meta+K" : "Control+K"}">
      <span class="goose-tip" aria-hidden="true">Ask Goose about your money<kbd>${SHORTCUT}</kbd></span>
    </button>
    <div class="goose-bar">
      <div class="goose-in" role="dialog" aria-modal="true" aria-label="Goose">
        <div class="goose-layer" hidden>
          <header class="goose-head">
            <h2>Goose</h2>
            <button type="button" class="btn btn-quiet" data-model>Model</button>
            <button type="button" class="round" data-close aria-label="Close">${icon("close")}</button>
          </header>
          <div class="goose-body"></div>
        </div>
        <p class="goose-note" hidden></p>
        <div class="asks">${SUGGESTIONS.map((s, i) => `<button type="button" style="--n: ${i}">${esc(s)}</button>`).join("")}</div>
        <form class="compose">
          <input class="goose-input" name="question" maxlength="500" required autocomplete="off"
                 aria-label="Ask Goose about your money" placeholder="Ask about your money">
          <button type="submit" class="send" aria-label="Send">${icon("send")}</button>
        </form>
      </div>
    </div>
    <div class="bird" aria-hidden="true"></div>`;
  parent.append(scrim, goose);
  bird = hatch(q(".bird"), () => !isOpen() && available());

  const idle = q(".goose-idle");
  idle.addEventListener("pointerdown", bird.honk);
  idle.addEventListener("click", open);
  idle.addEventListener("blur", () => delete idle.dataset.back);
  // The second half of a double click on the goose lands here, and isn't meant for it.
  scrim.addEventListener("click", (event) => event.detail < 2 && close(event));
  q("[data-close]").addEventListener("click", close);
  q("[data-model]").addEventListener("click", openSettings);
  q(".compose").addEventListener("submit", (event) => {
    event.preventDefault();
    ask(q(".goose-input").value.trim());
  });
  q(".goose-input").addEventListener("input", (event) => {
    showReady();
    bird.read(event.target.value.length / 40);
  });
  goose.querySelectorAll(".asks button").forEach((button) =>
    button.addEventListener("click", () => ask(button.textContent)),
  );
  goose.addEventListener("keydown", keepTabInside);
  // The bar is as tall as what's in it, on a spring.
  new ResizeObserver(() => goose.style.setProperty("--gh", `${inner().offsetHeight}px`)).observe(inner());

  document.addEventListener("keydown", (event) => {
    if ((event.metaKey || event.ctrlKey) && !event.altKey && event.key.toLowerCase() === "k") {
      event.preventDefault();
      if (available()) open();
    }
  });
}

function showReady() {
  q(".send").classList.toggle("is-ready", Boolean(q(".goose-input").value.trim()));
}

export async function open() {
  if (!goose) return;
  if (!isOpen()) {
    goose.classList.add("is-open");
    document.querySelector(".scrim").classList.add("is-on");
    bird.run(-1);
    // A model may have been chosen in Settings since this was last open.
    if (!settings?.provider) start();
  }
  q(".goose-input").focus({ preventScroll: true });
}

/** Sends the goose home. `event` is the click that asked for it, if one did. */
export function close(event) {
  if (!isOpen()) return;
  goose.classList.remove("is-open");
  document.querySelector(".scrim").classList.remove("is-on");
  bird.run(1);
  // The focus comes home with it. That's no reason for its label, and after a
  // click no reason for a ring: WebKit draws one if you'd typed before it.
  q(".goose-idle").dataset.back = event?.detail ? "click" : "key";
  q(".goose-idle").focus({ preventScroll: true });
}

/** Tab and Shift+Tab stay among Goose's own controls while it is open. */
function keepTabInside(event) {
  if (event.key !== "Tab" || !isOpen()) return;
  const items = [...inner().querySelectorAll(FOCUSABLE)].filter((el) => el.offsetParent !== null && !el.closest(".fold:not(.is-open)"));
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
    showLayer(`<p class="goose-text">${esc(err.detail)}</p>`);
    return;
  }
  const note = q(".goose-note");
  note.hidden = !(settings.remote && settings.disclosure);
  note.textContent = settings.disclosure || "";
  if (!settings.provider) showSetUp();
}

/** Puts something above the composer; the starter questions step aside. */
function showLayer(html) {
  body().innerHTML = html;
  q(".goose-layer").hidden = false;
  q(".goose-note").hidden = true;
  q(".asks").hidden = true;
}

// ------------------------------- Asking -------------------------------

const dots = `<span class="dots"><i></i><i></i><i></i></span>`;

async function ask(question) {
  if (!question) return;
  q(".goose-input").value = "";
  showReady();
  const send = q(".send");
  send.disabled = true;
  showLayer(`
    <p class="goose-q">${esc(question)}</p>
    <div class="goose-cards" aria-live="polite"><p class="who">${dots}Goose is working out the steps</p></div>`);
  const answer = q(".goose-cards");
  bird.think(true);
  try {
    const { cards } = await api.ask(question);
    answer.replaceChildren(...cards.map((card) => renderCard(card, question)));
    bird.nod(); // the same for every answer: it doesn't know what this one says
  } catch (err) {
    if (err.status === 409) {
      showSetUp(err.detail);
      return;
    }
    answer.innerHTML = `<p class="goose-text goose-card">${esc(err.detail)}</p>`;
  } finally {
    bird.think(false);
    send.disabled = false;
  }
}

function chips(card) {
  const list = (card.chips || []).map((chip, i) => `<span class="chip" style="--n: ${i}">${esc(chip)}</span>`).join("");
  return list
    ? `<p class="who"><svg class="ic ic-ok" viewBox="0 0 24 24" aria-hidden="true"><path class="draw" d="M5 12.5l4.5 4.5L19 7.5"></path></svg>How Goose read it</p>
       <div class="goose-chips">${list}</div>`
    : "";
}

function rows(card, checkable) {
  const items = card.rows
    .map((row, i) => {
      const tag = checkable ? "label" : "div";
      const note = [row.status === "pending" ? "Pending" : "", row.account].filter(Boolean).join(", ");
      return `
        <li><${tag} class="goose-row" style="--n: ${Math.min(i, 12)}">
          ${checkable ? `<input type="checkbox" checked data-row="${i}">` : ""}
          <span class="d">${esc(shortDate(row.purchased_on))}</span>
          <span class="name">${esc(calmName(row.description))}<small>${esc(note)}</small></span>
          <b class="num">${esc(row.amount_display)}</b>
        </${tag}></li>`;
    })
    .join("");
  return items ? `<ul class="goose-rows">${items}</ul>` : "";
}

/** "Each month", folded: the engine's own months. */
function months(card) {
  if (!card.months.length) return "";
  const id = foldId();
  const list = card.months
    .map(
      (m, i) =>
        `<div class="goose-month rise" style="--n: ${i}"><span>${esc(m.label)}</span><b class="num">${esc(m.amount_display)}</b></div>`,
    )
    .join("");
  return `
    <button type="button" class="goose-fold" aria-expanded="false" aria-controls="${id}" data-fold>Each month${chev}</button>
    <div class="fold" id="${id}"><div class="in">${list}</div></div>`;
}

function renderCard(card, question) {
  const el = document.createElement("section");
  el.className = "goose-card goose-answer";

  if (card.type === "summary") {
    el.innerHTML = `
      ${chips(card)}
      <p class="goose-fig">${roll(card.figure)}<span class="per">${esc(card.figure_label)}</span></p>
      <p class="goose-text">${esc(card.text)}</p>
      ${months(card)}`;
    return el;
  }

  if (card.type === "clarify") {
    el.innerHTML = `
      <p class="goose-text">${esc(card.text)}</p>
      <div class="goose-actions">${card.options.map((o) => `<button type="button" class="btn btn-well lit">${esc(o)}</button>`).join("")}</div>`;
    el.querySelectorAll("button").forEach((button, i) =>
      button.addEventListener("click", () => ask(`${question} (${card.options[i]})`)),
    );
    return el;
  }

  if (card.type === "proposal") {
    el.innerHTML = `
      ${chips(card)}
      <p class="goose-text">${esc(card.text)}</p>
      ${rows(card, true)}
      <div class="goose-actions">
        <button type="button" class="btn btn-main lit" data-apply>Apply</button>
        <button type="button" class="btn btn-quiet" data-cancel>Not now</button>
      </div>`;
    wireProposal(el, card);
    return el;
  }

  // "transactions" and "message": words, chips, and any rows.
  el.innerHTML = `${chips(card)}<p class="goose-text">${esc(card.text)}</p>${card.rows ? rows(card, false) : ""}`;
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
  // Not now writes nothing; the preview just closes on the engine's side later.
  el.querySelector("[data-cancel]").addEventListener("click", () => el.remove());

  apply.addEventListener("click", async () => {
    const chosen = boxes.filter((b) => b.checked).map((b) => Number(b.dataset.row));
    apply.disabled = true;
    try {
      const result = await api.applyProposal(card.proposal_id, chosen);
      boxes.forEach((b) => (b.disabled = true));
      actions.innerHTML = `
        <p class="goose-text">${esc(result.text)}</p>
        <button type="button" class="btn btn-soft lit" data-undo>Undo</button>`;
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
      <p class="goose-text">${esc(note || "Goose needs a model first: Ollama on this device, or Claude.")}</p>
      <a class="btn btn-main lit" href="#/settings" data-settings>Choose one in Settings</a>
    </div>
  `);
  body().querySelector("[data-settings]").addEventListener("click", close);
}

function openSettings(event) {
  close(event);
  window.location.hash = "/settings";
}
