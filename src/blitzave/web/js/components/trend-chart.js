// BlitZave — the chart in an opened category or tag (category-totals.js):
// what each month came to, as an area. A category has its budget as a dotted
// line, and lines for its usual pace that turn on and off. A tag can also be
// split into the categories it went to, stacked.
//
// The engine did the math (refine/trends.py): every figure is a *_display
// string, and every height is 0 to 1 of the chart. This file only draws, with
// a curve through the points that never rises or dips past one of them, so it
// can't suggest a figure that isn't there.

import { esc, foldId, onSegments, segments } from "../ui.js";
import { monthName } from "./months.js";

const PACE = { 3: "3 months", 6: "6 months", 12: "1 year", 60: "5 years" };
const AVERAGE = { 3: "3-month", 6: "6-month", 12: "1-year", 60: "5-year" };
const STACK_COLORS = 6;
const HATCH = { 2: 45, 4: -45, 6: 0 }; // the pale shades' lines, by angle
const TALL = 176; // the plot's height in css/categories.css

// -------------------------------- The curve --------------------------------

/** How steeply the curve passes each point: flat at every high and low (a
 * monotone cubic, Fritsch and Carlson). */
function slopes(values) {
  const steps = values.slice(1).map((v, i) => v - values[i]);
  return values.map((_, i) => {
    const [before, after] = [steps[i - 1] ?? steps[i], steps[i] ?? steps[i - 1]];
    return before * after > 0 ? (2 * before * after) / (before + after) : 0;
  });
}
const curve = (values) => ({ values, slopes: slopes(values) });
/** One band on top of another. Adding the curves, not only the points, keeps
 * a band from crossing the one below it. */
const onTop = (a, b) => ({ values: a.values.map((v, i) => v + b.values[i]), slopes: a.slopes.map((v, i) => v + b.slopes[i]) });

/** The color a tag's nth category has, in the chart and in the list below it. */
export const stackKey = (i) => `<i class="key is-${Math.min(i + 1, STACK_COLORS)}" aria-hidden="true"></i>`;

