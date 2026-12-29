// BlitZave — the frame around every page.
//
// Builds the sidebar, the head with Sync and the phone's tab bar, decides
// whether to show onboarding or the real app, and hands the content element to
// the router. Page modules never see any of this: they get the element the
// router renders them into, and the shared parts in ui.js.

import * as api from "./api.js?v=reconnect";
import { FEEDBACK_URL, GUIDE_URL } from "./links.js";
import { startRouter, navigate } from "./router.js";
import { mountGoose, close as closeGoose, isOpen as gooseIsOpen } from "./components/goose-bar.js";
import { openReconnect } from "./components/reconnect.js";
import { calm, closeMenus, esc, escapeMenu, hush, icon, say, wireUi } from "./ui.js";
import { closeSheet, sheetIsOpen, sheetMarkup, wireSheet } from "./sheet.js";

// The how-to guide lives on the public site, not in the app: a link goes
// online only when it's clicked, in a new tab, and is never framed in here.
const GUIDE_URL = "https://blitzave.github.io/blitzave/guide/";
const RELEASES_URL = "https://github.com/blitzave/blitzave/releases";

// Kept in this browser: "folded", or absent when the sidebar is open.
const SIDEBAR_KEY = "bz.sidebar";

const NAV = [
  { label: "Home", path: "/home", icon: "home" },
  { label: "Savings", path: "/savings", icon: "goal" },
  { label: "Accounts", path: "/accounts", icon: "bank" },
  { label: "Transactions", path: "/transactions", icon: "receipt" },
  { label: "Categories", path: "/categories", icon: "grid" },
  { label: "Recurring", path: "/recurring", icon: "repeat" },
];
const TABS = NAV.slice(0, 5); // the phone's bar holds five; Recurring is in its menu

const STAR =
  "M9.94 15.5A2 2 0 0 0 8.5 14.06l-6.14-1.58a.5.5 0 0 1 0-.96L8.5 9.94A2 2 0 0 0 9.94 8.5l1.58-6.14a.5.5 0 0 1 .96 0l1.58 6.14a2 2 0 0 0 1.44 1.44l6.14 1.58a.5.5 0 0 1 0 .96l-6.14 1.58a2 2 0 0 0-1.44 1.44l-1.58 6.14a.5.5 0 0 1-.96 0z";

const $ = (id) => document.getElementById(id);
const root = document.body;

let updateStatus = null;

// ------------------------------- Markup -------------------------------

/** "This device": the menu at the sidebar's foot, and in the head on a phone,
 * where it also holds the page the tab bar has no room for. */
function deviceMenu({ phone = false } = {}) {
  return `
    <div class="menu" role="menu" aria-label="This device">
      ${phone ? `<a class="menu-item" role="menuitem" href="#/recurring">${icon("repeat")}Recurring charges</a>` : ""}
      <a class="menu-item" role="menuitem" href="#/settings">${icon("sliders")}Settings</a>
      <button type="button" class="menu-item" role="menuitemcheckbox" aria-checked="false" data-dark>${icon("moon")}Dark appearance${icon("check", "ic-s tick-mark")}</button>
      <a class="menu-item" role="menuitem" href="${api.exportUrl()}" download>${icon("export")}Export your data</a>
      <a class="menu-item" role="menuitem" href="${GUIDE_URL}" target="_blank" rel="noopener noreferrer">${icon("book")}Guide</a>
      <a class="menu-item" role="menuitem" href="${FEEDBACK_URL}" target="_blank" rel="noopener noreferrer">${icon("mail")}Send feedback</a>
      <a class="menu-item" role="menuitem" href="#/settings" data-update-item hidden>${icon("sync")}Check for updates<span class="end" data-version></span></a>
      <hr>
      <p class="menu-note">Runs on this device. Bank access is read-only.</p>
      <p class="menu-note" data-version-note hidden></p>
    </div>`;
}

