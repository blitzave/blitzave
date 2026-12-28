// BlitZave — Reconnect: the sheet that swaps in a new SimpleFIN link when the
// old one is gone (revoked, or no longer in the keychain), or when someone
// wants a new one. main.js opens it (window.__bz.reconnect) from Home's line,
// the message after Sync, and Settings.
//
// The engine does the swap (POST /api/connect). A token it refuses leaves the
// old link as it was, and nothing else is touched either way.

import * as api from "../api.js?v=reconnect";
import { closeSheet, openSheet, sheetIsOpen } from "../sheet.js";
import { icon, say } from "../ui.js";

// Where SimpleFIN asks apps to send people for a token. Someone new lands on its
// sign-up page first.
export const TOKEN_URL = "https://bridge.simplefin.org/simplefin/create";
// Where a payment is sorted out.
export const SIMPLEFIN_URL = "https://bridge.simplefin.org/";

/** `linked`: the link they have still works. `done` runs once the new one is in. */
export function openReconnect({ linked = false, done }) {
  const hint = linked
    ? "The link you have keeps working until the new one is in."
    : "The link stays in this device's keychain.";

  openSheet({
    title: "Reconnect to SimpleFIN",
    render(body) {
      body.innerHTML = `
        <p class="sheet-lede">Your history, categories and goals stay as they are. Only the link is new.</p>
        <form class="form" novalidate>
          <div><a class="btn btn-well lit token-get" href="${TOKEN_URL}" target="_blank" rel="noopener noreferrer">Get a setup token from SimpleFIN${icon("out", "ic-s")}</a>
            <p class="token-how">Sign in, then copy the setup token.</p></div>
          <div><div class="token"><label for="new-token">Setup token</label>
              <textarea id="new-token" rows="2" placeholder="Paste the token from SimpleFIN" spellcheck="false" autocomplete="off" aria-describedby="token-says"></textarea>
              <button type="button" class="token-paste">Paste</button></div>
            <p class="token-says" id="token-says" aria-live="polite">${hint}</p></div>
          <div class="sheet-foot"><button type="button" class="btn btn-quiet" data-cancel>Cancel</button>
            <button type="submit" class="btn btn-main lit">Reconnect</button></div>
        </form>`;
      const form = body.querySelector("form");
      const token = body.querySelector("#new-token");
      const box = body.querySelector(".token");
      const says = body.querySelector(".token-says");
      const paste = body.querySelector(".token-paste");
      const submit = body.querySelector('[type="submit"]');

      const wrong = (text) => {
        box.classList.toggle("is-wrong", Boolean(text));
        says.classList.toggle("is-wrong", Boolean(text));
        says.textContent = text || hint;
      };
      const typed = () => {
        const some = Boolean(token.value.trim());
        paste.textContent = some ? "Pasted" : "Paste";
        paste.classList.toggle("is-ok", some);
        wrong("");
      };

      token.addEventListener("input", typed);
      paste.addEventListener("click", async () => {
        try {
          token.value = (await navigator.clipboard.readText()).trim();
          typed();
        } catch {
          token.focus(); // no leave to read the clipboard: their own paste works
          say("Paste it here with the keyboard", { kind: "info" });
        }
      });
      body.querySelector("[data-cancel]").addEventListener("click", closeSheet);
      form.addEventListener("submit", async (event) => {
        event.preventDefault();
        if (submit.disabled) return;
        if (!token.value.trim()) {
          wrong("Paste your setup token to continue.");
          token.focus({ preventScroll: true });
          return;
        }
        const busy = (on) => {
          submit.disabled = on;
          submit.textContent = on ? "Reconnecting" : "Reconnect";
        };
        wrong("");
        busy(true);
        // They may put the sheet away, or open another, while SimpleFIN answers.
        const here = () => form.isConnected && sheetIsOpen();
        try {
          await api.connect(token.value.trim());
        } catch (err) {
          busy(false);
          const text = err.detail || "Couldn't connect. Check the token and try again.";
          if (here()) wrong(text);
          else say(text, { kind: "problem" });
          return;
        }
        token.value = ""; // it's in the keychain now
        if (here()) closeSheet();
        done();
      });
      setTimeout(() => form.isConnected && sheetIsOpen() && token.focus({ preventScroll: true }), 240);
    },
  });
}
