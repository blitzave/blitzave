// BlitZave — setup: five short steps around one ring. It's the ring Home
// keeps: small dots until the first sync, then the month fills in, and at the
// end it flies to its place on Home.
//
//   1 welcome (or bring in an export)   2 connect   3 first sync
//   4 meet your accounts                5 updates, then in
//
// Nothing here computes money: balances are *_display strings, and the only
// numbers are the counts of accounts and transactions the sync sent back.
//
// Once it's done: localStorage "bz.onboarded" is "1", and
// window.__bz.refreshShell(path) shows the app.

// Versioned import: a tab left open across an upgrade still holds the old
// api.js, which has no setUpdateCheck or importData (see LESSONS.md 13).
import * as api from "../api.js?v=goals";
import { isCard, jobBody, jobName } from "../components/account-job.js";
import { bankLine, shortName } from "../components/account-name.js";
import { TOKEN_URL } from "../components/reconnect.js";
import { calm, esc, icon, roll, say, setRoll, tile } from "../ui.js";

const STEPS = [1, 2, 3, 4, 5];
const DAYS = 31;

// A tap on an account's type moves it to the next one.
const TYPES = [
  ["asset", "checking"],
  ["asset", "savings"],
  ["asset", "targeted"],
  ["liability", "credit_card"],
  ["liability", "loan"],
];
const typeOf = (account) => (isCard(account) ? account.liability_type : account.asset_type);

const STAR = `<svg class="ob-star" viewBox="0 0 24 24"><defs><linearGradient id="ob-ink" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="var(--from)"></stop><stop offset="1" stop-color="var(--accent)"></stop></linearGradient></defs><path d="M12 3.2c.8 5.2 2.8 7.2 8 8-5.2.8-7.2 2.8-8 8-.8-5.2-2.8-7.2-8-8 5.2-.8 7.2-2.8 8-8z"></path></svg>`;
const LOCK = `<svg class="ob-glyph" viewBox="0 0 24 24"><rect x="5" y="11" width="14" height="9.5" rx="2.6"></rect><path data-shackle d="M8 11V8a4 4 0 0 1 8 0v3"></path></svg>`;
const DONE = `<svg class="ob-glyph is-ok" viewBox="0 0 24 24"><path d="M5 12.5l4.5 4.5L19 7.5"></path></svg>`;

const plural = (n, word) => `${n.toLocaleString("en-US")} ${word}${n === 1 ? "" : "s"}`;

/** The engine's reasons arrive as a bare clause ("could not reach SimpleFIN"). */
function sentence(text) {
  const t = typeof text === "string" ? text.trim() : "";
  if (!t) return "";
  const capped = t[0].toUpperCase() + t.slice(1);
  return /[.!?…]$/.test(capped) ? capped : `${capped}.`;
}

