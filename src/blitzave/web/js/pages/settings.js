// BlitZave — Settings (#/settings): which profile is showing (Live, your own
// money, or Demo, a made-up household that starts over each time it opens),
// light or dark, the model Goose uses, whether to check for updates, your data,
// and a way to write to the developer. Inside the app only, "Your data" also restores a safety copy and
// deletes everything BlitZave keeps.
//
// Vibecoded (AGENTS.md "Two zones"): the engine decides what's allowed
// (PUT /api/profile refuses Live until a bank is connected; PUT
// /api/goose/settings refuses a remote model without the user's OK) and
// writes the disclosure. This page lays it out and sends back the choices.

// Versioned import: profiles and the model list are newer than the api.js an
// open tab may still hold (LESSONS.md 13).
import * as api from "../api.js?v=your-data";
import { SIMPLEFIN_URL } from "../components/reconnect.js";
import { FEEDBACK_URL } from "../links.js";
import { esc, foldId, icon, onSegments, pickSegment, say, segments, setFold } from "../ui.js";

const OTHER = "__other";
const OLLAMA_URL = "http://127.0.0.1:11434";
const LOOPBACK = ["127.0.0.1", "localhost", "[::1]"];

export async function render(root) {
  root.innerHTML = `
    <section class="card set" data-you><div class="set-row"><p>One moment…</p></div></section>
    <section class="card set" data-goose data-lift><div class="set-row"><p>One moment…</p></div></section>
    <section class="card set" data-your-data></section>
    <section class="card set" data-contact><div class="set-row">
      <div><strong>Feedback and contact</strong><p>A question, an idea, or something that isn't working. This opens a short form on BlitZave's website, in your browser. Nothing from the app goes with it.</p></div>
      <a class="btn btn-well lit" href="${FEEDBACK_URL}" target="_blank" rel="noopener noreferrer">Contact the developer${icon("out", "ic-s")}</a></div></section>`;
  renderYou(root.querySelector("[data-you]"));
  renderGoose(root.querySelector("[data-goose]"));
  renderYourData(root.querySelector("[data-your-data]"));
}

// ------------------------- Profile and appearance -------------------------

async function renderYou(card) {
  let profile;
  let connect;
  try {
    [profile, connect] = await Promise.all([api.profile(), api.connectStatus()]);
  } catch (err) {
    card.innerHTML = `<div class="set-row"><p class="field-error">${esc(err.detail)}</p></div>`;
    return;
  }
  const demo = profile.name === "demo";
  let hint;
  if (!connect.can_connect) {
    hint = "This is a throwaway demo, deleted when you stop it. To see your own money, stop it and run <code>blitzave</code>.";
  } else if (!profile.live_available) {
    hint = "A made-up household that starts over each time you open it, so try anything. Live opens once you connect your bank.";
  } else if (demo) {
    hint = "You're in Demo. It starts over each time you open it, and there's nothing in it to sync. Live is untouched.";
  } else {
    hint = "Your own accounts, synced from SimpleFIN. Demo is still here, fresh each time.";
  }
  const connects = connect.can_connect && !profile.live_available;
  card.innerHTML = `
    <div class="set-row">
      <div><strong>Profile</strong><p data-hint>${hint}</p><p class="field-error" data-error hidden></p></div>
      ${segments("profile", "Profile", [["demo", "Demo"], ["live", "Live", profile.live_available ? "" : "Connect your bank first"]], demo ? "demo" : "live")}
    </div>
    ${connects
      ? `<div class="set-row"><div><strong>Your bank</strong><p>Read-only, through SimpleFIN. BlitZave can never move money.</p></div>
          <button type="button" class="btn btn-main lit" data-connect>Connect your bank</button></div>`
      : ""}
    ${demo || connects ? "" : bankRow(connect)}
    <div class="set-row">
      <div><strong>Appearance</strong></div>
      ${segments("look", "Appearance", [["light", "Light"], ["dark", "Dark"], ["auto", "Like this device"]], window.__bzTheme.chosen)}
    </div>
    <div class="set-row" data-updates hidden></div>`;
  card.querySelector("[data-connect]")?.addEventListener("click", () => window.__bz.startOnboarding());
  card.querySelector("[data-reconnect]")?.addEventListener("click", () =>
    window.__bz.reconnect({ linked: connect.connected && !connect.problem }),
  );
  onSegments(card, "profile", (name) => choose(card, name));
  onSegments(card, "look", (theme, button) => window.__bz.paint(theme, button));
  renderUpdates(card.querySelector("[data-updates]"));
}

