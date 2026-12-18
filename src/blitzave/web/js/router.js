// BlitZave — hash router.
//
// Tiny by design: a route table, a matcher that supports one kind of
// dynamic segment (:id), an optional ?query (merged into params, e.g.
// #/transactions?category=5 → { category: "5" }), and a render call into
// whatever root element main.js hands it. No history API — hash routing is enough for a
// single-page localhost app and needs no server-side route handling.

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

// A nav link is active if its href is the current section, or an ancestor
// of it (e.g. the "Accounts" link stays lit on #/accounts/ACT-123).
function highlightActiveLink(path) {
  document.querySelectorAll("[data-nav-link]").forEach((link) => {
    const href = link.getAttribute("href") || "";
    const linkPath = href.startsWith("#") ? href.slice(1) : href;
    const isActive = path === linkPath || path.startsWith(`${linkPath}/`);
    link.classList.toggle("is-active", isActive);
  });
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

  highlightActiveLink(path);

  try {
    const mod = await matched.route.load();
    if (token !== renderToken) return; // a newer navigation started while this one loaded
    // Each visit gets an element of its own. A page left while it was still
    // loading finishes into one that's gone, never over the page after it.
    const pageEl = document.createElement("div");
    pageEl.className = "content-page";
    rootEl.replaceChildren(pageEl);
    mod.render(pageEl, { ...currentQuery(), ...matched.params });
  } catch (err) {
    if (token !== renderToken) return;
    console.error("BlitZave: page failed to load", err);
    rootEl.innerHTML =
      '<div class="empty-state"><p class="empty-state-title">This page hit a snag</p>' +
      '<p class="empty-state-body">Reloading usually fixes it. If it keeps happening, something deeper broke.</p></div>';
  }
}

/** Start routing into `root`. Renders the current hash immediately, then
 * re-renders on every hashchange. */
export function startRouter(root) {
  rootEl = root;
  window.addEventListener("hashchange", renderCurrentRoute);
  renderCurrentRoute();
}

/** Navigate to a path like "/accounts" or "/accounts/ACT-123". */
export function navigate(path) {
  window.location.hash = path.startsWith("/") ? path : `/${path}`;
}