export function render(root) {
  const ticks = Array.from({ length: DAYS }, (_, i) => `<i class="tick is-ahead" style="--a: ${((i / DAYS) * 360).toFixed(2)}deg; --h: 0; --p: ${Math.round((i / (DAYS - 1)) * 100)}%; --k-i: ${i}"></i>`).join("");
  const page = (n, inner) => `<section class="ob-page ob-${n}" data-page="${n}" aria-labelledby="ob-h${n}" inert>${inner}</section>`;
  const title = (n, text) => `<h1 id="ob-h${n}" tabindex="-1">${text}</h1>`;
  const next = (text = "Continue") => `<button type="button" class="btn btn-main lit ob-cta" data-next>${text}</button>`;

  root.innerHTML = `
    <div class="ob at-1">
      <header class="ob-top">
        <button type="button" class="back is-out" data-back>${icon("left")}Back</button>
        <div class="ob-dots" role="img" aria-label="Step 1 of 5">${STEPS.map(() => "<i></i>").join("")}</div>
        <button type="button" class="ob-skip" data-skip></button>
      </header>
      <div class="ob-stage">
        <div class="ring ob-ring" aria-hidden="true">${ticks}
          <div class="disc">
            <span class="ob-face" data-face="star">${STAR}</span>
            <span class="ob-face" data-face="lock">${LOCK}</span>
            <span class="ob-face" data-face="busy"><i class="ob-spin"></i></span>
            <span class="ob-face ob-count" data-face="count">${roll("0")}<small>transactions</small></span>
            <span class="ob-face" data-face="check">${DONE}</span>
          </div>
        </div>
        ${page(1, `${title(1, "BlitZave")}
          <p class="ob-lead">Clarity over money, through confidence, not data overload.</p>${next("Get started")}
          <p class="ob-small" data-import-line aria-live="polite">Moving from another device? <button type="button" class="link" data-import>Bring in your export</button></p>
          <input type="file" accept="application/json,.json" data-import-file hidden>`)}
        ${page(2, `${title(2, "Connect your bank")}
          <p class="ob-lead" data-lead>SimpleFIN lets BlitZave read your balances and transactions. It can never move money.</p>
          <form class="ob-form" novalidate>
            <a class="btn btn-well lit ob-get" href="${TOKEN_URL}" target="_blank" rel="noopener noreferrer">Get a setup token from SimpleFIN${icon("out", "ic-s")}</a>
            <p class="ob-how">Sign in or create an account, add your banks, then copy the setup token.</p>
            <div class="ob-token"><label for="setup-token">Setup token</label><textarea id="setup-token" rows="2" placeholder="Paste the token from SimpleFIN" spellcheck="false" autocomplete="off"></textarea>
              <button type="button" class="ob-paste" data-paste>Paste</button></div>
            <p class="ob-error" role="alert"></p>
            <button type="submit" class="btn btn-main lit ob-cta"><span class="ob-cta-text">Connect</span><i class="ob-spin" aria-hidden="true"></i></button>
          </form>
          <p class="ob-small" data-foot>The token stays in this device's keychain. Nothing leaves but the sync itself.</p>`)}
        ${page(3, `${title(3, "Bringing in your accounts")}<p class="ob-lead" data-lead aria-live="polite"></p>${next()}`)}
        ${page(4, `${title(4, "Meet your accounts")}<p class="ob-lead" data-lead></p><div class="card ob-list" data-list></div>${next()}`)}
        ${page(5, `${title(5, "You're set")}
          <p class="ob-lead">Sync whenever you want the latest. Everything stays on this device.</p>
          <div class="card ob-ask" data-updates hidden><strong>Check for updates?</strong>
            <p>Once a day, BlitZave can ask GitHub if there's a newer version. It sends nothing about you or your money.</p>
            <div class="fold is-open" data-choices><div class="in"><div class="ob-two"><button type="button" class="btn btn-well lit" data-check="yes">Yes, check</button><button type="button" class="btn btn-well lit" data-check="no">No thanks</button></div></div></div></div>
          <p class="ob-small" data-app-updates hidden>BlitZave keeps itself up to date: once a day it asks GitHub for a newer version, and sends nothing about you. Settings can turn that off.</p>
          <button type="button" class="btn btn-main lit ob-cta" data-enter>Take me in</button>
          <button type="button" class="btn btn-quiet ob-goal" data-goal>Set my first goal</button>`)}
      </div>
    </div>`;

  const ob = root.querySelector(".ob");
  const $ = (selector) => ob.querySelector(selector);
  const at = (n, selector) => $(`[data-page="${n}"] ${selector}`);
  const alive = () => ob.isConnected;
  let step = 1;
  let synced = false;
  let syncing = false;

  const face = (name) => ob.querySelectorAll("[data-face]").forEach((el) => el.classList.toggle("is-on", el.dataset.face === name));

  function go(n, { focus = true } = {}) {
    step = n;
    ob.className = `ob at-${n}${synced ? " is-filled" : ""}`;
    ob.querySelectorAll("[data-page]").forEach((el) => {
      const own = Number(el.dataset.page);
      el.classList.toggle("is-now", own === n);
      el.classList.toggle("is-before", own < n);
      el.inert = own !== n;
    });
    const dots = $(".ob-dots");
    dots.setAttribute("aria-label", `Step ${n} of ${STEPS.length}`);
    [...dots.children].forEach((dot, i) => (dot.className = i + 1 === n ? "is-on" : i + 1 < n ? "is-done" : ""));
    $("[data-back]").classList.toggle("is-out", n === 1 || n === 3);
    // Came here from Demo and changed their mind: the way back is the way they came.
    const skip = $("[data-skip]");
    const fromDemo = n === 1 && window.__bz.demo;
    skip.textContent = n === 1 ? "Back to Demo" : "Skip for now";
    skip.classList.toggle("is-out", n === 5 || (n === 1 && !fromDemo));
    face({ 1: "star", 2: "lock", 3: synced ? "count" : "busy", 4: "check", 5: "star" }[n]);
    if (focus) $(`#ob-h${n}`).focus({ preventScroll: true });
    if (n === 2) checkConnection();
    if (n === 3 && !synced) sync();
    if (n === 4) showAccounts();
    if (n === 5) askUpdates();
  }

  ob.addEventListener("click", (event) => {
    const hit = (selector) => event.target.closest(selector);
    if (hit("[data-next]")) go(step === 3 && !synced ? 3 : step + 1);
    else if (hit("[data-back]")) go(step === 4 ? 2 : step - 1);
    else if (hit("[data-skip]")) step === 1 ? window.__bz.refreshShell() : enter();
    else if (hit("[data-enter]")) enter();
    else if (hit("[data-goal]")) enter("/savings?new=goal");
    else if (hit("[data-import]")) $("[data-import-file]").click();
    else if (hit("[data-paste]")) paste();
    else if (hit("[data-type]")) turnType(hit("[data-type]"));
    else if (hit("[data-check]")) answerUpdates(hit("[data-check]").dataset.check === "yes");
  });

  // --------------------------------- 1 ---------------------------------
  // A file saved by "Export your data" goes into this fresh install, all of
  // it or none of it. The bank still needs connecting afterwards.

  $("[data-import-file]").addEventListener("change", async (event) => {
    const input = event.target;
    const file = input.files?.[0];
    if (!file) return;
    const line = $("[data-import-line]");
    const again = ` <button type="button" class="link" data-import>Choose another file</button>`;
    line.textContent = "Bringing it in";
    let saved;
    try {
      saved = JSON.parse(await file.text());
    } catch {
      line.innerHTML = `That file isn't a BlitZave export. It should be the .json file Export saved.${again}`;
      input.value = "";
      return;
    }
    try {
      await api.importData(saved);
      window.__bz.leftDemo(); // the export went to the real folder, not the demo's
      line.textContent = "Everything's in. Next, connect your bank so new transactions keep arriving.";
      setTimeout(() => alive() && step === 1 && go(2), 1700);
    } catch (err) {
      line.innerHTML = `${esc(sentence(err?.detail) || "That didn't go in. Nothing was changed.")}${again}`;
    } finally {
      input.value = "";
    }
  });

  // --------------------------------- 2 ---------------------------------

  /** Asked fresh each time, never assumed. If the engine can't say, they try
   * the form rather than wait on a check that can't answer. */
  async function checkConnection() {
    const status = await api.connectStatus().catch(() => null);
    if (!alive() || !status?.connected || status.demo) return;
    at(2, "[data-lead]").textContent = "Already connected. Your bank link is ready to go.";
    at(2, "[data-foot]").hidden = true;
    $(".ob-form").innerHTML = `<button type="button" class="btn btn-main lit ob-cta" data-next>Continue</button>`;
    face("check");
  }

  const token = $("#setup-token");
  function wrong(text) {
    const error = $(".ob-error");
    error.textContent = text;
    error.classList.toggle("is-on", Boolean(text));
    const box = $(".ob-token");
    box.classList.remove("is-wrong");
    if (!text) return;
    void box.offsetWidth; // the shake plays again for a second mistake
    box.classList.add("is-wrong");
  }

  function pasted() {
    const button = $("[data-paste]");
    button.textContent = token.value.trim() ? "Pasted" : "Paste";
    button.classList.toggle("is-ok", Boolean(token.value.trim()));
    wrong("");
  }

  token.addEventListener("input", pasted);
  async function paste() {
    try {
      token.value = (await navigator.clipboard.readText()).trim();
      pasted();
    } catch {
      token.focus(); // no leave to read the clipboard: their own paste works
      say("Paste it here with the keyboard", { kind: "info" });
    }
  }

  $(".ob-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = event.target.querySelector('[type="submit"]');
    if (button.classList.contains("is-busy")) return;
    const typed = token.value.trim();
    if (!typed) {
      wrong("Paste your setup token to continue.");
      token.focus({ preventScroll: true });
      return;
    }
    const busy = (on) => {
      button.classList.toggle("is-busy", on);
      button.setAttribute("aria-busy", String(on));
      $("[data-shackle]").classList.toggle("is-up", on);
    };
    wrong("");
    busy(true);
    try {
      await api.connect(typed);
      token.value = ""; // it's in the keychain now
      window.__bz.leftDemo(); // the engine left the demo, if it was in one
      if (alive()) go(3);
    } catch (err) {
      wrong(sentence(err.detail) || "Couldn't connect. Check the token and try again.");
    } finally {
      busy(false);
    }
  });

  // --------------------------------- 3 ---------------------------------

  async function sync() {
    if (syncing) return;
    syncing = true;
    const [heading, lead, button] = [$("#ob-h3"), at(3, "[data-lead]"), at(3, ".ob-cta")];
    heading.textContent = "Bringing in your accounts";
    lead.textContent = "This runs on this device. The first time can take a minute.";
    button.textContent = "Continue";
    button.disabled = true;
    button.classList.add("is-out");
    face("busy");
    try {
      const result = await api.sync();
      if (!alive()) return;
      window.__bz.lastSyncedAt = result.last_synced_at;
      synced = true;
      await fillRing();
      heading.textContent = "Everything's in";
      lead.textContent = `${plural(result.accounts || 0, "account")}, ${plural(result.transactions || 0, "transaction")}.`;
      if (step === 3) {
        face("count");
        requestAnimationFrame(() => setRoll($(".ob-count .roll"), (result.transactions || 0).toLocaleString("en-US")));
      }
      ob.classList.add("is-filled");
    } catch (err) {
      if (!alive()) return;
      heading.textContent = "That didn't go through";
      lead.textContent = `${sentence(err.detail) || "The sync didn't finish."} No rush. Try again when you're ready.`;
      button.textContent = "Try again";
      face("lock");
    } finally {
      syncing = false;
      button.disabled = false;
      button.classList.remove("is-out");
    }
  }

  /** The month so far, as Home draws it: one bar after another. */
  async function fillRing() {
    const home = await api.home().catch(() => null);
    if (!home || !alive()) return;
    ob.querySelectorAll(".tick").forEach((tick, i) => {
      const day = home.daily_spending[i];
      if (!day) return;
      tick.style.setProperty("--h", day.height);
      tick.className = `tick${i + 1 === home.day ? " is-today" : ""}`;
    });
  }

  // --------------------------------- 4 ---------------------------------

  let accounts = [];
  const saving = new Map(); // account id → a type that's still being tapped

  async function showAccounts() {
    const [lead, list] = [at(4, "[data-lead]"), at(4, "[data-list]")];
    try {
      accounts = await api.listAccounts();
    } catch (err) {
      lead.textContent = `${sentence(err.detail) || "Couldn't load your accounts just now."} They'll be on the Accounts page.`;
      list.hidden = true;
      return;
    }
    list.hidden = !accounts.length;
    lead.textContent = accounts.length ? "We guessed each one's type. Tap a type to change it." : "Nothing synced yet. Accounts show up once a sync brings them in.";
    list.innerHTML = accounts
      .map(
        (a, i) => `
        <div class="ob-row" style="--n: ${i}" data-id="${esc(a.id)}">${tile(isCard(a) ? "card" : "bank")}
          <span class="ob-name">${esc(shortName(a))}<small>${esc(bankLine(a))}</small></span>
          <span class="ob-end"><b class="num">${esc(a.balance_display)}</b>${typeButton(a)}</span></div>`,
      )
      .join("");
  }

  function typeButton(a, fresh = "") {
    return `<button type="button" class="ob-type${fresh}" data-type aria-label="${esc(`${shortName(a)} is ${jobName(a)}. Change it`)}">${esc(jobName(a))}</button>`;
  }

  function turnType(button) {
    const row = button.closest("[data-id]");
    const account = accounts.find((a) => a.id === row.dataset.id);
    const was = { ...account };
    const [type, job] = TYPES[(TYPES.findIndex(([, value]) => value === typeOf(account)) + 1) % TYPES.length];
    Object.assign(account, { account_type: type, asset_type: null, liability_type: null }, jobBody(type, job));
    const redraw = () => {
      row.querySelector(".tile").outerHTML = tile(isCard(account) ? "card" : "bank");
      row.querySelector("[data-type]").outerHTML = typeButton(account, " is-fresh");
      row.querySelector("[data-type]").focus({ preventScroll: true });
    };
    redraw();
    // Saved once the taps stop, so passing through a type doesn't set it.
    const late = saving.get(account.id);
    clearTimeout(late?.timer);
    const before = late?.was || was;
    const now = async () => {
      saving.delete(account.id);
      if (typeOf(before) === job) return;
      try {
        await api.patchAccount(account.id, jobBody(type, job));
      } catch (err) {
        Object.assign(account, before);
        if (row.isConnected) redraw();
        say(sentence(err.detail) || "Couldn't save that. You can change it on the Accounts page.", { kind: "problem" });
      }
    };
    saving.set(account.id, { was: before, now, timer: setTimeout(now, 600) });
  }

  // --------------------------------- 5 ---------------------------------
  // Neither answer is chosen for them. Skipping it, or setup, leaves checks
  // off. The app keeps itself up to date: it says so here, and looks only after that.

  async function askUpdates() {
    const status = await api.updateStatus().catch(() => null);
    if (alive()) $("[data-updates]").hidden = !status || status.handled_by_app || status.enabled !== null;
    if (!status?.handled_by_app) return;
    const app = await api.appUpdates().catch(() => null);
    if (!alive() || !app?.works || !app.automatic) return;
    $("[data-app-updates]").hidden = false;
    if (!app.told) api.appUpdates("told").catch(() => {});
  }

  async function answerUpdates(yes) {
    const card = $("[data-updates]");
    card.querySelectorAll("button").forEach((b) => (b.disabled = true));
    let text = yes ? "Got it. BlitZave will check once a day." : "Got it. You can turn this on later in Settings.";
    try {
      await api.setUpdateCheck(yes);
    } catch (err) {
      text = `${sentence(err.detail) || "Couldn't save that just now."} You can choose later in Settings.`;
    }
    if (!alive()) return;
    card.querySelector("p").textContent = text;
    $("[data-choices]").classList.remove("is-open");
  }

  // --------------------------------- In ---------------------------------

  function enter(path) {
    saving.forEach((late) => {
      clearTimeout(late.timer);
      late.now();
    });
    localStorage.setItem("bz.onboarded", "1");
    const land = path || calm() ? null : liftRing($(".ob-ring"));
    window.__bz.refreshShell(path);
    land?.();
  }

  go(1, { focus: false });
}