function shellMarkup() {
  const link = (item) =>
    `<a class="nav-item" data-place="${item.path}" href="#${item.path}">${icon(item.icon)}<span class="label">${item.label}</span></a>`;
  return `
    <div class="shell">
      <aside class="side" aria-label="BlitZave">
        <a class="brand" href="#/home" aria-label="BlitZave, back to today" title="Back to today">
          <span class="brand-mark"><svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="${STAR}"></path></svg></span>
          <span class="brand-name label">BlitZave</span>
        </a>
        <nav class="nav" aria-label="Main"><span class="nav-pill" id="nav-pill"></span>${NAV.map(link).join("")}</nav>
        <div class="side-foot">
          <button type="button" class="nav-item" id="fold-side">${icon("collapse")}<span class="label">Collapse</span></button>
          <div data-menu>
            <button type="button" class="me" data-menu-button aria-haspopup="menu" aria-expanded="false">
              <span class="me-av">${icon("device")}</span>
              <span class="label"><span class="me-name">This device</span><span class="me-sub" id="me-sub"></span></span>
              <svg class="chev label" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 15l6-6 6 6"></path></svg>
            </button>
            ${deviceMenu()}
          </div>
        </div>
      </aside>

      <main class="main" id="main">
        <div class="bar" aria-hidden="true"><span id="bar-title"></span></div>
        <div class="scroll" id="scroller" tabindex="-1">
          <div class="wrap">
            <header class="head" id="head">
              <a class="back" id="head-back" hidden></a>
              <h1 id="page-title"></h1>
              <div class="head-end">
                <span class="sync-hint" id="sync-hint"></span>
                <button type="button" class="round sync" id="sync-btn" aria-label="Sync now">${icon("sync")}</button>
                <div class="top-me" data-menu>
                  <button type="button" class="round" data-menu-button aria-label="This device" aria-haspopup="menu" aria-expanded="false"><span class="me-av">${icon("device")}</span></button>
                  ${deviceMenu({ phone: true })}
                </div>
              </div>
            </header>
            <div class="note-strip" id="demo-note" role="status" hidden><p data-demo-text></p></div>
            <div class="note-strip" id="update-note" role="status" hidden>
              <p>BlitZave <span data-update-version></span> is ready.
                <span data-update-notes-line hidden><a class="link" data-update-notes href="#" target="_blank" rel="noopener noreferrer">See what's new</a>.</span>
                Stop it, run <code>uv tool upgrade blitzave</code>, and start it again.</p>
              <button type="button" class="round" data-update-dismiss aria-label="Dismiss">${icon("close")}</button>
            </div>
            <div class="note-strip" id="app-update-note" role="status" hidden><p></p>
              <button type="button" class="round" aria-label="Dismiss">${icon("close")}</button></div>
            <div id="app-content"></div>
          </div>
        </div>
        <nav class="tabs" id="tabs" aria-label="Main"><div class="tabs-in" id="tabs-in">
          <span class="tabs-pill" id="tabs-pill"></span>
          ${TABS.map((item) => `<a class="tab" data-place="${item.path}" href="#${item.path}">${icon(item.icon)}<span>${item.label}</span></a>`).join("")}
        </div></nav>
      </main>
    </div>
    ${sheetMarkup()}
    <div class="pill-spot"><div class="pill" id="pill" role="status"></div></div>`;
}

// ------------------------------- Places -------------------------------

const within = (path, place) => path === place || path.startsWith(`${place}/`);

/** The router is about to show `path`: light its place and name the page.
 * `again` means it was already showing (a redraw). */