/** The link to SimpleFIN, and the way to a new one. Blue only when it's needed. */
function bankRow({ connected, problem }) {
  if (problem === "payment") {
    return `<div class="set-row"><div><strong>Bank connection</strong><p>SimpleFIN is waiting on a payment. Syncing picks up again after that.</p></div>
      <a class="btn btn-well lit" href="${SIMPLEFIN_URL}" target="_blank" rel="noopener noreferrer">Open SimpleFIN${icon("out", "ic-s")}</a></div>`;
  }
  const lost = !connected || Boolean(problem);
  return `<div class="set-row"><div><strong>Bank connection</strong>
      <p>${lost ? "Not linked right now. Reconnect to bring in what is new." : "Linked through SimpleFIN. Read-only: BlitZave can never move money."}</p></div>
    <button type="button" class="btn ${lost ? "btn-main" : "btn-well"} lit" data-reconnect>Reconnect</button></div>`;
}

// A sync just found the link gone, or working again: the row catches up.
window.addEventListener("bz-bank", async () => {
  const card = document.querySelector("[data-you]");
  if (!card) return;
  const held = card.contains(document.activeElement);
  await renderYou(card);
  if (held) card.querySelector("[data-reconnect]")?.focus({ preventScroll: true });
});

// The sidebar's menu can turn dark on too; the segments here follow it.
window.addEventListener("bz-theme", () => {
  const seg = document.querySelector('[data-seg="look"]');
  if (!seg) return;
  pickSegment(seg, window.__bzTheme.chosen);
});

// The engine checks GitHub only once this is on, at most once a day. The app
// looks after its own updates instead, so there the switch is the app's.
async function renderUpdates(row) {
  let status;
  try {
    status = await api.updateStatus();
  } catch {
    return; // nothing here is urgent
  }
  if (status.handled_by_app) return renderAppUpdates(row, status.installed_version);
  row.innerHTML = `
    <div><strong id="updates-title">Check for updates</strong>
      <p>BlitZave can ask GitHub once a day whether a newer version exists. It sends nothing about you or your money. You have ${esc(status.installed_version)}.</p></div>
    <button type="button" class="switch" role="switch" aria-checked="${status.enabled === true}" aria-labelledby="updates-title"></button>`;
  row.hidden = false;
  const button = row.querySelector(".switch");
  button.addEventListener("click", async () => {
    const on = button.getAttribute("aria-checked") !== "true";
    button.setAttribute("aria-checked", String(on));
    try {
      await api.setUpdateCheck(on);
    } catch (err) {
      button.setAttribute("aria-checked", String(!on));
      say(err.detail || "Couldn't save that just now. Try again in a moment.", { kind: "problem" });
      return;
    }
    window.__bz.loadUpdates();
    say(on ? "On. The first check is the next time BlitZave starts." : "Off. BlitZave won't ask GitHub.");
  });
}

