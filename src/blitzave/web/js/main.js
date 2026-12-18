// BlitZave — app shell.
//
// Builds the sidebar + content frame, decides whether to show onboarding
// or the real app, wires the sync button, and hands the content element to
// the router. Page modules never see any of this — they only get the
// element the router renders them into.

import * as api from "./api.js";
import { startRouter, navigate } from "./router.js";
import { mountGoose } from "./components/goose-bar.js";

// The how-to guide lives on the public site, not in the app: a link goes
// online only when it's clicked, in a new tab, and is never framed in here.
const GUIDE_URL = "https://blitzave.github.io/blitzave/guide/";

// Line icons in the Lucide idiom (24px viewBox, currentColor stroke, round
// caps) — sized and colored by .sidebar-link-icon in base.css.
const ICON_ACCOUNTS = `
  <svg class="sidebar-link-icon" viewBox="0 0 24 24" aria-hidden="true">
    <path d="M3 22h18" />
    <path d="M6 18v-7M10 18v-7M14 18v-7M18 18v-7" />
    <path d="M12 2l8 5H4z" />
  </svg>
`;

const ICON_TRANSACTIONS = `
  <svg class="sidebar-link-icon" viewBox="0 0 24 24" aria-hidden="true">
    <path d="M4 2v20l2-1 2 1 2-1 2 1 2-1 2 1 2-1 2 1V2l-2 1-2-1-2 1-2-1-2 1-2-1-2 1z" />
    <path d="M16 8h-6a2 2 0 1 0 0 4h4a2 2 0 1 1 0 4H8" />
    <path d="M12 17.5v-11" />
  </svg>
`;

const ICON_HOME = `
  <svg class="sidebar-link-icon" viewBox="0 0 24 24" aria-hidden="true">
    <path d="M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z" />
  </svg>
`;

// A target: Savings is where goals live.
const ICON_SAVINGS = `
  <svg class="sidebar-link-icon" viewBox="0 0 24 24" aria-hidden="true">
    <circle cx="12" cy="12" r="9" />
    <circle cx="12" cy="12" r="5" />
    <circle cx="12" cy="12" r="1" />
  </svg>
`;

const ICON_CATEGORIES = `
  <svg class="sidebar-link-icon" viewBox="0 0 24 24" aria-hidden="true">
    <rect x="3" y="3" width="18" height="18" rx="2" />
    <path d="M3 9a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2" />
    <path d="M3 11h3c.8 0 1.6.3 2.1.9l1.1.9c1.6 1.6 4.1 1.6 5.7 0l1.1-.9c.5-.5 1.3-.9 2.1-.9H21" />
  </svg>
`;

// Circular refresh — always visible, rotates while syncing
// (see .topbar-sync-btn.is-syncing .sync-icon in base.css).
const ICON_SYNC = `
  <svg class="sync-icon" viewBox="0 0 24 24" aria-hidden="true">
    <path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8" />
    <path d="M21 3v5h-5" />
    <path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16" />
    <path d="M8 16H3v5" />
  </svg>
`;

const ICON_LOCK = `
  <svg class="sidebar-footer-icon" viewBox="0 0 24 24" aria-hidden="true">
    <rect x="3" y="11" width="18" height="11" rx="2" />
    <path d="M7 11V7a5 5 0 0 1 10 0v4" />
  </svg>
`;

const ICON_CLOSE = `
  <svg viewBox="0 0 24 24" aria-hidden="true">
    <path d="M6 6l12 12M18 6L6 18" />
  </svg>
`;

// The profile row above the footer: this device, and a way into Settings.
const ICON_LAPTOP = `
  <svg viewBox="0 0 24 24" aria-hidden="true">
    <rect x="4" y="5" width="16" height="11" rx="2" />
    <path d="M2 19h20" />
  </svg>
`;

const ICON_SETTINGS = `
  <svg class="sidebar-profile-gear" viewBox="0 0 24 24" aria-hidden="true">
    <circle cx="12" cy="12" r="3" />
    <path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z" />
  </svg>
`;

// Shown before anyone turns update checks on, here and in onboarding step 5.
const UPDATE_DISCLOSURE =
  "BlitZave can ask GitHub once a day whether a newer version exists. It sends nothing about you or your money.";

const ICON_RECURRING = `
  <svg class="sidebar-link-icon" viewBox="0 0 24 24" aria-hidden="true">
    <path d="M17 2l4 4-4 4"></path>
    <path d="M3 11V9a3 3 0 0 1 3-3h15"></path>
    <path d="M7 22l-4-4 4-4"></path>
    <path d="M21 13v2a3 3 0 0 1-3 3H3"></path>
  </svg>
`;

