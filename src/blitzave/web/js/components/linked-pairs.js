// BlitZave — every linked pair, from every month, in a sheet: money moved
// between your accounts, then charges that came back. The engine says what
// each pair is (kind: transfer, refund or credit). Opened from the filters
// on Transactions.
//
// Money rule: every figure comes straight from amount_display.

import * as api from "../api.js?v=transactions";
import { askIn, calmName, esc, say, shortDate, trouble } from "../ui.js";
import { shortName } from "./account-name.js";

export async function renderLinkedPairs(root, { onUnlinked = () => {} } = {}) {
  root.innerHTML = `<p class="sheet-lede">Looking them up</p>`;
  let pairs, accounts;
  try {
    [pairs, accounts] = await Promise.all([api.listAdjustments(), api.listAccounts().catch(() => [])]);
  } catch (err) {
    trouble(root, "Couldn't load linked pairs", err, () => renderLinkedPairs(root, { onUnlinked }));
    return;
  }
  const names = new Map(accounts.map((a) => [a.display_name, shortName(a)]));
  const where = (leg) => names.get(leg.account_display_name) || leg.account_display_name || "";

  const row = (pair) => {
    const moved = pair.kind === "transfer";
    const name = moved ? `${where(pair.debit)} to ${where(pair.credit)}` : calmName(pair.debit.description);
    const how = [moved ? "" : pair.kind === "credit" ? "Credit" : "Refund", moved ? "" : where(pair.debit), shortDate(pair.transfer_date), pair.matched_by === "rule" ? "linked automatically" : "linked by you"];
    return `
      <li class="pair" data-pair="${pair.id}"><div class="leg"><span><b>${esc(name)}</b><small>${esc(how.filter(Boolean).join(", "))}</small></span>
        <span class="num">${esc(pair.amount_display)}</span>
        <span class="pair-act"><button type="button" class="btn btn-quiet btn-small" data-unlink>Unlink</button></span></div></li>`;
  };
  const group = (title, list) => (list.length ? `<h3 class="pairs-title">${title}</h3><ul>${list.map(row).join("")}</ul>` : "");
  root.innerHTML = pairs.length
    ? `<p class="sheet-lede">Two transactions that cancel out, so neither counts as spending or income.</p>
       <div class="pairs">${group("Between your accounts", pairs.filter((p) => p.kind === "transfer"))}${group("Refunds and credits", pairs.filter((p) => p.kind !== "transfer"))}</div>`
    : `<p class="sheet-lede">Nothing is linked yet. Open a transaction and choose Find its other side.</p>`;

  root.querySelectorAll("[data-unlink]").forEach((button) =>
    button.addEventListener("click", () =>
      askIn(button.parentElement, {
        text: "Both sides will count again.",
        yes: "Unlink",
        no: "Keep it",
        run: async () => {
          try {
            await api.deleteAdjustment(button.closest("[data-pair]")?.dataset.pair ?? button.dataset.id);
          } catch (err) {
            say(err.detail || "Couldn't unlink those two.", { kind: "problem" });
            return false;
          }
          say("Unlinked. Both sides count again");
          onUnlinked();
          renderLinkedPairs(root, { onUnlinked });
          return true;
        },
      }),
    ),
  );
}