function showPlace({ path, again }) {
  const at = NAV.findIndex((item) => within(path, item.path));
  const setup = path === "/onboarding"; // a page of its own, with no place in the frame
  const place = NAV[at] || (setup ? { label: "Setup", path } : { label: "Settings", path: "/settings" });
  // The pill keeps its place while it fades, so it never slides off to nowhere.
  if (at >= 0) $("nav-pill").style.setProperty("--i", at);
  $("nav-pill").style.opacity = at >= 0 ? 1 : 0;
  const tab = TABS.findIndex((item) => item === NAV[at]);
  if (tab >= 0) $("tabs-in").style.setProperty("--i", tab);
  $("tabs-pill").style.opacity = tab >= 0 ? 1 : 0;
  document.querySelectorAll("[data-place]").forEach((link) => {
    const here = within(path, link.dataset.place);
    if (here) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
    link.classList.toggle("is-fresh", here && !again);
  });

  // One account, or one goal: the head leads back instead of naming the page.
  const inside = at >= 0 && path !== place.path;
  $("head-back").hidden = !inside;
  $("head-back").href = `#${place.path}`;
  $("head-back").innerHTML = `${icon("left")}${place.label}`;
  $("page-title").textContent = place.label;
  $("page-title").hidden = inside || path === "/home"; // Home's title is its answer
  $("bar-title").textContent = place.label;
  document.title = place.path === "/home" ? "BlitZave" : `${place.label} · BlitZave`;
  root.dataset.at = place.path.slice(1);

  closeMenus();
  if (!again && sheetIsOpen()) closeSheet(); // Back, with a sheet open: it goes with its page
}

/** The page is there: a new one starts at its top. */
function placeShown({ again }) {
  if (again) return;
  $("scroller").scrollTop = 0;
  root.classList.remove("is-scrolled");
  setLow(false);
}

/** On a phone the tab bar makes room on the way down and comes back on the way up. */
function setLow(low) {
  $("tabs").classList.toggle("is-low", low);
  document.querySelector(".goose")?.classList.toggle("is-low", low);
}

function wireScroll() {
  const scroller = $("scroller");
  let last = 0;
  scroller.addEventListener(
    "scroll",
    () => {
      const y = scroller.scrollTop;
      const end = scroller.scrollHeight - scroller.clientHeight;
      root.classList.toggle("is-scrolled", y > 34);
      if (y < 40) setLow(false);
      else if (y > last + 6) setLow(true);
      else if (y < last - 6 && y < end - 1) setLow(false);
      if (Math.abs(y - last) > 6 || y < 40) last = y;
    },
    { passive: true },
  );
  // The tab you're on: open the bar first, then go back to the top.
  $("tabs").addEventListener("click", (event) => {
    const tab = event.target.closest(".tab");
    if (!tab) return;
    if ($("tabs").classList.contains("is-low")) {
      event.preventDefault();
      setLow(false);
    } else if (tab.getAttribute("href") === window.location.hash) {
      event.preventDefault();
      scroller.scrollTo({ top: 0, behavior: calm() ? "auto" : "smooth" });
    }
  });
  // The bars at the foot are measured from the page they float over.
  new ResizeObserver(() => $("main").style.setProperty("--mw", `${$("main").clientWidth}px`)).observe($("main"));
}

// -------------------------------- Sidebar --------------------------------

function showFold() {
  const folded = root.classList.contains("is-folded");
  const button = $("fold-side");
  button.setAttribute("aria-label", folded ? "Expand the sidebar" : "Collapse the sidebar");
  button.setAttribute("aria-expanded", String(!folded));
  // Folded, the names are out of sight: each icon says its own on hover.
  document.querySelectorAll(".side .nav-item, .side .me").forEach((el) => {
    if (folded) el.title = el === button ? "Expand the sidebar" : (el.querySelector(".me-name") || el).textContent.trim();
    else el.removeAttribute("title");
  });
}

function toggleFold() {
  closeMenus();
  if (root.classList.toggle("is-folded")) localStorage.setItem(SIDEBAR_KEY, "folded");
  else localStorage.removeItem(SIDEBAR_KEY);
  showFold();
}

function showTheme() {
  document.querySelectorAll("[data-dark]").forEach((item) => item.setAttribute("aria-checked", String(window.__bzTheme.dark)));
}

/** The new look opens in a circle from the button that was pressed, where the
 * browser can. Settings uses this too. */
