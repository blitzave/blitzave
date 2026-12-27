// BlitZave — what a row in the transactions list opens to: the bank's own
// words, tags, and three things you can do with it.
//
//   File every one like it   the same category for this merchant, now and later
//   Split it                 one charge across several categories
//   Find its other side      a transfer, a refund or a card payment, linked so
//                            it's never counted twice
//
// Amount, date and description come from the bank and are never edited here.
// `ctx` is the list (transactions-list.js): names, categories, tags, and how
// to redraw. Every figure is an amount_display string.

import * as api from "../api.js?v=transactions";
import { askIn, calmName, esc, icon, longDate, say, shortDate } from "../ui.js";

const KIND = { transfer: "transfer", refund: "refund", credit: "credit" };

const fact = (name, value) => (value ? `<dt>${name}</dt><dd>${value}</dd>` : "");

/** One transaction. */
export function fillMore(box, tx, ctx) {
  const pending = tx.status === "pending";
  const split = tx.splits.length > 1;
  const only = tx.splits.length === 1 ? ctx.category(tx.splits[0].category_id) : null;
  const isLinked = tx.transfer_id != null;
  box.innerHTML = `
    <dl class="facts rise">
      ${fact("The bank wrote", esc(tx.description))}
      ${fact("Account", esc(ctx.accountLabel(tx.account_display_name)))}
      ${fact("Date", esc(longDate(tx.purchased_on)))}
      ${fact("Status", pending ? "Pending. Not in any total until it posts" : "Posted")}
      ${fact("Split", split && tx.splits.map((part) => `${esc(ctx.category(part.category_id)?.name || "Removed category")} <span class="num">${esc(part.amount_display.replace("-", ""))}</span>`).join("<br>"))}
    </dl>
    <div class="tags" data-tags></div>
    <div class="tx-acts" data-acts>
      ${only && tx.description ? `<button type="button" class="btn btn-well btn-small lit" data-every>File every ${esc(calmName(tx.merchant_name || tx.description))} under ${esc(only.name)}</button>` : ""}
      ${isLinked ? "" : `<button type="button" class="btn btn-well btn-small lit" data-split>${split ? "Change the split" : "Split it"}</button>`}
      ${pending || isLinked ? "" : `<button type="button" class="btn btn-well btn-small lit" data-link>Find its other side</button>`}
    </div>
    <div data-panel></div>`;

  drawTags(box.querySelector("[data-tags]"), tx, ctx);
  const panel = box.querySelector("[data-panel]");
  if (isLinked) showOther(panel, tx, ctx);
  box.querySelector("[data-every]")?.addEventListener("click", (event) => fileEvery(event.currentTarget, tx, only, ctx));
  box.querySelector("[data-split]")?.addEventListener("click", () => splitForm(panel, tx, ctx));
  box.querySelector("[data-link]")?.addEventListener("click", () => findOther(panel, tx, ctx));
}

/** Two linked transactions: both sides, as the bank has them. */
export function fillPair(box, pair, ctx) {
  const [from, to] = pair.legs;
  const moved = pair.transfer_kind === "transfer";
  const side = (label, leg) => `
    <div class="leg rise"><span><small>${label}</small><b>${esc(ctx.accountLabel(leg.account_display_name))}</b>
      <small>${esc(leg.description)}, ${shortDate(leg.purchased_on)}</small></span>
      <span class="num">${esc(leg.amount_display)}</span></div>
    <div class="tags" data-leg="${esc(leg.id)}"></div>`;
  box.innerHTML = `
    ${side(moved ? "From" : "Charged", from)}${side(moved ? "To" : "Came back", to)}
    <p class="tx-say">Linked as a ${KIND[pair.transfer_kind] || "transfer"}, so it isn't counted as spending or income.</p>
    <div class="tx-acts">${unlinkButton}</div>`;
  pair.legs.forEach((leg) => drawTags(box.querySelector(`[data-leg="${CSS.escape(leg.id)}"]`), leg, ctx));
  wireUnlink(box, pair.transfer_id, ctx);
}

// ----------------------------------- Tags -----------------------------------
// A tag goes on or off with one tap, and it's saved there and then.

