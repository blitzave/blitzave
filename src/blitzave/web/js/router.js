// BlitZave — hash router.
//
// Tiny by design: a route table, a matcher that supports one kind of
// dynamic segment (:id), an optional ?query (merged into params, e.g.
// #/transactions?category=5 → { category: "5" }), and a render call into
// whatever root element main.js hands it. No history API — hash routing is enough for a
// single-page localhost app and needs no server-side route handling.

import { flip } from "./ui.js";

const routes = [
  { pattern: "/onboarding", load: () => import("./pages/onboarding.js") },
  { pattern: "/home", load: () => import("./pages/home.js") },
  { pattern: "/accounts/:id", load: () => import("./pages/account-detail.js") },
  { pattern: "/accounts", load: () => import("./pages/accounts.js") },
  { pattern: "/transactions", load: () => import("./pages/transactions.js") },
  { pattern: "/categories", load: () => import("./pages/categories.js") },
  { pattern: "/recurring", load: () => import("./pages/recurring.js") },
  { pattern: "/savings/new", load: () => import("./pages/goal-form.js") },
  { pattern: "/savings/:id", load: () => import("./pages/goal-form.js") },
  { pattern: "/savings", load: () => import("./pages/savings.js") },
  { pattern: "/settings", load: () => import("./pages/settings.js") },
];

const DEFAULT_PATH = "/home";

let rootEl = null;
let renderToken = 0;
let onRoute = () => {};
let onShown = () => {};
let shownPath = null;

/** A list and one thing from it, like Accounts and one account: what's on both
 * (the same data-flip) travels from one page to the other. */
function together(from, to) {
  return Boolean(from) && from !== to && (to.startsWith(`${from}/`) || from.startsWith(`${to}/`));
}

function currentPath() {
  const raw = (window.location.hash.slice(1) || "/").split("?")[0] || "/";
  return raw.startsWith("/") ? raw : `/${raw}`;
}

function currentQuery() {
  const raw = window.location.hash.slice(1);
  const i = raw.indexOf("?");
  return i === -1 ? {} : Object.fromEntries(new URLSearchParams(raw.slice(i + 1)));
}

function normalize(path) {
  return path === "/" ? DEFAULT_PATH : path;
}

function matchRoute(path) {
  const pathSegs = path.split("/").filter(Boolean);
  for (const route of routes) {
    const patSegs = route.pattern.split("/").filter(Boolean);
    if (patSegs.length !== pathSegs.length) continue;

    const params = {};
    let matched = true;
    for (let i = 0; i < patSegs.length; i++) {
      if (patSegs[i].startsWith(":")) {
        params[patSegs[i].slice(1)] = decodeURIComponent(pathSegs[i]);
      } else if (patSegs[i] !== pathSegs[i]) {
        matched = false;
        break;
      }
    }
    if (matched) return { route, params };
  }
  return null;
}

async function renderCurrentRoute() {
  if (!rootEl) return;

  const token = ++renderToken;
  const path = normalize(currentPath());
  const matched = matchRoute(path);

  if (!matched) {
    window.location.replace(`#${DEFAULT_PATH}`);
    return;
  }

  const again = path === shownPath; // a redraw, or the same page with another ?query
  const travels = together(shownPath, path);
  shownPath = path;
  onRoute({ path, again });

  try {
    const mod = await matched.route.load();
    if (token !== renderToken) return; // a newer navigation started while this one loaded
    // Each visit gets an element of its own. A page left while it was still
    // loading finishes into one that's gone, never over the page after it.
    const pageEl = document.createElement("div");
    pageEl.className = again || travels ? "page" : "page is-fresh";
    // A redraw takes over once it has something to show, so nothing blinks.
    const drawn = mod.render(pageEl, { ...currentQuery(), ...matched.params });
    if (again || travels) await Promise.race([drawn, new Promise((resolve) => setTimeout(resolve, 400))]);
    if (token !== renderToken) return;
    const show = () => {
      rootEl.replaceChildren(pageEl);
      onShown({ again });
    };
    if (travels) flip(rootEl, show);
    else show();
  } catch (err) {
    if (token !== renderToken) return;
    console.error("BlitZave: page failed to load", err);
    rootEl.innerHTML =
      '<div class="empty-state"><p class="empty-state-title">This page hit a snag</p>' +
      '<p class="empty-state-body">Reloading usually fixes it. If it keeps happening, something deeper broke.</p></div>';
  }
}

/** Start routing into `root`. Renders the current hash immediately, then
 * re-renders on every hashchange. `going` hears of each one first, with its
 * path and whether that page was already showing; `shown` once it's there. */
export function startRouter(root, { going = () => {}, shown = () => {} } = {}) {
  rootEl = root;
  onRoute = going;
  onShown = shown;
  window.addEventListener("hashchange", renderCurrentRoute);
  renderCurrentRoute();
}

/** Navigate to a path like "/accounts" or "/accounts/ACT-123". */
export function navigate(path) {
  window.location.hash = path.startsWith("/") ? path : `/${path}`;
}