export function paint(theme, from) {
  const apply = () => {
    window.__bzTheme.choose(theme);
    showTheme();
    window.dispatchEvent(new Event("bz-theme"));
  };
  if (calm() || !document.startViewTransition || !from) {
    apply();
    return;
  }
  const box = from.getBoundingClientRect();
  const x = box.left + box.width / 2;
  const y = box.top + box.height / 2;
  const far = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
  document.startViewTransition(apply).ready.then(
    () =>
      document.documentElement.animate(
        { clipPath: [`circle(0px at ${x}px ${y}px)`, `circle(${far}px at ${x}px ${y}px)`] },
        { duration: 620, easing: "cubic-bezier(0.3, 0, 0.1, 1)", pseudoElement: "::view-transition-new(root)" },
      ),
    () => {},
  );
}

// ---------------------------------- Sync ----------------------------------

function relativeSyncLabel() {
  const seconds = window.__bz.lastSyncedAt;
  if (!seconds) return "Not synced yet";

  const minutes = Math.round((Date.now() - seconds * 1000) / 60000);
  if (minutes < 1) return "Synced just now";
  if (minutes < 60) return `Synced ${minutes}m ago`;

  const hours = Math.round(minutes / 60);
  if (hours < 24) return `Synced ${hours}h ago`;

  const days = Math.round(hours / 24);
  if (days === 1) return "Synced yesterday";
  return `Synced ${days}d ago`;
}

function showSync(busy) {
  const button = $("sync-btn");
  // Demo has no bank (GET /api/profile: syncs), so there's nothing to sync.
  button.disabled = busy || window.__bz.syncs === false;
  button.classList.toggle("is-busy", busy);
  $("sync-hint").textContent =
    window.__bz.syncs === false ? "Nothing to sync in Demo" : busy ? "Syncing" : relativeSyncLabel();
}

// A sync can already be running when the page opens (the engine starts one at
// startup, behind Home), or when Sync is pressed (409). Either way: show the
// spinner, check the profile until the engine says it's done, then take the
// new "last synced" and redraw the page on screen. The router redraws on
// hashchange, so that's the way to ask it to. Not if anything was typed in the
// meantime: a redraw would throw away a half-filled form, and the new numbers
// show on the next page opened anyway.
let waitingForSync = false;

async function waitForSync() {
  if (waitingForSync) return;
  waitingForSync = true;
  showSync(true);
  let typed = false;
  const noteTyping = () => (typed = true);
  document.addEventListener("input", noteTyping);
  try {
    for (;;) {
      await new Promise((resolve) => setTimeout(resolve, 1500));
      let profile;
      try {
        profile = await api.profile();
      } catch {
        continue; // the engine is busy or briefly away; ask again
      }
      if (!profile.syncing) {
        window.__bz.lastSyncedAt = profile.last_synced_at ?? null;
        if (!typed) window.dispatchEvent(new HashChangeEvent("hashchange"));
        return;
      }
    }
  } finally {
    document.removeEventListener("input", noteTyping);
    waitingForSync = false;
    showSync(false);
  }
}

async function handleSync() {
  if ($("sync-btn").disabled) return;
  showSync(true);
  say("Checking your accounts", { kind: "busy" });
  try {
    const result = await api.sync();
    window.__bz.lastSyncedAt = result.last_synced_at;
    say("Everything is up to date");
    bankAnswered(null);
  } catch (err) {
    if (err.status === 409) {
      waitForSync(); // one is already running: wait for it, no error
      return;
    }
    if (err.problem) {
      // The link itself, not a failure of theirs: said calmly, with the way back.
      // A payment is between them and SimpleFIN, so a new token wouldn't help.
      const act = err.problem === "payment" ? null : { label: "Reconnect", run: () => reconnect() };
      say(err.detail, { kind: "info", act });
      bankAnswered(err.problem);
      return;
    }
    say(err.detail || "Couldn't sync right now. Try again in a moment.", { kind: "problem" });
  } finally {
    if (!waitingForSync) showSync(false);
  }
}

/** A sync someone asked for got its answer: Home's line and the row in Settings
 * catch up. `problem` is what's wrong with the link, or null. */
function bankAnswered(problem) {
  window.dispatchEvent(new CustomEvent("bz-bank", { detail: { problem } }));
}