function drawTags(row, tx, ctx) {
  const on = new Set(tx.tags.map((t) => String(t.id)));
  const known = [...ctx.tags].sort((a, b) => a.name.localeCompare(b.name));
  row.innerHTML = `
    ${known.map((t) => `<button type="button" class="tag" aria-pressed="${on.has(String(t.id))}" data-tag="${t.id}">${esc(t.name)}</button>`).join("")}
    <button type="button" class="tag tag-new" data-new-tag>${icon("plus", "ic-s")}${known.length ? "New tag" : "Add a tag"}</button>`;

  const save = async (ids) => {
    const updated = await api.patchTransaction(tx.id, { tags: ids });
    Object.assign(tx, updated);
  };
  const chosen = () => [...row.querySelectorAll('[data-tag][aria-pressed="true"]')].map((b) => Number(b.dataset.tag));
  row.querySelectorAll("[data-tag]").forEach((button) =>
    button.addEventListener("click", async () => {
      const was = button.getAttribute("aria-pressed");
      button.setAttribute("aria-pressed", String(was !== "true"));
      try {
        await save(chosen());
      } catch (err) {
        button.setAttribute("aria-pressed", was);
        say(err.detail || "Couldn't save that tag. Try again.", { kind: "problem" });
      }
    }),
  );
  row.querySelector("[data-new-tag]").addEventListener("click", (event) => {
    const form = document.createElement("form");
    form.className = "tag-form";
    form.innerHTML = `<input class="input" aria-label="New tag" maxlength="40" autocomplete="off" placeholder="New tag">`;
    event.currentTarget.replaceWith(form);
    const input = form.querySelector("input");
    input.focus({ preventScroll: true });
    const back = () => drawTags(row, tx, ctx);
    input.addEventListener("keydown", (e) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      back();
    });
    input.addEventListener("blur", () => !input.value.trim() && back());
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const name = input.value.trim();
      if (!name) return back();
      try {
        const made = await api.createTag(name);
        ctx.tags.push(made);
        await save([...chosen(), made.id]);
      } catch (err) {
        say(err.detail || "Couldn't add that tag. Try again.", { kind: "problem" });
      }
      back();
    });
  });
}

// ---------------------------------- Filing ----------------------------------

async function fileEvery(button, tx, category, ctx) {
  button.disabled = true;
  const name = calmName(tx.merchant_name || tx.description);
  try {
    const { applied_to_count: count = 0 } = await api.patchTransaction(tx.id, { categories: { [category.id]: 1 }, apply_to_all: true });
    const others = count === 1 ? "1 other" : `${count} others`;
    say(count ? `Filed ${others} under ${category.name}. New ones will follow` : `New ones from ${name} will go under ${category.name}`);
    ctx.reload();
  } catch (err) {
    button.disabled = false;
    say(filingError(err), { kind: "problem" });
  }
}

// The API's 422 text ("unknown category ids: [4]") is validation jargon.
const filingError = (err) =>
  err.status === 422 && /unknown category/i.test(err.detail || "")
    ? "That category was removed. Pick another."
    : err.detail || "Couldn't save that. Try again.";

/** One charge across several categories, in whole percents that make 100. */
function splitForm(panel, tx, ctx) {
  const parts = tx.splits.map((part) => ({ id: String(part.category_id), percent: part.percent }));
  while (parts.length < 2) parts.push({ id: "", percent: parts.length ? 0 : 100 });
  const names = [...ctx.categories].sort((a, b) => a.name.localeCompare(b.name));

  const draw = () => {
    panel.innerHTML = `
      <form class="tx-panel">
        ${parts
          .map((part, i) => {
            const taken = new Set(parts.filter((_, n) => n !== i).map((p) => p.id));
            return `<div class="share">
              <select class="select" aria-label="Category" data-part="${i}"><option value="">Pick a category</option>${names
                .filter((c) => !taken.has(String(c.id)))
                .map((c) => `<option value="${c.id}"${String(c.id) === part.id ? " selected" : ""}>${esc(c.name)}</option>`)
                .join("")}</select>
              <label class="percent"><input class="input" type="number" inputmode="numeric" min="0" max="100" step="1" value="${part.percent}" aria-label="Percent" data-percent="${i}"><span>%</span></label>
              <button type="button" class="round" aria-label="Take this part out" data-out="${i}">${icon("close", "ic-s")}</button></div>`;
          })
          .join("")}
        <p class="tx-say" data-sum></p>
        <div class="tx-acts"><button type="submit" class="btn btn-main btn-small lit">Save the split</button>
          <button type="button" class="btn btn-quiet btn-small" data-add>Add another</button>
          <button type="button" class="btn btn-quiet btn-small" data-cancel>Cancel</button></div>
      </form>`;
    check();
  };

  const check = () => {
    const sum = parts.reduce((all, part) => all + part.percent, 0);
    const ready = sum === 100 && parts.every((part) => part.id && part.percent > 0);
    panel.querySelector("[data-sum]").textContent = sum === 100 ? "That makes 100%." : `The parts make ${sum}%. They need to make 100%.`;
    panel.querySelector('[type="submit"]').disabled = !ready;
  };

  draw();
  panel.oninput = (event) => {
    const i = Number(event.target.dataset.percent);
    if (Number.isNaN(i)) return;
    parts[i].percent = Math.max(0, Math.min(100, Math.round(Number(event.target.value) || 0)));
    // With two parts, the other one is whatever is left.
    if (parts.length === 2) {
      parts[1 - i].percent = 100 - parts[i].percent;
      panel.querySelector(`[data-percent="${1 - i}"]`).value = parts[1 - i].percent;
    }
    check();
  };
  panel.onchange = (event) => {
    if (event.target.dataset.part === undefined) return;
    parts[Number(event.target.dataset.part)].id = event.target.value;
    draw(); // the other lists stop offering it
  };
  panel.onclick = (event) => {
    if (event.target.closest("[data-cancel]")) panel.replaceChildren();
    else if (event.target.closest("[data-add]")) {
      parts.push({ id: "", percent: 0 });
      draw();
    } else if (event.target.closest("[data-out]")) {
      parts.splice(Number(event.target.closest("[data-out]").dataset.out), 1);
      if (parts.length === 1) parts[0].percent = 100;
      if (parts.length) draw();
      else panel.replaceChildren();
    }
  };
  panel.onsubmit = async (event) => {
    event.preventDefault();
    const button = panel.querySelector('[type="submit"]');
    button.disabled = true;
    try {
      ctx.changed(await api.patchTransaction(tx.id, { categories: Object.fromEntries(parts.map((part) => [part.id, part.percent / 100])) }), { fresh: true });
      say(`Split ${calmName(tx.merchant_name || tx.description)}`);
    } catch (err) {
      button.disabled = false;
      say(filingError(err), { kind: "problem" });
    }
  };
}