// The sidebar's fold button: the same panel icon whether it is open or folded.
const ICON_SIDEBAR = `
  <svg viewBox="0 0 24 24" aria-hidden="true">
    <rect x="3" y="3" width="18" height="18" rx="2" />
    <path d="M9 3v18" />
  </svg>
`;

// Kept in this browser: "folded", or absent when the sidebar is open.
const SIDEBAR_KEY = "bz.sidebar";

const NAV_ITEMS = [
  { label: "Home", path: "/home", icon: ICON_HOME },
  { label: "Savings", path: "/savings", icon: ICON_SAVINGS },
  { label: "Accounts", path: "/accounts", icon: ICON_ACCOUNTS },
  { label: "Transactions", path: "/transactions", icon: ICON_TRANSACTIONS },
  { label: "Categories", path: "/categories", icon: ICON_CATEGORIES },
  { label: "Recurring", path: "/recurring", icon: ICON_RECURRING },
];

// What the sticky top bar says for each section. Matched by prefix, so
// #/accounts/ACT-1 falls through to the "/accounts/" entry first.
const TOPBAR_COPY = [
  { prefix: "/accounts/", title: "Account", subtitle: "One account and everything that moved through it." },
  { prefix: "/accounts", title: "Accounts", subtitle: "Balances across everything you've connected." },
  { prefix: "/transactions", title: "Transactions", subtitle: "Review and categorize your recent activity." },
  { prefix: "/categories", title: "Categories", subtitle: "Monthly budgets, with room to adjust." },
  { prefix: "/recurring", title: "Recurring", subtitle: "Charges that come back on their own." },
  { prefix: "/home", title: "Home", subtitle: "The one thing worth knowing today." },
  { prefix: "/savings", title: "Savings", subtitle: "Your goals, and the accounts they live in." },
  { prefix: "/onboarding", title: "Setup", subtitle: "One token to paste, then you're done." },
  { prefix: "/settings", title: "Settings", subtitle: "Which profile you're in, and Goose's model." },
];

const BRAND_MARK = `
  <span class="sidebar-brand-mark" aria-hidden="true">
    <svg viewBox="0 0 24 24">
      <path d="M9.94 15.5A2 2 0 0 0 8.5 14.06l-6.14-1.58a.5.5 0 0 1 0-.96L8.5 9.94A2 2 0 0 0 9.94 8.5l1.58-6.14a.5.5 0 0 1 .96 0l1.58 6.14a2 2 0 0 0 1.44 1.44l6.14 1.58a.5.5 0 0 1 0 .96l-6.14 1.58a2 2 0 0 0-1.44 1.44l-1.58 6.14a.5.5 0 0 1-.96 0z" />
      <path d="M20 3v4M22 5h-4" />
      <circle cx="4" cy="20" r="1.5" />
    </svg>
  </span>
`;

let shellEl = null;
let contentEl = null;
let syncBtn = null;
let syncHintEl = null;
let toastStackEl = null;
let topbarTitleEl = null;
let topbarSubtitleEl = null;
let updatesEl = null;
let updateNoteEl = null;
let updateStatus = null;
let demoNoteEl = null;