/** The Reconnect sheet, from anywhere. Once the new link is in, it syncs. */
function reconnect({ linked = false } = {}) {
  hush();
  openReconnect({ linked, done: handleSync });
}

// ------------------------------- Updates -------------------------------
// The engine checks GitHub only if the user opted in, at most once a day.
// This page just reads what it stored (GET /api/updates never goes online).
// The switch is in Settings. The BlitZave app looks after its own updates: the
// menu shows just the version, and one line says, once, that it does so, and
// once after each update which version this is.

function showUpdates() {
  const { installed_version: installed, handled_by_app: byApp, available_version: version } = updateStatus;
  document.querySelectorAll("[data-update-item]").forEach((item) => {
    item.hidden = byApp;
    item.querySelector("[data-version]").textContent = installed;
  });
  document.querySelectorAll("[data-version-note]").forEach((note) => {
    note.hidden = !byApp;
    note.textContent = `Version ${installed}`;
  });

  const strip = $("update-note");
  strip.hidden = !version || localStorage.getItem("bz.updateDismissed") === version;
  if (strip.hidden) return;
  strip.querySelector("[data-update-version]").textContent = version;
  // The engine hands over the notes page; clicking is the only time the
  // browser goes online. No link when the engine gave none.
  strip.querySelector("[data-update-notes-line]").hidden = !updateStatus.release_url;
  if (updateStatus.release_url) strip.querySelector("[data-update-notes]").href = updateStatus.release_url;
}

async function loadUpdates() {
  try {
    updateStatus = await api.updateStatus();
  } catch (err) {
    // Nothing here is urgent; the rest of the page reports an unreachable server.
    console.warn("BlitZave: couldn't read update status", err);
    return;
  }
  showUpdates();
  if (updateStatus.handled_by_app) sayAppUpdates(updateStatus.installed_version);
}

async function sayAppUpdates(version) {
  const state = await api.appUpdates().catch(() => null);
  // Setup covers the page, and says it itself.
  if (!state?.works || root.classList.contains("is-onboarding")) return;
  const strip = $("app-update-note");
  if (state.news) {
    strip.querySelector("p").innerHTML = `BlitZave is now ${esc(version)}. <a class="link" href="${RELEASES_URL}/tag/v${esc(version)}" target="_blank" rel="noopener noreferrer">See what's new</a>.`;
  } else if (!state.told) {
    strip.querySelector("p").innerHTML = `BlitZave now keeps itself up to date. It asks GitHub once a day, and sends nothing about you. <a class="link" href="#/settings">Settings</a> can turn that off.`;
  } else return;
  strip.hidden = false;
  api.appUpdates(state.news ? "seen" : "told").catch(() => {});
}

// ------------------------------- Profiles -------------------------------
// The engine says which profile is showing (GET /api/profile): Live, your
// own money, or Demo, a made-up household that starts over each time it
// opens. In Demo, one calm line on every page, never dismissed and never a
// countdown: it's just what's true.

function startOnboarding() {
  root.classList.add("is-onboarding");
  navigate("/onboarding");
}

function renderDemoNote(connect) {
  const text = $("demo-note").querySelector("[data-demo-text]");
  if (!connect.can_connect) {
    text.innerHTML = `Made-up data. Nothing here is yours. When you're ready, stop this and run <code>blitzave</code>.`;
  } else if (connect.connected) {
    text.innerHTML = `Made-up data. Nothing here is yours. Your own money is in
       <a class="link" href="#/settings">Live</a>, one switch away.`;
  } else {
    text.innerHTML = `Made-up data. Nothing here is yours. When you're ready,
       <button type="button" class="link-button" data-demo-connect>connect your bank</button>.`;
    text.querySelector("[data-demo-connect]").addEventListener("click", startOnboarding);
  }
  $("demo-note").hidden = false;
}

/** What the frame shows for the profile: the line under "This device", the
 * Sync button (off in Demo, which has no bank) and the Demo line. */