/** The ring flies to where Home keeps it. Returns what to call once Home is on
 * its way: the copy waits for Home's own ring, meets it, and hands over. */
function liftRing(ring) {
  const from = ring.getBoundingClientRect();
  const copy = ring.cloneNode(true);
  const holder = document.createElement("div");
  holder.className = "ob-flight";
  copy.style.cssText = `--ring: ${from.width}px; left: ${from.left}px; top: ${from.top}px; margin: 0; translate: 0; scale: 1;`;
  holder.append(copy);
  return () => {
    document.body.append(holder);
    const started = performance.now();
    const look = () => {
      const home = document.querySelector(".home .ring:not(.is-waiting)");
      if (!home && performance.now() - started < 1200) return requestAnimationFrame(look);
      if (!home) return holder.remove();
      const to = home.getBoundingClientRect();
      const easing = getComputedStyle(document.documentElement).getPropertyValue("--smooth").trim();
      home.animate([{ opacity: 0 }, { opacity: 0, offset: 0.65 }, { opacity: 1 }], { duration: 680 });
      copy.animate(
        [{ translate: "0px 0px", scale: 1 }, { translate: `${to.left + to.width / 2 - from.left - from.width / 2}px ${to.top + to.height / 2 - from.top - from.height / 2}px`, scale: to.width / from.width }],
        { duration: 680, easing, fill: "forwards" },
      );
      return copy.animate([{ opacity: 1 }, { opacity: 1, offset: 0.62 }, { opacity: 0 }], { duration: 760, fill: "forwards" }).finished.then(() => holder.remove(), () => holder.remove());
    };
    look();
  };
}