function shellMarkup() {
  const folded = localStorage.getItem(SIDEBAR_KEY) === "folded";
  return `
    <div class="app-shell${folded ? " is-folded" : ""}" id="app-shell">
      <aside class="sidebar">
        <div class="sidebar-top">
          <a class="sidebar-brand" href="#/home" aria-label="BlitZave home">
            ${BRAND_MARK}
            <span class="sidebar-brand-text">
              <span class="sidebar-brand-name">BlitZave</span>
              <span class="sidebar-brand-tag">Money clarity OS</span>
            </span>
          </a>
          <nav class="sidebar-nav" aria-label="Main">
            ${NAV_ITEMS.map(
              (item) =>
                `<a class="sidebar-link" data-nav-link href="#${item.path}">${item.icon}<span>${item.label}</span></a>`
            ).join("")}
          </nav>
          <button type="button" class="sidebar-toggle" id="sidebar-toggle" aria-controls="app-shell">${ICON_SIDEBAR}</button>
        </div>
        <div class="sidebar-bottom">
          <a class="sidebar-profile" data-nav-link href="#/settings" aria-label="Profile and settings">
            <span class="sidebar-profile-avatar">${ICON_LAPTOP}</span>
            <span class="sidebar-profile-text">
              <span class="sidebar-profile-name">This device</span>
              <span class="sidebar-profile-sub" id="sidebar-profile-sub"></span>
            </span>
            ${ICON_SETTINGS}
          </a>
          <div class="sidebar-footer">
            <p class="sidebar-footer-note">${ICON_LOCK}<span>Runs on this device. Bank access is read-only.</span></p>
            <p class="sidebar-footer-meta">Open source · self-hosted</p>
            <p class="sidebar-footer-meta"><a class="link" href="${api.exportUrl()}" download>Export your data</a> ·
              <a class="link" href="${GUIDE_URL}" target="_blank" rel="noopener noreferrer">Guide</a></p>
            <div class="sidebar-updates" id="sidebar-updates" hidden></div>
          </div>
        </div>
      </aside>
      <div class="main-col">
        <header class="topbar">
          <div class="topbar-text">
            <p class="topbar-title" id="topbar-title"></p>
            <p class="topbar-subtitle" id="topbar-subtitle"></p>
          </div>
          <div class="topbar-actions">
            <span class="topbar-sync-hint" id="sync-hint"></span>
            <button type="button" class="btn btn-ghost topbar-sync-btn" id="sync-btn">
              ${ICON_SYNC}
              <span>Sync now</span>
            </button>
          </div>
        </header>
        <div class="update-note demo-note" id="demo-note" role="status" hidden>
          <p data-demo-text></p>
        </div>
        <div class="update-note" id="update-note" role="status" hidden>
          <p>BlitZave <span data-update-version></span> is ready.
            <span data-update-notes-line hidden><a data-update-notes href="#" target="_blank" rel="noopener noreferrer">See what's new</a>.</span>
            Stop it, run <code>uv tool upgrade blitzave</code>, and start it again.</p>
          <button type="button" class="update-note-dismiss" data-update-dismiss aria-label="Dismiss">${ICON_CLOSE}</button>
        </div>
        <main class="content" id="app-content"></main>
      </div>
    </div>
    <div class="toast-stack" id="toast-stack" aria-live="polite"></div>
  `;
}

/** Folds or opens the sidebar to match `is-folded` on the shell: the toggle's
 * name and state, and a tooltip on each icon (the names stay in the links). */
function showFold() {
  const folded = shellEl.classList.contains("is-folded");
  const toggle = document.getElementById("sidebar-toggle");
  toggle.setAttribute("aria-label", folded ? "Expand the sidebar" : "Collapse the sidebar");
  toggle.setAttribute("aria-expanded", String(!folded));
  toggle.title = folded ? "Expand the sidebar" : "Collapse the sidebar";
  shellEl.querySelectorAll(".sidebar-link").forEach((link) => {
    if (folded) link.title = link.textContent.trim();
    else link.removeAttribute("title");
  });
  const profile = shellEl.querySelector(".sidebar-profile");
  if (folded) profile.title = "This device: profile and settings";
  else profile.removeAttribute("title");
}

function toggleFold() {
  const folded = shellEl.classList.toggle("is-folded");
  if (folded) localStorage.setItem(SIDEBAR_KEY, "folded");
  else localStorage.removeItem(SIDEBAR_KEY);
  showFold();
}

function refreshTopbar() {
  if (!topbarTitleEl) return;
  // "#/" is Home, the same way the router reads it.
  const raw = window.location.hash.slice(1).split("?")[0];
  const path = !raw || raw === "/" ? "/home" : raw;
  const copy = TOPBAR_COPY.find((c) => path.startsWith(c.prefix)) || TOPBAR_COPY[1];
  topbarTitleEl.textContent = copy.title;
  topbarSubtitleEl.textContent = copy.subtitle;
}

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

function refreshSyncHint() {
  if (!syncHintEl) return;
  // Demo has no bank (GET /api/profile: syncs), so there's nothing to sync.
  syncHintEl.textContent = window.__bz.syncs === false ? "Nothing to sync in Demo" : relativeSyncLabel();
}

function showToast(message, kind = "default") {
  if (!toastStackEl) return;
  const toast = document.createElement("div");
  toast.className = kind === "danger" ? "toast toast-danger" : "toast";
  toast.textContent = message;
  toastStackEl.appendChild(toast);

  requestAnimationFrame(() => toast.classList.add("is-visible"));
  setTimeout(() => {
    toast.classList.remove("is-visible");
    setTimeout(() => toast.remove(), 220);
  }, 3400);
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
  syncBtn.disabled = true;
  syncBtn.classList.add("is-syncing");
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
    syncBtn.disabled = window.__bz.syncs === false;
    syncBtn.classList.remove("is-syncing");
    refreshSyncHint();
  }
}