function showProfile(profile, connect) {
  const demo = profile.name === "demo";
  window.__bz.demo = demo;
  window.__bz.syncs = profile.syncs;
  window.__bz.lastSyncedAt = profile.last_synced_at ?? null;
  $("me-sub").innerHTML = `<i${demo ? ' class="is-demo"' : ""}></i>${demo ? "Demo" : "Live"}`;
  $("sync-btn").title = profile.syncs ? "" : "Demo has no bank to sync";
  if (demo) renderDemoNote(connect);
  else $("demo-note").hidden = true;
  showSync(waitingForSync);
}

/** Called by onboarding.js once the engine has opened Live (a bank
 * connected, or an export brought in). Demo is still there in Settings. */
async function leftDemo() {
  try {
    const [profile, connect] = await Promise.all([api.profile(), api.connectStatus()]);
    showProfile(profile, connect);
  } catch {
    $("demo-note").hidden = true; // the next page load reads it again
  }
}

/** Called by onboarding.js once setup is complete and it has already set
 * localStorage['bz.onboarded'] = '1'. Reveals the frame and sends the user
 * into the real app, at Home or at `path`. */
function refreshShell(path = "/home") {
  root.classList.remove("is-onboarding");
  showSync(waitingForSync);
  loadUpdates(); // picks up the choice made in setup
  navigate(path);
}

// --------------------------------- Start ---------------------------------

function wireShell() {
  wireUi();
  wireSheet();
  wireScroll();
  if (localStorage.getItem(SIDEBAR_KEY) === "folded") root.classList.add("is-folded");
  showFold();
  showTheme();
  $("fold-side").addEventListener("click", toggleFold);
  // The mark leads to today's answer, from any page. home.js puts its details away.
  document.querySelector(".brand").addEventListener("click", () => window.dispatchEvent(new Event("bz-today")));
  $("sync-btn").addEventListener("click", handleSync);
  document.querySelectorAll("[data-dark]").forEach((item) =>
    item.addEventListener("click", () => paint(window.__bzTheme.dark ? "light" : "dark", item)),
  );
  $("update-note")
    .querySelector("[data-update-dismiss]")
    .addEventListener("click", () => {
      localStorage.setItem("bz.updateDismissed", updateStatus.available_version);
      $("update-note").hidden = true;
    });
  $("app-update-note").querySelector("button").addEventListener("click", () => ($("app-update-note").hidden = true));
  // Goose: in the bottom right corner, not offered during setup.
  mountGoose($("main"), () => !root.classList.contains("is-onboarding") && !sheetIsOpen());
  // Esc closes the top thing that's open. With nothing open, it isn't ours.
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || event.defaultPrevented) return;
    if (escapeMenu()) event.preventDefault();
    else if (sheetIsOpen()) {
      event.preventDefault();
      closeSheet();
    } else if (gooseIsOpen()) {
      event.preventDefault();
      closeGoose();
    }
  });
  showSync(false);
}

async function boot() {
  localStorage.removeItem("bz.lastSyncedAt"); // the engine keeps "last synced" now
  $("app").innerHTML = shellMarkup();
  wireShell();

  let connected = false;
  let lost = false;
  let demo = false;
  try {
    const [profile, connect] = await Promise.all([api.profile(), api.connectStatus()]);
    connected = Boolean(connect.connected);
    lost = connect.problem === "missing"; // connected once: Home says so, with Reconnect
    demo = profile.name === "demo";
    showProfile(profile, connect);
    if (profile.syncing) waitForSync();
  } catch {
    connected = false; // backend unreachable reads the same as "not connected yet"
  }

  const onboarded = localStorage.getItem("bz.onboarded") === "1";

  // Demo opens straight on Home: the point is to see it working first.
  if (!demo && ((!connected && !lost) || !onboarded)) {
    root.classList.add("is-onboarding");
    navigate("/onboarding");
  }

  startRouter($("app-content"), { going: showPlace, shown: placeShown });
  loadUpdates();
}

window.__bz = { refreshShell, leftDemo, startOnboarding, reconnect, loadUpdates, paint, demo: false, syncs: true, lastSyncedAt: null };

boot();