async function renderAppUpdates(row, version) {
  let state;
  try {
    state = await api.appUpdates();
  } catch {
    return;
  }
  row.hidden = false;
  if (!state.works) {
    row.innerHTML = `<div><strong>Updates</strong>
      <p>This copy of BlitZave can't update itself from where it is. Move it to your Applications folder and open it there. You have ${esc(version)}.</p></div>`;
    return;
  }
  const line = state.ready
    ? `${esc(state.ready)} is ready, and goes in when you quit. You have ${esc(version)}.`
    : `BlitZave asks GitHub once a day for a newer version, and puts it in when you quit. It sends nothing about you or your money. You have ${esc(version)}.`;
  row.innerHTML = `
    <div><strong id="updates-title">Keep BlitZave up to date</strong><p>${line}</p></div>
    ${state.ready ? `<button type="button" class="btn btn-well lit" data-restart>Restart now</button>` : ""}
    <button type="button" class="switch" role="switch" aria-checked="${state.automatic}" aria-labelledby="updates-title"></button>`;
  row.querySelector("[data-restart]")?.addEventListener("click", () => api.appUpdates("restart").catch(() => {}));
  row.querySelector(".switch").addEventListener("click", async () => {
    const on = !state.automatic;
    try {
      await api.appUpdates(on ? "on" : "off");
    } catch {
      say("Couldn't save that just now. Try again in a moment.", { kind: "problem" });
      return;
    }
    await renderAppUpdates(row, version);
    row.querySelector(".switch")?.focus({ preventScroll: true });
    say(on ? "On. BlitZave keeps itself up to date." : "Off. You can still check from the BlitZave menu.");
  });
}

async function choose(card, name) {
  card.querySelectorAll('[data-seg="profile"] button').forEach((button) => (button.disabled = true));
  card.querySelector("[data-hint]").textContent =
    name === "demo" ? "Setting up a fresh Demo…" : "Opening Live…";
  try {
    await api.chooseProfile(name);
  } catch (err) {
    await renderYou(card);
    const error = card.querySelector("[data-error]");
    error.textContent = err.detail;
    error.hidden = false;
    return;
  }
  // Every page's data just changed: start again from here, the new profile showing.
  window.location.reload();
}

// ------------------------------ Goose's model ------------------------------

async function renderGoose(card) {
  let saved;
  try {
    saved = await api.gooseSettings();
  } catch (err) {
    card.innerHTML = `<div class="set-row"><p class="field-error">${esc(err.detail)}</p></div>`;
    return;
  }
  const state = {
    saved,
    provider: saved.provider || "ollama",
    model: saved.model || "",
    baseUrl: saved.provider === "ollama" && saved.base_url ? saved.base_url : OLLAMA_URL,
    names: [],
    other: false,
    keyEditing: !saved.key_saved,
    // The OK was given with the settings it was saved for (assistant.save_settings).
    remoteOk: Boolean(saved.remote),
  };
  card.innerHTML = `
    <div class="set-row"><div><strong>Goose's model</strong>
      <p>It turns your question into steps. BlitZave runs them here, and the model never sees your transactions.</p></div>
      ${segments("provider", "Goose's model", [["ollama", "On this device"], ["anthropic", "Claude"]], state.provider)}</div>
    <div class="set-form" data-form></div>`;
  onSegments(card, "provider", async (provider) => {
    state.provider = provider;
    state.model = state.saved.provider === provider ? state.saved.model : "";
    state.remoteOk = state.saved.provider === provider && Boolean(state.saved.remote);
    await loadNames(state);
    drawGoose(card, state);
    save(card, state);
  });
  await loadNames(state);
  drawGoose(card, state);
}

async function loadNames(state) {
  try {
    const listed = await api.gooseModels(state.provider, state.provider === "ollama" ? state.baseUrl : null);
    state.names = listed.models;
  } catch {
    state.names = [];
  }
  if (!state.model && state.names.length) state.model = state.names[0];
  state.other = Boolean(state.model) && !state.names.includes(state.model);
}

function isRemote(state) {
  if (state.provider === "anthropic") return true;
  try {
    return !LOOPBACK.includes(new URL(state.baseUrl).hostname);
  } catch {
    return false; // the engine checks the address itself
  }
}

