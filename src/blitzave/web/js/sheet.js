// BlitZave — the sheet: one short form over the page it belongs to. The page
// steps back, the sheet comes up on a spring, and Esc, Cancel, a click outside
// or a pull on its handle puts it away.
//
//   openSheet({ title: "Something you're saving toward", render(bodyEl) { … },
//               onClose() { … } })

import { settle } from "./ui.js";

let current = null; // { onClose, opener }

const parts = () => ({ sheet: document.getElementById("sheet"), body: document.getElementById("sheet-body") });

export const sheetIsOpen = () => current !== null;

export function sheetMarkup() {
  return `
    <div class="sheet-scrim" id="sheet-scrim"></div>
    <section class="sheet" id="sheet" role="dialog" aria-modal="true" aria-labelledby="sheet-title">
      <div class="sheet-grab" id="sheet-grab"></div>
      <h2 id="sheet-title"></h2>
      <div id="sheet-body"></div>
    </section>`;
}

export function openSheet({ title, render, onClose = () => {} }) {
  const { sheet, body } = parts();
  current = { onClose, opener: document.activeElement };
  document.getElementById("sheet-title").textContent = title;
  body.innerHTML = "";
  sheet.scrollTop = 0;
  document.body.classList.add("is-under-sheet");
  document.querySelector(".shell").inert = true;
  render(body);
}

/** Puts the sheet away. Its `onClose` runs once, whichever way it went. */
export function closeSheet() {
  if (!current) return;
  const { onClose, opener } = current;
  current = null;
  document.body.classList.remove("is-under-sheet");
  document.querySelector(".shell").inert = false;
  opener?.focus?.({ preventScroll: true });
  onClose();
}

/** The handle: the sheet follows the finger. Far or fast enough puts it away;
 * anything less and it springs back at the speed it was let go. */
function wirePull() {
  const { sheet } = parts();
  const grab = document.getElementById("sheet-grab");
  let pull = null;
  grab.addEventListener("pointerdown", (event) => {
    pull = { from: event.clientY, last: event.clientY, at: performance.now(), speed: 0, off: 0 };
    grab.setPointerCapture(event.pointerId);
    sheet.getAnimations().forEach((run) => run.cancel());
    sheet.style.transition = "none";
  });
  grab.addEventListener("pointermove", (event) => {
    if (!pull) return;
    const now = performance.now();
    const moved = ((event.clientY - pull.last) / Math.max(1, now - pull.at)) * 1000;
    pull.speed = 0.6 * pull.speed + 0.4 * moved;
    pull.last = event.clientY;
    pull.at = now;
    const y = event.clientY - pull.from;
    pull.off = y > 0 ? y : y * 0.18; // it resists being pulled up
    sheet.style.translate = `0 ${pull.off}px`;
  });
  const letGo = () => {
    if (!pull) return;
    const { off, speed } = pull;
    pull = null;
    if (off > 150 || speed > 700) {
      void sheet.offsetHeight;
      sheet.style.transition = "";
      sheet.style.translate = "";
      closeSheet();
      return;
    }
    settle(sheet, off, speed);
    setTimeout(() => (sheet.style.transition = ""), 30);
  };
  grab.addEventListener("pointerup", letGo);
  grab.addEventListener("pointercancel", letGo);
}

export function wireSheet() {
  document.getElementById("sheet-scrim").addEventListener("pointerdown", closeSheet);
  wirePull();
}