async function handleSync() {
  if (!syncBtn || syncBtn.disabled || window.__bz.syncs === false) return;

  syncBtn.disabled = true;
  syncBtn.classList.add("is-syncing");
  try {
    const result = await api.sync();
    window.__bz.lastSyncedAt = result.last_synced_at;
    showToast("Synced.");
  } catch (err) {
    if (err.status === 409) {
      waitForSync(); // one is already running: wait for it, no error
      return;
    }
    showToast(err.detail || "Couldn't sync right now. Try again in a moment.", "danger");
  } finally {
    if (!waitingForSync) {
      syncBtn.disabled = window.__bz.syncs === false;
      syncBtn.classList.remove("is-syncing");
      refreshSyncHint();
    }
  }
}

// ------------------------------- Updates -------------------------------
// The engine checks GitHub only if the user opted in, at most once a day.
// This page just reads what it stored (GET /api/updates never goes online).
// Inside the BlitZave app, which updates itself, it shows just the version.

function escapeHtml(value) {
  const div = document.createElement("div");
  div.textContent = value == null ? "" : String(value);
  return div.innerHTML;
}

function renderUpdateFooter(asking = false) {
  const version = `Version ${escapeHtml(updateStatus.installed_version)}`;
  if (updateStatus.handled_by_app) {
    updatesEl.innerHTML = `<p class="sidebar-footer-meta">${version}</p>`;
  } else if (asking) {
    updatesEl.innerHTML = `
      <p class="sidebar-footer-meta">${UPDATE_DISCLOSURE}</p>
      <div class="sidebar-updates-actions">
        <button type="button" class="btn btn-ghost" data-update="on">Yes, check</button>
        <button type="button" class="btn btn-quiet" data-update="cancel">Not now</button>
      </div>
    `;
  } else if (updateStatus.enabled === true) {
    updatesEl.innerHTML = `
      <p class="sidebar-footer-meta">${version} · Checks for updates daily ·
        <button type="button" class="link-button" data-update="off">Turn off</button></p>
    `;
  } else {
    updatesEl.innerHTML = `
      <p class="sidebar-footer-meta">${version} ·
        <button type="button" class="link-button" data-update="ask">Check for updates</button></p>
    `;
  }
  updatesEl.hidden = false;
}

function renderUpdateNote() {
  const version = updateStatus.available_version;
  if (!version || localStorage.getItem("bz.updateDismissed") === version) {
    updateNoteEl.hidden = true;
    return;
  }
  updateNoteEl.querySelector("[data-update-version]").textContent = version;
  // The engine hands over the notes page; clicking is the only time the
  // browser goes online. No link when the engine gave none.
  updateNoteEl.querySelector("[data-update-notes-line]").hidden = !updateStatus.release_url;
  if (updateStatus.release_url) {
    updateNoteEl.querySelector("[data-update-notes]").href = updateStatus.release_url;
  }
  updateNoteEl.hidden = false;
}

async function loadUpdates() {
  try {
    updateStatus = await api.updateStatus();
  } catch (err) {
    // Nothing here is urgent; the rest of the page reports an unreachable server.
    console.warn("BlitZave: couldn't read update status", err);
    return;
  }
  renderUpdateFooter();
  renderUpdateNote();
}

async function setUpdateCheck(enabled) {
  try {
    updateStatus = await api.setUpdateCheck(enabled);
  } catch (err) {
    showToast(err.detail || "Couldn't save that just now. Try again in a moment.", "danger");
    return;
  }
  renderUpdateFooter();
  renderUpdateNote();
  showToast(
    enabled
      ? "Update checks are on. The first one runs the next time BlitZave starts."
      : "Update checks are off. BlitZave won't ask GitHub."
  );
}

function handleUpdateFooterClick(event) {
  const action = event.target.closest("[data-update]")?.dataset.update;
  if (action === "ask") renderUpdateFooter(true);
  if (action === "cancel") renderUpdateFooter();
  if (action === "on") setUpdateCheck(true);
  if (action === "off") setUpdateCheck(false);
}

function dismissUpdateNote() {
  localStorage.setItem("bz.updateDismissed", updateStatus.available_version);
  updateNoteEl.hidden = true;
}