function drawGoose(card, state) {
  const form = card.querySelector("[data-form]");
  const claude = state.provider === "anthropic";
  const remote = isRemote(state);
  const locked = state.saved.key_saved && !state.keyEditing;
  const showOther = state.other || !state.names.length;
  const complete = Boolean(state.model) && (!remote || state.remoteOk) && (!claude || state.saved.key_saved);
  const ready = complete && isSaved(state);

  form.innerHTML = `
    <div class="set-two">
      ${state.names.length
        ? `<label class="field"><span class="field-label">Model</span>
            <select class="select" data-model-pick>
              ${state.names.map((name) => `<option value="${esc(name)}" ${!showOther && state.model === name ? "selected" : ""}>${esc(name)}</option>`).join("")}
              <option value="${OTHER}" ${showOther ? "selected" : ""}>Other…</option>
            </select></label>`
        : ""}
      ${showOther
        ? `<label class="field"><span class="field-label">Model name</span>
            <input class="input" data-model-name autocomplete="off" value="${esc(state.other ? state.model : "")}"
              placeholder="${claude ? "claude-…" : "Like qwen3:8b"}">
            ${!claude && !state.names.length ? `<span class="field-hint">Ollama didn't answer at this address, so type the name it lists.</span>` : ""}</label>`
        : ""}
      ${claude
        ? `<div class="field"><span class="field-label" id="settings-key-label">API key</span>
            <div class="set-key">
              <input class="input" type="password" data-key autocomplete="off" aria-labelledby="settings-key-label"
                ${locked ? "disabled" : ""} placeholder="${locked ? "Saved in your keychain" : "sk-ant-…"}">
              ${locked
                ? `<button type="button" class="btn btn-well lit" data-key-reset>Reset</button>`
                : `<button type="button" class="btn btn-main lit" data-key-save disabled>Save</button>
                   ${state.saved.key_saved ? `<button type="button" class="btn btn-quiet" data-key-cancel>Cancel</button>` : ""}`}
            </div>
            <span class="field-hint">${locked
              ? "Reset opens the box again. The saved key stays until you save a new one."
              : state.remoteOk ? "It goes to your system's keychain, never the database." : "Tick the box below first."}</span></div>`
        : `<label class="field"><span class="field-label">Ollama's address</span>
            <input class="input" data-base-url autocomplete="off" value="${esc(state.baseUrl)}"></label>`}
    </div>
    ${remote
      ? `<div class="set-tell"><p>${esc(state.saved.disclosure)}</p>
          <label><input type="checkbox" data-remote-ok ${state.remoteOk ? "checked" : ""}> That's fine, send those</label></div>`
      : ""}
    <div class="set-status">
      <p class="settings-status"><i class="${ready ? "is-ready" : ""}"></i>${esc(statusLine(state, ready, claude, remote))}</p>
      ${complete && !ready ? `<button type="button" class="btn btn-main lit" data-use>Use ${esc(state.model)}</button>` : ""}
    </div>
    <p class="field-error" data-error hidden></p>`;
  wireGoose(card, state);
}

// What's on screen is what the engine has saved.
function isSaved(state) {
  const s = state.saved;
  return (
    s.provider === state.provider &&
    s.model === state.model &&
    (state.provider === "anthropic" || s.base_url === state.baseUrl.replace(/\/+$/, ""))
  );
}

function statusLine(state, ready, claude, remote) {
  if (!state.model) return "Choose a model for Goose.";
  if (claude && !state.saved.key_saved) return "Goose is ready once a key is saved.";
  if (remote && !state.remoteOk) return "Goose is ready once you've OK'd what it sends.";
  if (!ready) return state.saved.provider ? "Not saved yet." : "Goose doesn't have a model yet.";
  return claude
    ? `Goose uses ${state.model}, with the key in your keychain.`
    : `Goose uses ${state.model}${remote ? ", on that machine" : " on this device. Nothing leaves it"}.`;
}

function wireGoose(card, state) {
  const form = card.querySelector("[data-form]");
  const redraw = () => drawGoose(card, state);

  form.querySelector("[data-model-pick]")?.addEventListener("change", (event) => {
    if (event.target.value === OTHER) {
      state.other = true;
      state.model = "";
      redraw();
      form.querySelector("[data-model-name]")?.focus();
      return;
    }
    state.other = false;
    state.model = event.target.value;
    save(card, state);
  });

  form.querySelector("[data-model-name]")?.addEventListener("change", (event) => {
    state.other = true;
    state.model = event.target.value.trim();
    save(card, state);
  });

  form.querySelector("[data-base-url]")?.addEventListener("change", async (event) => {
    state.baseUrl = event.target.value.trim() || OLLAMA_URL;
    state.remoteOk = false; // a new address asks again
    await loadNames(state);
    redraw();
    save(card, state);
  });

  form.querySelector("[data-use]")?.addEventListener("click", () => save(card, state));

  form.querySelector("[data-remote-ok]")?.addEventListener("change", (event) => {
    state.remoteOk = event.target.checked;
    redraw();
    save(card, state);
  });

  const key = form.querySelector("[data-key]");
  const keySave = form.querySelector("[data-key-save]");
  key?.addEventListener("input", () => {
    if (keySave) keySave.disabled = !(key.value.trim() && state.remoteOk);
  });
  keySave?.addEventListener("click", () => save(card, state, key.value.trim()));
  form.querySelector("[data-key-reset]")?.addEventListener("click", () => {
    state.keyEditing = true;
    redraw();
    form.querySelector("[data-key]")?.focus();
  });
  form.querySelector("[data-key-cancel]")?.addEventListener("click", () => {
    state.keyEditing = false;
    redraw();
  });
}

// Saves as soon as the choice is complete: a model, the OK for a remote one,
// and for Claude a key. The engine checks all of it again.
async function save(card, state, apiKey = null) {
  const claude = state.provider === "anthropic";
  const remote = isRemote(state);
  const complete = state.model && (!remote || state.remoteOk) && (!claude || state.saved.key_saved || apiKey);
  if (!complete) {
    drawGoose(card, state);
    return;
  }
  const error = card.querySelector("[data-error]");
  try {
    state.saved = await api.saveGooseSettings({
      provider: state.provider,
      model: state.model,
      base_url: claude ? null : state.baseUrl,
      api_key: apiKey,
      remote_ok: state.remoteOk,
    });
  } catch (err) {
    error.textContent = err.detail;
    error.hidden = false;
    return;
  }
  if (apiKey) state.keyEditing = false;
  drawGoose(card, state);
  const status = card.querySelector(".settings-status");
  status.append(" Saved.");
}

// ------------------------------ Your data ------------------------------

const COPY_LABELS = {
  layout: "Before an update to how the data is stored",
  removal: "Before transactions were removed",
  restore: "Before a restore",
};

function copyLabel(copy) {
  return copy.kind === "version" ? `Before BlitZave ${copy.version} opened it` : COPY_LABELS[copy.kind];
}

function when(seconds, withTime) {
  const date = new Date(seconds * 1000);
  const day = date.toLocaleDateString(undefined, { year: "numeric", month: "long", day: "numeric" });
  return withTime
    ? `${day}, ${date.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" })}`
    : day;
}

