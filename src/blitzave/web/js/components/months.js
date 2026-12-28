// BlitZave — months, and the stepper that moves between them. Transactions,
// one account's page and Categories share it. A month travels as "2026-12",
// which compares correctly as text; none is ever after this one.

import { icon } from "../ui.js";

const pad = (n) => String(n).padStart(2, "0");

export function thisMonth() {
  const now = new Date();
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}`;
}

export function monthBeside(month, by) {
  const [y, m] = month.split("-").map(Number);
  const d = new Date(y, m - 1 + by, 1);
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}`;
}

export function monthName(month, options = { month: "long", year: "numeric" }) {
  const [y, m] = month.split("-").map(Number);
  return new Date(y, m - 1, 1).toLocaleDateString(undefined, options);
}

export const monthStepper = () => `
  <div class="months" role="group" aria-label="Month">
    <button type="button" class="round" data-step="-1" aria-label="Month before">${icon("left")}</button>
    <span class="months-name" aria-live="polite"><span></span></span>
    <button type="button" class="round" data-step="1" aria-label="Month after">${icon("right")}</button>
  </div>`;

/** Names the month; stepping `by` one slides it in from that side. */
export function showMonth(root, month, by = 0) {
  const name = root.querySelector(".months-name > span");
  const text = monthName(month);
  if (name.textContent !== text) {
    name.textContent = text;
    // Two names for each slide, so stepping twice the same way plays it twice.
    name.className = by ? `${by > 0 ? "from-right" : "from-left"}${name.className.includes("again") ? "" : " again"}` : "";
  }
  root.querySelector('[data-step="1"]').disabled = month >= thisMonth();
}
