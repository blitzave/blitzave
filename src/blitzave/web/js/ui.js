// BlitZave — the small shared behaviours every page is built from: icons,
// figures, folds, menus, the travel animation and the status pill. The looks
// are in css/base.css; web/DESIGN.md says when to use which.
//
// Nothing here knows about money. A figure is always a *_display string from
// the engine: fig() and roll() only set its cents smaller or slide its digits.

export function esc(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

// -------------------------------- Icons --------------------------------
// Line icons, 24px viewBox. Categories are matched by name, so one the user
// made up gets the plain tag.

export const PATHS = {
  home: "M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z",
  goal: "M12 21a9 9 0 1 0 0-18a9 9 0 0 0 0 18zM12 17a5 5 0 1 0 0-10a5 5 0 0 0 0 10zM12 13a1 1 0 1 0 0-2a1 1 0 0 0 0 2z",
  bank: "M3 21h18M5 21v-9M9.5 21v-9M14.5 21v-9M19 21v-9M12 3L3 8.5h18z",
  card: "M4.5 6h15A2.5 2.5 0 0 1 22 8.5v7a2.5 2.5 0 0 1-2.5 2.5h-15A2.5 2.5 0 0 1 2 15.5v-7A2.5 2.5 0 0 1 4.5 6zM2 10.5h20",
  receipt: "M4 2v20l2-1 2 1 2-1 2 1 2-1 2 1 2-1 2 1V2l-2 1-2-1-2 1-2-1-2 1-2-1-2 1zM8 8h8M8 12h8M8 16h5",
  grid: "M5 3h3.5a2 2 0 0 1 2 2v3.5a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2zM15.5 3H19a2 2 0 0 1 2 2v3.5a2 2 0 0 1-2 2h-3.5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2zM5 13.5h3.5a2 2 0 0 1 2 2V19a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-3.5a2 2 0 0 1 2-2zM15.5 13.5H19a2 2 0 0 1 2 2V19a2 2 0 0 1-2 2h-3.5a2 2 0 0 1-2-2v-3.5a2 2 0 0 1 2-2z",
  repeat: "M17 2l4 4-4 4M3 11V9a3 3 0 0 1 3-3h15M7 22l-4-4 4-4M21 13v2a3 3 0 0 1-3 3H3",
  collapse: "M11 17l-5-5 5-5M18 17l-5-5 5-5",
  device: "M6 5h12a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2zM2 19h20",
  sliders: "M4 7h10M18 7h2M4 17h2M10 17h10M16 9a2 2 0 1 0 0-4a2 2 0 0 0 0 4zM8 19a2 2 0 1 0 0-4a2 2 0 0 0 0 4z",
  moon: "M20 14.5A8.5 8.5 0 1 1 9.5 4a7 7 0 0 0 10.5 10.5z",
  export: "M12 15V4M8 8l4-4 4 4M4 14v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4",
  sync: "M3 12a9 9 0 0 1 15.5-6.2L21 8M21 3v5h-5M21 12a9 9 0 0 1-15.5 6.2L3 16M8 16H3v5",
  book: "M12 6.5C10 5 7 4.5 3 4.5v13c4 0 7 .5 9 2 2-1.5 5-2 9-2v-13c-4 0-7 .5-9 2zM12 6.5v13",
  mail: "M4.5 5h15A1.5 1.5 0 0 1 21 6.5v11a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 17.5v-11A1.5 1.5 0 0 1 4.5 5zM3.5 7l8.5 6L20.5 7",
  check: "M5 12.5l4.5 4.5L19 7.5",
  info: "M12 11v6M12 7v.01",
  busy: "M12 3a9 9 0 1 0 9 9",
  alert: "M12 7v6M12 17v.01",
  close: "M6 6l12 12M18 6L6 18",
  more: "M5 12v.01M12 12v.01M19 12v.01",
  plus: "M12 5v14M5 12h14",
  minus: "M6 12h12",
  left: "M15 5l-7 7 7 7",
  out: "M7 17L17 7M9 7h8v8",
  right: "M9 5l7 7-7 7",
  down: "M6 9l6 6 6-6",
  search: "M11 18a7 7 0 1 0 0-14a7 7 0 0 0 0 14zM20 20l-4-4",
  grip: "M5 8h14M5 12h14M5 16h14",
  send: "M12 19V5M5 12l7-7 7 7",
  question: "M12 21a9 9 0 1 0 0-18a9 9 0 0 0 0 18zM9.2 9.3a2.9 2.9 0 0 1 5.6 1c0 1.9-2.8 2.4-2.8 4M12 17.4v.1",
  moved: "M17 3l4 4-4 4M21 7H8M7 21l-4-4 4-4M3 17h13",
  basket: "M15 11l-1 9M19 11l-4-7M2 11h20M3.5 11l1.6 7.4a2 2 0 0 0 2 1.6h9.8a2 2 0 0 0 2-1.6l1.7-7.4M4.5 15.5h15M5 11l4-7M9 11l1 9",
  fork: "M3 2v7c0 1.1.9 2 2 2h4a2 2 0 0 0 2-2V2M7 2v20M21 15V2a5 5 0 0 0-5 5v6c0 1.1.9 2 2 2h3v7",
  car: "M19 17h2c.6 0 1-.4 1-1v-3c0-.9-.7-1.7-1.5-1.9C18.7 10.6 16 10 16 10s-1.3-1.4-2.2-2.3c-.5-.4-1.1-.7-1.8-.7H5c-.6 0-1.1.4-1.4.9l-1.4 2.9A3.7 3.7 0 0 0 2 12v4c0 .6.4 1 1 1h2M9 17h6M5 17a2 2 0 1 0 4 0a2 2 0 1 0-4 0M15 17a2 2 0 1 0 4 0a2 2 0 1 0-4 0",
  bag: "M6 2L3 6v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V6l-3-4zM3 6h18M16 10a4 4 0 0 1-8 0",
  bolt: "M13 2L4 14h7l-1 8 9-12h-7z",
  gift: "M3 8h18v4H3zM12 8v13M19 12v7a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2v-7M7.5 8a2.5 2.5 0 0 1 0-5C10 3 12 8 12 8s2-5 4.5-5a2.5 2.5 0 0 1 0 5",
  shield: "M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z",
  heart: "M12 20.5S3.5 15.6 3.5 9.4A4.6 4.6 0 0 1 12 7a4.6 4.6 0 0 1 8.5 2.4c0 6.2-8.5 11.1-8.5 11.1z",
  plane: "M10.2 13.8 3 11l1.2-1.2 6.6.7L16 5.3c1-1 2.6-1.3 3.2-.7s.3 2.200-.7 3.200l-5.200 5.200.7 6.600L12.800 20.800 10.200 13.800z",
  tag: "M3 12V5a2 2 0 0 1 2-2h7l9 9-9 9zM7.500 7.500v.01",
  arrive: "M12 3v11M7.5 10l4.5 4.5L16.500 10M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2",
};

const CATEGORY_ICONS = [
  [/grocer|supermarket/i, "basket"],
  [/dining|restaurant|food|coffee|eat/i, "fork"],
  [/transport|transit|car\b|gas|fuel|auto|parking/i, "car"],
  [/shop|cloth/i, "bag"],
  [/bill|utilit|phone|internet|electric/i, "bolt"],
  [/subscri|stream|entertain/i, "repeat"],
  [/gift|donat/i, "gift"],
  [/rent|mortgage|home|hous/i, "home"],
  [/insur/i, "shield"],
  [/health|medic|doctor|pharm|fitness|gym/i, "heart"],
  [/travel|trip|flight|vacation/i, "plane"],
  [/paycheck|salary|income|interest|refund|freelance/i, "arrive"],
  [/transfer|payment/i, "moved"],
];

export function categoryIcon(name) {
  return (CATEGORY_ICONS.find(([words]) => words.test(name || "")) || [null, "tag"])[1];
}

/** One icon, by its name above. `cls` adds classes, like "ic-s" for small. */
export function icon(name, cls = "") {
  const wide = name === "more" ? ' stroke-width="3"' : "";
  return `<svg class="ic${cls ? ` ${cls}` : ""}" viewBox="0 0 24 24" aria-hidden="true"><path d="${PATHS[name]}"${wide}></path></svg>`;
}

export const chev = `<svg class="chev" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 9l6 6 6-6"></path></svg>`;

export const tile = (name, cls = "") => `<span class="tile${cls ? ` ${cls}` : ""}">${icon(name)}</span>`;

// ------------------------------- Figures -------------------------------

/** "$1,234.56" with its cents set smaller. */
export function fig(display) {
  const text = String(display ?? "");
  const at = text.lastIndexOf(".");
  if (at < 0) return esc(text);
  return `${esc(text.slice(0, at))}<small>${esc(text.slice(at))}</small>`;
}

/** The same figure as strips of digits, so a change slides (see setRoll). */
export function roll(display) {
  const text = String(display ?? "");
  // Last character first (the row is reversed), so places line up as it grows.
  const strips = [...text]
    .reverse()
    .map((c) =>
      /\d/.test(c)
        ? `<span class="dg"><i style="--d: ${c}"></i></span>`
        : `<span class="ch">${esc(c)}</span>`,
    )
    .join("");
  return `<span class="roll" role="img" aria-label="${esc(text)}" data-roll="${esc(text)}">${strips}</span>`;
}

/** Slides a roll() to a new figure. Digits that stay put don't move. */
export function setRoll(el, display) {
  const text = String(display ?? "");
  if (!el || el.dataset.roll === text) return;
  const holder = document.createElement("div");
  holder.innerHTML = roll(text);
  const next = [...holder.firstElementChild.children];
  const now = [...el.children];
  next.forEach((strip, i) => {
    const old = now[i];
    const digit = strip.querySelector("i");
    if (old && digit && old.className === "dg") old.firstElementChild.style.setProperty("--d", digit.style.getPropertyValue("--d"));
    else if (old) old.replaceWith(strip);
    else el.append(strip);
  });
  now.slice(next.length).forEach((extra) => extra.remove());
  el.dataset.roll = text;
  el.setAttribute("aria-label", text);
}

/** A goal's ring: how far it has come, 0 to 100. */
export function orb(percent, { cls = "", inside = "" } = {}) {
  const v = Math.max(0, Math.min(Number(percent) || 0, 100));
  return `<span class="orb${v ? "" : " is-empty"}${cls ? ` ${cls}` : ""}" style="--v: ${v}">
    <svg viewBox="0 0 36 36" aria-hidden="true"><circle cx="18" cy="18" r="15.915"></circle><circle cx="18" cy="18" r="15.915" pathLength="100"></circle></svg>${inside}</span>`;
}

/** A bar, with a mark for how far through the month it is when given one.
 * Drawn, not read: the figures beside it say the same in words. */
export function meter(percent, mark = null) {
  const at = (value) => Math.max(0, Math.min(Number(value) || 0, 100));
  return `<span class="meter" aria-hidden="true"><b style="--v: ${at(percent)}"></b>${mark == null ? "" : `<i style="--at: ${at(mark)}"></i>`}</span>`;
}

// --------------------------------- Folds ---------------------------------
// Every collapsible thing is a button and a fold:
//   <button aria-expanded="false" aria-controls="x" data-fold>…</button>
//   <div class="fold" id="x"><div class="in">…</div></div>

let foldIds = 0;
export const foldId = () => `fold-${++foldIds}`;

/** Opens or closes the fold a button controls. */
export function setFold(button, open) {
  const fold = document.getElementById(button.getAttribute("aria-controls"));
  button.setAttribute("aria-expanded", String(open));
  if (!fold) return;
  fold.classList.remove("is-settled");
  fold.classList.toggle("is-open", open);
  // Once it has arrived, a menu inside may hang out past its edge.
  if (open) setTimeout(() => fold.classList.toggle("is-settled", fold.classList.contains("is-open")), calm() ? 0 : 700);
  button.dispatchEvent(new CustomEvent("fold", { bubbles: true, detail: { open } }));
}

// --------------------------------- Menus ---------------------------------
// A menu grows out of the button before it, inside one [data-menu] box:
//   <div data-menu><button data-menu-button aria-haspopup="menu" …>…</button>
//     <div class="menu" role="menu">…</div></div>

function menuParts(box) {
  return { button: box.querySelector("[data-menu-button]"), menu: box.querySelector(".menu") };
}

export function closeMenus(except = null) {
  document.querySelectorAll(".menu.is-open").forEach((menu) => {
    const box = menu.closest("[data-menu]");
    if (box === except) return;
    menu.classList.remove("is-open");
    menuParts(box).button?.setAttribute("aria-expanded", "false");
    box.closest(".is-up")?.classList.remove("is-up");
  });
}

function openMenu(box, byKeyboard) {
  const { button, menu } = menuParts(box);
  closeMenus(box);
  menu.style.setProperty("--up", "0px");
  menu.classList.add("is-open");
  button.setAttribute("aria-expanded", "true");
  box.closest("[data-lift]")?.classList.add("is-up"); // over the rows after it
  // A menu that would run off the bottom moves up until it fits.
  if (menu.offsetParent) {
    const over = menu.offsetParent.getBoundingClientRect().top + menu.offsetTop + menu.offsetHeight + 12 - innerHeight;
    if (over > 0) menu.style.setProperty("--up", `${Math.ceil(over)}px`);
  }
  if (byKeyboard) menu.querySelector(".menu-item")?.focus({ preventScroll: true });
}

function menuKeys(event) {
  const menu = event.target.closest?.(".menu.is-open");
  if (!menu) return;
  const items = [...menu.querySelectorAll(".menu-item:not([disabled])")];
  const at = items.indexOf(document.activeElement);
  const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
  if (!step || !items.length) return;
  event.preventDefault();
  items[(at + step + items.length) % items.length].focus();
}

// --------------------------------- Travel ---------------------------------

/** Measure, change the page, measure again, and play the difference on a
 * spring. Anything with the same data-flip before and after travels; with
 * data-flip-size it also grows from its old size. `skip` stays where it is. */
export function flip(root, change, { skip = null, wait = 150 } = {}) {
  const all = () => [...root.querySelectorAll("[data-flip]")].filter((el) => el.dataset.flip !== skip);
  const look = (el) => {
    const box = el.getBoundingClientRect();
    const type = parseFloat(getComputedStyle(el).fontSize) * (el.offsetHeight ? box.height / el.offsetHeight : 1);
    return { left: box.left, top: box.top, height: box.height, type };
  };
  const before = new Map(all().map((el) => [el.dataset.flip, look(el)]));
  change();
  if (calm()) return;
  const easing = getComputedStyle(document.documentElement).getPropertyValue("--smooth").trim();
  const stop = (el) => el.getAnimations().forEach((run) => run.id === "flip" && run.cancel());
  for (const el of all()) {
    const from = before.get(el.dataset.flip);
    if (!from || !from.height) continue;
    stop(el);
    const to = look(el);
    const size = "flipSize" in el.dataset ? from.type / to.type : 1;
    if (Math.abs(from.left - to.left) < 0.5 && Math.abs(from.top - to.top) < 0.5 && Math.abs(size - 1) < 0.01) continue;
    el.animate(
      [{ transform: `translate(${from.left - to.left}px, ${from.top - to.top}px) scale(${size})` }, { transform: "none" }],
      { duration: 680, easing, id: "flip" },
    );
  }
  // Words don't fly past each other: they fade in where they end up.
  root.querySelectorAll("[data-arrive]").forEach((el) => {
    stop(el);
    el.animate(
      [{ opacity: 0, translate: "0 12px" }, { opacity: 1, translate: "0 0" }],
      { duration: 460, delay: wait, easing, fill: "backwards", id: "flip" },
    );
  });
}

/** A spring, as SwiftUI describes one: how long it feels, how much it bounces.
 * It can start with the speed a finger left it with. Pixels per 60th. */
function spring(from, velocity, duration, bounce) {
  const w = (2 * Math.PI) / duration;
  const z = Math.min(1, 1 - bounce);
  const wd = w * Math.sqrt(Math.max(0, 1 - z * z));
  const frames = [];
  let still = 0;
  for (let t = 0; still < 6 && t < 3; t += 1 / 60) {
    const x = wd
      ? Math.exp(-z * w * t) * (from * Math.cos(wd * t) + ((velocity + z * w * from) / wd) * Math.sin(wd * t))
      : (from + (velocity + w * from) * t) * Math.exp(-w * t);
    frames.push(x);
    still = Math.abs(x) < 0.25 ? still + 1 : 0;
  }
  return [...frames, 0];
}

/** Let go of something dragged: it carries on at the finger's speed and settles. */
export function settle(el, from, velocity) {
  el.style.translate = "";
  if (calm()) return;
  const frames = spring(from, velocity, 0.42, 0.18);
  el.animate(
    frames.map((y) => ({ translate: `0 ${y.toFixed(2)}px` })),
    { duration: (frames.length / 60) * 1000, easing: "linear" },
  );
}

// ------------------------------- Status pill -------------------------------
// What just happened, once, at the top of the window. Then it goes.

let pillTimer = null;

/** Says one thing. `kind` is "ok", "busy" (stays until the next say), "info"
 * or "problem" (a real failure, never a number). `act` adds one button. */
export function say(text, { kind = "ok", act = null } = {}) {
  const pill = document.getElementById("pill");
  if (!pill) return;
  clearTimeout(pillTimer);
  const glyph = { ok: "check", busy: "busy", info: "info", problem: "alert" }[kind];
  pill.innerHTML = `
    <span class="pill-ic is-${kind}">${icon(glyph, "ic-s")}</span><span>${esc(text)}</span>
    ${act ? `<button type="button" class="pill-act">${esc(act.label)}</button>` : ""}`;
  pill.querySelector(".pill-act")?.addEventListener("click", act?.run);
  pill.classList.add("is-on");
  const long = act || kind === "problem";
  if (kind !== "busy") pillTimer = setTimeout(() => pill.classList.remove("is-on"), long ? 5600 : 2800);
}

export function hush() {
  clearTimeout(pillTimer);
  document.getElementById("pill")?.classList.remove("is-on");
}

// ------------------------------ Every press ------------------------------

/** Wired once by main.js: folds and menus answer clicks anywhere, a press
 * lights the button under it, and nothing plays until the first touch. */
export function wireUi() {
  const wake = () => {
    if (!document.body.classList.contains("is-still")) return;
    // What's on screen has already arrived. If it played its arrival now, it
    // would move out from under this very press, and the click would miss.
    document.querySelectorAll(".is-fresh").forEach((el) => el.classList.remove("is-fresh"));
    document.body.classList.remove("is-still");
  };
  document.addEventListener(
    "pointerdown",
    (event) => {
      wake();
      const lit = event.target.closest?.(".lit");
      if (lit) {
        const box = lit.getBoundingClientRect();
        lit.style.setProperty("--px", `${event.clientX - box.left}px`);
        lit.style.setProperty("--py", `${event.clientY - box.top}px`);
      }
      if (!event.target.closest?.("[data-menu]")) closeMenus();
    },
    true,
  );
  document.addEventListener("keydown", wake, true);
  document.addEventListener("keydown", menuKeys);
  document.addEventListener("click", (event) => {
    const foldButton = event.target.closest?.("[data-fold]");
    if (foldButton) setFold(foldButton, foldButton.getAttribute("aria-expanded") !== "true");
    const menuButton = event.target.closest?.("[data-menu-button]");
    if (menuButton) {
      const box = menuButton.closest("[data-menu]");
      if (menuButton.getAttribute("aria-expanded") === "true") closeMenus();
      else openMenu(box, event.detail === 0); // detail is 0 for a key press
    } else if (event.target.closest?.(".menu-item")) {
      closeMenus();
    }
  });
}

/** Esc closes an open menu first. True when there was one. */
export function escapeMenu() {
  const open = document.querySelector(".menu.is-open");
  if (!open) return false;
  const { button } = menuParts(open.closest("[data-menu]"));
  closeMenus();
  button?.focus({ preventScroll: true });
  return true;
}

// --------------------------------- Words ---------------------------------

// Short forms that stay in capitals when a bank's shouting is turned down.
const KEEP_CAPS = new Set(["USA", "US", "IRS", "ATM", "ACH", "AMC", "UPS", "USPS", "IKEA", "NYC", "SF", "LA", "UK", "TV", "AT&T"]);

/** "HARBOR COFFEE CO" as "Harbor Coffee Co". Banks write in capitals; a list of
 * them shouts. Anything with a small letter in it is left exactly as it is,
 * and the bank's own wording is one tap down, where a row opens. */
export function calmName(text) {
  const name = String(text ?? "").trim();
  if (/[a-z]/.test(name) || !/[A-Z]{2}/.test(name)) return name;
  const plain = name.replace(/\s+#\s?\d+$/, ""); // the branch it was, "#0412"
  return plain.replace(/[A-Z][A-Z&']*/g, (word) => {
    const code = KEEP_CAPS.has(word) || word.includes("&") || (word.length <= 3 && !/[AEIOUY]/.test(word));
    return code ? word : word[0] + word.slice(1).toLowerCase();
  });
}

const dayOf = (iso) => {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d);
};
/** "2026-12-22" as "Dec 22". */
export const shortDate = (iso) => dayOf(iso).toLocaleDateString(undefined, { month: "short", day: "numeric" });
/** "2026-12-22" as "December 22". */
export const longDate = (iso) => dayOf(iso).toLocaleDateString(undefined, { month: "long", day: "numeric" });
/** "2026-12-22" as a small tile: the day over its month. */
export const dateTile = (iso) =>
  `<time class="when" datetime="${iso}"><b>${dayOf(iso).getDate()}</b><i>${dayOf(iso).toLocaleDateString(undefined, { month: "short" })}</i></time>`;

/** The first and last day of the month a date or a "2026-12" is in, as the engine asks for them. */
export function monthOf(iso) {
  const [y, m] = iso.split("-").map(Number);
  const pad = (n) => String(n).padStart(2, "0");
  return { start: `${y}-${pad(m)}-01`, end: `${y}-${pad(m)}-${pad(new Date(y, m, 0).getDate())}` };
}

/** Asks before something that can't be taken back, where its button was: the
 * box shows the question, and either answer puts it back as it was. */
export function askIn(box, { text, yes, no = "Cancel", run }) {
  const before = [...box.childNodes];
  const from = document.activeElement;
  box.classList.add("is-asking");
  box.innerHTML = `
    <p class="ask-text" role="alert">${esc(text)}</p>
    <button type="button" class="btn btn-quiet" data-no>${esc(no)}</button>
    <button type="button" class="btn btn-danger lit" data-yes>${esc(yes)}</button>`;
  const back = () => {
    box.classList.remove("is-asking");
    box.replaceChildren(...before);
    from?.focus?.({ preventScroll: true });
  };
  box.querySelector("[data-no]").addEventListener("click", back);
  box.querySelector("[data-yes]").addEventListener("click", async (event) => {
    event.currentTarget.disabled = true;
    if ((await run()) === false) back(); // it didn't happen; the caller has said why
  });
  box.querySelector("[data-no]").focus({ preventScroll: true });
}

/** A segmented choice. `options` are [value, label]; onSegments() hears the
 * choice, and pickSegment() moves it without asking. */
export function segments(name, label, options, chosen) {
  const at = Math.max(0, options.findIndex(([value]) => value === chosen));
  return `
    <div class="seg" role="radiogroup" aria-label="${esc(label)}" data-seg="${name}" style="--of: ${options.length}; --at: ${at}">${options
      .map(
        ([value, text, off]) =>
          `<button type="button" role="radio" data-value="${esc(value)}" aria-checked="${value === chosen}"${off ? ` disabled title="${esc(off)}"` : ""}>${esc(text)}</button>`,
      )
      .join("")}</div>`;
}

export function pickSegment(seg, value) {
  [...seg.querySelectorAll("button")].forEach((button, i) => {
    const chosen = button.dataset.value === value;
    button.setAttribute("aria-checked", String(chosen));
    if (chosen) seg.style.setProperty("--at", i);
  });
}

export function onSegments(root, name, choose) {
  const seg = root.querySelector(`[data-seg="${name}"]`);
  seg?.addEventListener("click", (event) => {
    const button = event.target.closest("button");
    if (!button || button.disabled || button.getAttribute("aria-checked") === "true") return;
    pickSegment(seg, button.dataset.value);
    choose(button.dataset.value, button);
  });
}

/** What a page shows when the engine didn't answer: the reason, and a way to
 * ask again. */
export function trouble(root, title, err, again) {
  root.innerHTML = `
    <div class="card empty-state">
      <p class="empty-state-title">${esc(title)}</p>
      <p class="empty-state-body">${esc(err?.detail || "Something went wrong reaching BlitZave.")}</p>
      <button type="button" class="btn btn-soft lit" data-again>Try again</button>
    </div>`;
  root.querySelector("[data-again]").addEventListener("click", again);
}