async function renderYourData(card) {
  card.innerHTML = `
    <div class="set-row"><div><strong>Your data</strong><p>One file on this device. Take a copy whenever you like.</p></div>
      <a class="btn btn-well lit" href="${api.exportUrl()}" download>Export</a></div>`;
  // Safety copies and Delete are in the app only: the engine says so (profile.in_app).
  let copies;
  try {
    const profile = await api.profile();
    if (!profile.in_app) return;
    copies = await api.safetyCopies();
  } catch {
    return; // the other cards already say when BlitZave can't be reached
  }
  const id = foldId();
  card.insertAdjacentHTML(
    "beforeend",
    `<div class="set-row"><div><strong>Safety copies</strong>
        <p>${copies.length ? "BlitZave makes one before each update. Go back to any of them." : "None yet. BlitZave makes one before each update."}</p></div></div>
      <div class="copy-list" data-copies></div>
      <div class="set-row"><div><strong>Delete everything</strong><p>Removes all BlitZave keeps on this device.</p></div>
        <button type="button" class="btn btn-danger lit" aria-expanded="false" aria-controls="${id}" data-fold data-delete-start>Delete all my data</button></div>
      <div class="fold" id="${id}"><div class="in" data-delete></div></div>
      <p class="field-error" data-error hidden></p>`,
  );
  drawCopies(card, copies);
  drawDelete(card);
}

function showError(card, err) {
  const error = card.querySelector("[data-error]");
  error.textContent = err.detail || "Something went wrong. Nothing was changed.";
  error.hidden = false;
}