/** Draws into box; leaves it hidden when there aren't two months to draw. */
export function mountTrend(box, trend) {
  const { months, paces, parts, budget, scale } = trend;
  if (!months.length) return;
  const stacks = parts.length > 1;
  const on = new Set(paces.filter((p) => p.ready).slice(0, 1).map((p) => p.months));
  let view = stacks ? "stack" : "total";
  let at = months.length - 1;

  const last = months.length - 1;
  const id = foldId(); // so two charts' gradients keep apart
  let wide = 600;

  const x = (i) => ((i / last) * 100).toFixed(2);
  const y = (height) => ((1 - height) * 100).toFixed(2);
  const spot = (i, height) => `${((i / last) * wide).toFixed(1)} ${((1 - height) * TALL).toFixed(1)}`;
  /** The curve from one month to another, either way along it. */
  const along = ({ values, slopes: slope }, from, to) => {
    const way = to < from ? -1 : 1;
    let d = "";
    for (let i = from; i !== to; i += way) {
      const next = i + way;
      d += `C${spot(i + way / 3, values[i] + (way * slope[i]) / 3)} ${spot(next - way / 3, values[next] - (way * slope[next]) / 3)} ${spot(next, values[next])}`;
    }
    return d;
  };
  const line = (c, from = 0, to = last) => `M${spot(from, c.values[from])}${from === to ? `L${spot(from, c.values[from])}` : along(c, from, to)}`;
  const stroke = (cls, d) => `<path class="${cls}" d="${d}"></path>`;
  const level = (height) => `M${spot(0, height)}L${spot(last, height)}`;

  const waiting = paces.some((p) => !p.ready);
  box.innerHTML = `
    ${stacks ? segments("stack", "Show", [["stack", "By category"], ["total", "Total"]], view) : ""}
    <p class="trend-read num" aria-live="polite"></p>
    <div class="trend-plot">
      ${scale.map((s) => `<span class="trend-tick num" style="top: ${y(s.height)}%">${esc(s.display)}</span>`).join("")}
      <div class="trend-area">
        <svg aria-hidden="true"></svg>
        <i class="trend-at" aria-hidden="true"></i>
        ${months.map((m, i) => `<button type="button" class="trend-col" data-at="${i}" style="left: ${x(i)}%; width: ${(100 / (months.length - 1)).toFixed(2)}%" tabindex="${i === at ? 0 : -1}"></button>`).join("")}
      </div>
    </div>
    <div class="trend-months" aria-hidden="true">${months.map((m, i) => (named(i) ? `<span style="left: ${x(i)}%">${short(m.month)}</span>` : "")).join("")}</div>
    <div class="trend-lines">
      ${budget ? `<span class="trend-budget"><i class="key is-budget" aria-hidden="true"></i>Budget, ${esc(budget.monthly_display)} a month</span>` : ""}
      <div class="trend-paces" role="group" aria-label="Average month over">${paces
        .map((p) => `<button type="button" class="tag" data-pace="${p.months}" aria-pressed="${on.has(p.months)}"${p.ready ? "" : " disabled"}><i class="key is-pace-${p.months}" aria-hidden="true"></i>${PACE[p.months]}</button>`)
        .join("")}</div>
      <p class="trend-note">Each line is the average month before that point.${waiting ? " The longer ones fill in as your history grows." : ""}</p>
    </div>`;
  box.hidden = false;
  const svg = box.querySelector("svg");
  const cols = [...box.querySelectorAll(".trend-col")];

  onSegments(box, "stack", (next) => {
    view = next;
    draw();
  });
  box.addEventListener("click", (event) => {
    const button = event.target.closest("[data-pace]");
    if (!button) return;
    const pace = Number(button.dataset.pace);
    if (!on.delete(pace)) on.add(pace);
    button.setAttribute("aria-pressed", String(on.has(pace)));
    draw();
  });
  const point = (event) => {
    const col = event.target.closest?.(".trend-col");
    if (col) read(Number(col.dataset.at));
  };
  box.addEventListener("pointerover", point);
  box.addEventListener("focusin", point);
  box.querySelector(".trend-area").addEventListener("pointerleave", () => read(months.length - 1));
  box.querySelector(".trend-area").addEventListener("keydown", (event) => {
    const by = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!by || !cols[at + by]) return;
    event.preventDefault();
    cols[at + by].focus();
  });
  new ResizeObserver(([{ contentRect }]) => {
    if (!contentRect.width || contentRect.width === wide) return;
    wide = contentRect.width;
    draw();
  }).observe(box.querySelector(".trend-area"));
  draw();

  /** Few enough names to read: every month up to 6, then every other, and so on. */
  function named(i) {
    return (months.length - 1 - i) % Math.ceil(months.length / 6) === 0;
  }

  function short(month) {
    const name = monthName(month).slice(0, 3);
    return months.length > 12 ? `${name} ’${month.slice(2, 4)}` : name;
  }

  function draw() {
    box.dataset.view = view;
    // Hidden for a stack, so its colors only ever mean categories.
    box.querySelector(".trend-lines").hidden = view === "stack";
    svg.innerHTML =
      scale.map((s) => stroke("grid", level(s.height))).join("") +
      (view === "stack" ? stack() : total());
    read(at);
  }

  /** Each band fades toward the bottom of the chart; a pale one is hatched too. */
  function stack() {
    let floor = curve(months.map(() => 0));
    return parts
      .map((part, i) => {
        const n = Math.min(i + 1, STACK_COLORS);
        const top = onTop(floor, curve(part.months.map((m) => m.high - m.low)));
        const d = `${line(top)}L${spot(last, floor.values[last])}${along(floor, last, 0)}Z`;
        floor = top;
        const hatch = HATCH[n] === undefined ? "" : `
          <pattern id="${id}-h${n}" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(${HATCH[n]})"><path class="hatch" d="M0 3H6"></path></pattern>`;
        return `
          <g class="is-${n}"><defs>${fade(`${id}-g${n}`, 1, 0.68)}${hatch}</defs>
            <path class="band" fill="url(#${id}-g${n})" d="${d}"></path>${hatch ? `<path fill="url(#${id}-h${n})" d="${d}"></path>` : ""}</g>`;
      })
      .join("");
  }

  function fade(name, from, to) {
    return `
    <linearGradient id="${name}" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="0" y2="${TALL}"><stop offset="0" stop-opacity="${from}"></stop><stop offset="1" stop-opacity="${to}"></stop></linearGradient>`;
  }

  function total() {
    const spent = curve(months.map((m) => m.height));
    // The month underway isn't over, so the way to it is dashed.
    const done = months[last].so_far ? last - 1 : last;
    return `
      <g class="is-wash"><defs>${fade(`${id}-w`, 0.42, 0.04)}</defs><path fill="url(#${id}-w)" d="${line(spent)}L${spot(last, 0)}L${spot(0, 0)}Z"></path></g>
      ${budget ? stroke("budget", level(budget.height)) : ""}
      ${stroke("line", line(spent, 0, done))}${done === last ? "" : stroke("line is-so-far", line(spent, done, last))}
      ${paces
        .filter((p) => on.has(p.months))
        .map((p) => {
          // An average starts partway along, once there's history behind it.
          const first = p.usual.findIndex(Boolean);
          const known = curve(p.usual.slice(first).map((u) => u.height));
          const blank = Array(first).fill(0);
          return stroke(`pace is-pace-${p.months}`, line({ values: [...blank, ...known.values], slopes: [...blank, ...known.slopes] }, first, last));
        })
        .join("")}`;
  }

  /** What one month says: in the line above, and to a screen reader. */
  function words(i) {
    const month = months[i];
    const more =
      view === "stack"
        ? parts.filter((p) => p.months[i].total_cents).map((p) => `${p.name} ${p.months[i].total_display}`)
        : paces.filter((p) => on.has(p.months) && p.usual[i]).map((p) => `${AVERAGE[p.months]} average ${p.usual[i].display}`);
    return [`${monthName(month.month)}${month.so_far ? " so far" : ""}: ${month.total_display}`, more.join(", ")];
  }

  function read(i) {
    at = i;
    const [what, more] = words(i);
    box.querySelector(".trend-read").innerHTML = `<b>${esc(what)}</b>${more ? `<span>${esc(more)}</span>` : ""}`;
    box.querySelector(".trend-at").style.left = `${x(i)}%`;
    cols.forEach((col, n) => {
      col.tabIndex = n === i ? 0 : -1;
      col.setAttribute("aria-label", words(n).filter(Boolean).join(". "));
    });
  }
}