function wireShell() {
  shellEl = document.getElementById("app-shell");
  contentEl = document.getElementById("app-content");
  syncBtn = document.getElementById("sync-btn");
  syncHintEl = document.getElementById("sync-hint");
  toastStackEl = document.getElementById("toast-stack");
  topbarTitleEl = document.getElementById("topbar-title");
  topbarSubtitleEl = document.getElementById("topbar-subtitle");
  updatesEl = document.getElementById("sidebar-updates");
  updateNoteEl = document.getElementById("update-note");
  demoNoteEl = document.getElementById("demo-note");

  syncBtn.addEventListener("click", handleSync);
  document.getElementById("sidebar-toggle").addEventListener("click", toggleFold);
  showFold();
  // Goose: a pill at the foot of the main column, not offered during setup.
  mountGoose(shellEl.querySelector(".main-col"), () => !shellEl.classList.contains("is-onboarding"));
  updatesEl.addEventListener("click", handleUpdateFooterClick);
  updateNoteEl.querySelector("[data-update-dismiss]").addEventListener("click", dismissUpdateNote);
  window.addEventListener("hashchange", refreshTopbar);
  refreshSyncHint();
  refreshTopbar();
}

// ------------------------------- Profiles -------------------------------
// The engine says which profile is showing (GET /api/profile): Live, your
// own money, or Demo, a made-up household that starts over each time it
// opens. In Demo, one calm line on every page, never dismissed and never a
// countdown: it's just what's true.

function startOnboarding() {
  shellEl.classList.add("is-onboarding");
  navigate("/onboarding");
}

function renderDemoNote(connect) {
  const text = demoNoteEl.querySelector("[data-demo-text]");
  if (!connect.can_connect) {
    text.innerHTML = `Made-up data. Nothing here is yours. When you're ready, stop this and run <code>blitzave</code>.`;
  } else if (connect.connected) {
    text.innerHTML = `Made-up data. Nothing here is yours. Your own money is in
       <a href="#/settings">Live</a>, one switch away.`;
  } else {
    text.innerHTML = `Made-up data. Nothing here is yours. When you're ready,
       <button type="button" class="link-button" data-demo-connect>connect your bank</button>.`;
    text.querySelector("[data-demo-connect]").addEventListener("click", startOnboarding);
  }
  demoNoteEl.hidden = false;
}

/** What the shell shows for the profile: the row above the footer, the
 * Sync button (greyed in Demo, which has no bank) and the Demo line. */
function showProfile(profile, connect) {
  const demo = profile.name === "demo";
  window.__bz.demo = demo;
  window.__bz.syncs = profile.syncs;
  window.__bz.lastSyncedAt = profile.last_synced_at ?? null;
  document.getElementById("sidebar-profile-sub").innerHTML = demo
    ? `<i class="sidebar-profile-dot"></i>Demo`
    : `<i class="sidebar-profile-dot is-live"></i>Live`;
  syncBtn.disabled = !profile.syncs;
  syncBtn.title = profile.syncs ? "" : "Demo has no bank to sync";
  if (demo) renderDemoNote(connect);
  else demoNoteEl.hidden = true;
  refreshSyncHint();
}

/** Called by onboarding.js once the engine has opened Live (a bank
 * connected, or an export brought in). Demo is still there in Settings. */
async function leftDemo() {
  try {
    const [profile, connect] = await Promise.all([api.profile(), api.connectStatus()]);
    showProfile(profile, connect);
  } catch {
    demoNoteEl.hidden = true; // the next page load reads it again
  }
}

/** Called by onboarding.js once setup is complete and it has already set
 * localStorage['bz.onboarded'] = '1'. Reveals the sidebar and sends the
 * user into the real app, at Home. */
function refreshShell() {
  if (shellEl) shellEl.classList.remove("is-onboarding");
  refreshSyncHint();
  loadUpdates(); // picks up the choice made in onboarding step 5
  navigate("/home");
}

async function boot() {
  localStorage.removeItem("bz.lastSyncedAt"); // the engine keeps "last synced" now
  document.getElementById("app").innerHTML = shellMarkup();
  wireShell();

  let connected = false;
  let demo = false;
  try {
    const [profile, connect] = await Promise.all([api.profile(), api.connectStatus()]);
    connected = Boolean(connect.connected);
    demo = profile.name === "demo";
    showProfile(profile, connect);
    if (profile.syncing) waitForSync();
  } catch {
    connected = false; // backend unreachable reads the same as "not connected yet"
  }

  const onboarded = localStorage.getItem("bz.onboarded") === "1";

  // Demo opens straight on Home: the point is to see it working first.
  if (!demo && (!connected || !onboarded)) {
    shellEl.classList.add("is-onboarding");
    navigate("/onboarding");
  }

  startRouter(contentEl);
  loadUpdates();
}

window.__bz = { refreshShell, leftDemo, startOnboarding, demo: false, syncs: true, lastSyncedAt: null };

boot();