function drawCopies(card, copies) {
  const box = card.querySelector("[data-copies]");
  box.hidden = !copies.length;
  box.innerHTML = `
    <ul>${copies
      .map(
        (copy, i) => `
        <li class="settings-copy" data-index="${i}">
          <div><span class="settings-copy-label">${esc(copyLabel(copy))}</span>
            <span class="settings-copy-when">${esc(when(copy.made_at, true))}</span></div>
          <button type="button" class="btn btn-well lit" data-restore>Restore</button>
        </li>`,
      )
      .join("")}</ul>`;
  box.querySelectorAll("[data-restore]").forEach((button) => {
    button.addEventListener("click", () => askRestore(card, copies, button.closest("li")));
  });
}

function askRestore(card, copies, item) {
  const copy = copies[Number(item.dataset.index)];
  item.classList.add("is-asking");
  item.innerHTML = `
    <p class="settings-copy-ask">Go back to your data as it was on ${esc(when(copy.made_at, false))}?
      What's here now is kept as a safety copy first.</p>
    <div class="set-acts">
      <button type="button" class="btn btn-main lit" data-yes>Restore</button>
      <button type="button" class="btn btn-quiet" data-no>Cancel</button>
    </div>
  `;
  item.querySelector("[data-no]").addEventListener("click", () => drawCopies(card, copies));
  item.querySelector("[data-yes]").addEventListener("click", async () => {
    item.querySelectorAll("button").forEach((button) => (button.disabled = true));
    item.querySelector(".settings-copy-ask").textContent = "Restoring…";
    try {
      await api.restoreSafetyCopy(copy.name);
    } catch (err) {
      showError(card, err);
      drawCopies(card, copies);
      return;
    }
    // Every page's data just changed: start again, at Home.
    window.location.hash = "#/home";
    window.location.reload();
  });
}

// Two steps. The first button only opens this; holding the second deletes.
const HOLD_MS = 1400;

function drawDelete(card) {
  const box = card.querySelector("[data-delete]");
  const start = card.querySelector("[data-delete-start]");
  box.innerHTML = `
    <div class="set-form" data-delete-panel>
      <div class="set-tell">
        <p>This removes everything BlitZave keeps on this device: your transactions, categories,
          goals and milestones, the safety copies, the bank connection and Goose's key. It can't be undone.</p>
        <p>To connect your bank again, you'd paste a new SimpleFIN token. If you'd like to keep
          your data, export it first.</p>
      </div>
      <div class="set-acts">
        <a class="btn btn-well lit" href="${api.exportUrl()}" download>Export your data</a>
        <button type="button" class="btn btn-quiet" data-cancel>Cancel</button>
        <button type="button" class="btn hold" data-delete-all><span>Hold to delete everything</span></button>
      </div>
    </div>`;
  box.querySelector("[data-cancel]").addEventListener("click", () => {
    setFold(start, false);
    start.focus();
  });
  onHold(box.querySelector("[data-delete-all]"), async (button) => {
    box.querySelectorAll("button").forEach((b) => (b.disabled = true));
    button.querySelector("span").textContent = "Deleting…";
    try {
      await api.deleteAllData();
    } catch (err) {
      showError(card, err);
      drawDelete(card);
      return;
    }
    // What the page remembered goes too; then the first screen, as a new install.
    localStorage.clear();
    sessionStorage.clear();
    window.location.hash = "";
    window.location.reload();
  });
}

/** Runs `done` once a button has been held down, by finger, mouse or the
 * Enter and Space keys. Letting go early does nothing. */
function onHold(button, done) {
  let timer = null;
  const stop = () => {
    clearTimeout(timer);
    timer = null;
    button.classList.remove("is-held");
  };
  const start = (event) => {
    if (event.type === "keydown") {
      if (!["Enter", " "].includes(event.key)) return;
      event.preventDefault();
    }
    if (timer || button.disabled) return;
    button.classList.add("is-held");
    timer = setTimeout(() => (stop(), done(button)), HOLD_MS);
  };
  button.addEventListener("pointerdown", start);
  button.addEventListener("keydown", start);
  ["pointerup", "pointerleave", "pointercancel", "keyup", "blur"].forEach((type) => button.addEventListener(type, stop));
}