// --------------------------------- Linking ---------------------------------

const daysApart = (a, b) => Math.abs(Date.parse(a) - Date.parse(b));

const sideRow = (leg, ctx, attrs = "") => `
  <${attrs ? "button type=\"button\"" : "div"} class="leg"${attrs}><span><b>${esc(ctx.accountLabel(leg.account_display_name))}</b>
    <small>${esc(leg.description || "")}, ${shortDate(leg.purchased_on)}</small></span>
    <span class="num">${esc(leg.amount_display)}</span></${attrs ? "button" : "div"}>`;

/** Lists what exactly cancels this one out. The engine decides what a match
 * would be: a transfer in another account, a refund or credit in this one. */
async function findOther(panel, tx, ctx) {
  const looking = `what cancels out ${esc(tx.amount_display)}`;
  panel.innerHTML = `<div class="tx-panel"><p class="tx-say">Looking for ${looking}</p></div>`;
  let found;
  try {
    found = await api.adjustmentCandidates(tx.id);
  } catch (err) {
    panel.innerHTML = `<div class="tx-panel"><p class="field-error">${esc(err.detail || "Couldn't look for it. Try again.")}</p></div>`;
    return;
  }
  if (!found.length) {
    panel.innerHTML = `<div class="tx-panel"><p class="tx-say">Nothing matches ${looking} yet. The other side may not have posted, or its account isn't connected.</p></div>`;
    return;
  }
  found.sort((a, b) => daysApart(a.purchased_on, tx.purchased_on) - daysApart(b.purchased_on, tx.purchased_on));
  panel.innerHTML = `
    <div class="tx-panel"><p class="tx-say">Pick the other side. Linked, neither counts as spending or income.</p>
      ${found.map((leg) => sideRow(leg, ctx, ` data-other="${esc(leg.id)}"`)).join("")}</div>`;
  panel.querySelectorAll("[data-other]").forEach((button) =>
    button.addEventListener("click", async () => {
      const other = found.find((leg) => String(leg.id) === button.dataset.other);
      panel.querySelectorAll("button").forEach((b) => (b.disabled = true));
      try {
        const pair = await api.createAdjustment(tx.id, other.id);
        say(`Linked as a ${KIND[other.kind] || "transfer"}`, {
          act: { label: "Undo", run: () => unlink(pair.id, ctx) },
        });
        ctx.pairs.set(pair.id, pair);
        ctx.reload();
      } catch (err) {
        panel.querySelectorAll("button").forEach((b) => (b.disabled = false));
        say(err.detail || "Couldn't link those two.", { kind: "problem" });
      }
    }),
  );
}

/** On one account's page, a transfer shows only its own side: here's the other. */
async function showOther(panel, tx, ctx) {
  try {
    const pair = ctx.pairs.get(tx.transfer_id) || (await api.getAdjustment(tx.transfer_id));
    const other = pair.debit.id === tx.id ? pair.credit : pair.debit;
    panel.innerHTML = `
      <div class="tx-panel"><p class="tx-say">Linked to this, so neither counts as spending or income.</p>
        ${sideRow(other, ctx)}<div class="tx-acts">${unlinkButton}</div></div>`;
    wireUnlink(panel, tx.transfer_id, ctx);
  } catch (err) {
    panel.innerHTML = `<p class="field-error">${esc(err.detail || "Couldn't load the other side.")}</p>`;
  }
}

const unlinkButton = `<button type="button" class="btn btn-well btn-small lit" data-unlink>Unlink</button>`;

function wireUnlink(box, id, ctx) {
  const button = box.querySelector("[data-unlink]");
  button.addEventListener("click", () =>
    askIn(button.parentElement, {
      text: "Both sides will count as spending or income again, and won't be linked automatically.",
      yes: "Unlink",
      no: "Keep it",
      run: () => unlink(id, ctx),
    }),
  );
}

async function unlink(id, ctx) {
  try {
    await api.deleteAdjustment(id);
    ctx.pairs.delete(id);
    say("Unlinked. Both sides count again");
    ctx.reload();
    return true;
  } catch (err) {
    say(err.detail || "Couldn't unlink those two.", { kind: "problem" });
    return false;
  }
}
