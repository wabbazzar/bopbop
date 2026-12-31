import { trackUsage } from "../../../src/lib/usage";
import { Terminal } from "@xterm/xterm";
import { FitAddon } from "@xterm/addon-fit";
import {
  startAuthentication,
  startRegistration,
} from "@simplewebauthn/browser";
import "@xterm/xterm/css/xterm.css";
import "./style.css";
import { WebLinksAddon } from "@xterm/addon-web-links";
import { touchSelection } from "./selection.js";
import { desktopScroll } from "./scroll.js";
import { setupLinks } from "./links.js";
import { setupSplash } from "./splash.js";
import { localStore, showLibrary, chatStore } from "../../../src/lib/artifacts";
import { setTabBusy } from "../../../src/lib/favicon";

const $ = (s) => document.querySelector(s),
  main = $("main"),
  screen = $("#screen"),
  draft = $("#draft");
const phone = matchMedia("(max-width:740px)");
const splash = setupSplash(phone);
const launch = location.hash.slice(1);
const embedded = window.top !== window;
let activityOrigin, chatFiles, library;
const heatOnly = new URLSearchParams(location.search).has("usage");
const libraryOnly = !heatOnly && new URLSearchParams(location.search).has("artifacts");
const fromChat = embedded && !!launch && !heatOnly && !libraryOnly;
const files = localStore(
  "/artifacts",
  () => ({ "X-Device": localStorage.proof || "" }),
  gate,
);
function browse() {
  if (main.hidden || library?.open) return;
  const pane = current;
  library = showLibrary({
    store: files,
    extra: chatFiles,
    private: true,
    attach:
      current && !libraryOnly
        ? (file, id) => {
            if (pane !== current) return;
            main.classList.toggle("closed", phone.matches);
            stage(file, id);
          }
        : undefined,
    chat:
      chatFiles && libraryOnly
        ? (file) => {
            parent.postMessage(
              { action: "chat-attachment", file },
              activityOrigin,
            );
          }
        : undefined,
    closed: () => {
      if (libraryOnly && activityOrigin && !main.hidden)
        parent.postMessage("close-library", activityOrigin);
    },
    seen: (stamp) => {
      localStorage.artifactSeen = String(stamp);
      $("#artifacts").textContent = "Artifacts";
    },
  });
}
if (embedded) {
  // Only the configured frame parent can embed /inside. Send no pane details.
  window.addEventListener("message", (event) => {
    if (
      event.source === parent &&
      event.origin === activityOrigin &&
      event.data === "chat-files" &&
      event.ports[0]
    ) {
      chatFiles = chatStore(event.ports[0]);
      if (libraryOnly) browse();
    }
    if (event.source === parent && event.data === "watch-activity") {
      activityOrigin = event.origin;
      if (!libraryOnly && !heatOnly) {
        for (const back of document.querySelectorAll(".back-chat")) {
          back.hidden = false;
          back.onclick = async () => {
            if (!submitting && (await changeAllowed()))
              parent.postMessage("close-terminal", activityOrigin);
          };
        }
      }
      showActivity();
    }
  });
  document.documentElement.classList.add("embedded");
  if (!fromChat) parent.postMessage("terminal-ready", "*");
}
history.replaceState(null, "", location.pathname + location.search);
const view = (sessionStorage.view ||= crypto.randomUUID());
let live = false,
  rows = [],
  current = "",
  ws,
  term,
  fit,
  generation = 0,
  attempts = 0,
  retry,
  pending = 0;
let lastSeen = 0,
  lastList = 0,
  busy = false,
  toastTimer;
let staged = [];
let pins = JSON.parse(localStorage.pins || "[]"),
  ctrl = false,
  alt = false;
const font = () => Number(localStorage.font) || (phone.matches ? 13 : 15);
function toast(text) {
  $("#toast").textContent = text;
  $("#toast").hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => ($("#toast").hidden = true), 4800);
}
async function api(path, body = {}, image = false) {
  const r = await fetch("/" + path, {
    method: "POST",
    cache: "no-store",
    headers: {
      "Content-Type": image ? "image/jpeg" : "application/json",
      ...(image ? { "X-Pane": current } : {}),
      "X-Device": localStorage.proof || "",
    },
    body: image ? body : JSON.stringify(body),
    signal: AbortSignal.timeout(12000),
  });
  if (!r.ok) throw Object.assign(new Error(), { status: r.status });
  return r.json();
}
let tracking;
$("#usage").onclick = () => {
  $("#usage").textContent = "Heat map";
  void tracking?.report();
};
let retrySession = false;
let household = "";
function gate() {
  retrySession = false;
  if (fromChat) $("#gate").classList.add("unlock");
  $("#auth").textContent = "Unlock with passkey";
  tracking?.stop();
  tracking = undefined;
  shutdown();
  main.hidden = true;
  splash(null);
  $("#actions").hidden = screen.hidden = true;
  library?.close();
  $("#fileMenu").close();
  $("#gate").hidden = false;
  $("#auth").hidden = false;
  if (embedded) {
    $("#separate").href = (heatOnly ? "/?usage=1#" : libraryOnly ? "/?artifacts=1#" : "/#") + launch;
    $("#separate").hidden = false;
  }
  if (heatOnly) $("#gate h1").textContent = "Terminal heat map";
  if (libraryOnly) $("#gate h1").textContent = "Artifacts";
  $("#guide").textContent = libraryOnly
    ? "Unlock to include your private files."
    : "Unlock with your passkey for up to 12 hours.";
  if (household) {
    $("#auth").hidden = embedded;
    $("#auth").textContent = "Open BopBop";
    $("#separate").hidden = true;
    $("#guide").textContent = "Open Terminal from your signed-in BopBop account.";
  }
  $("#list").replaceChildren();
  rows = [];
  current = "";
  previousPane = "";
  swipeOrder = [];
  updateSwap();
  showActivity();
  clearDraft();
  $("#title").textContent = "Terminal";
  $("#create").close();
  $("#manageBox").close();
  $("#ask").close("cancel");
}
$("#auth").onclick = async () => {
  $("#auth").disabled = true;
  try {
    if (retrySession) {
      await open();
      return;
    }
    if (household) {
      location.assign(household);
      return;
    }
    const data = await api("options", { launch, embedded });
    const method = data.register ? startRegistration : startAuthentication;
    const credential = await method({ optionsJSON: data.options });
    localStorage.proof = (
      await api("verify", { ref: data.ref, credential })
    ).proof;
    await open();
    if (!$("#gate").hidden && !retrySession)
      $("#guide").textContent =
        "Unable to keep the private session here. Open Terminal separately to continue.";
  } catch (e) {
    $("#guide").textContent =
      e.status === 428
        ? "For the first passkey, open Terminal from your BopBop account."
        : "Could not unlock. Check your passkey and Tailscale connection.";
  } finally {
    $("#auth").disabled = false;
  }
};
$("#lock").onclick = async () => {
  try {
    await api("lock");
  } catch (e) {
    if (e.status !== 401) {
      toast("Could not confirm remote lock. Check your connection.");
      return;
    }
  }
  delete localStorage.proof;
  gate();
};
function el(tag, text, cls = "") {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = cls;
  return node;
}
function options(selector, items) {
  const sel = $(selector),
    before = sel.value;
  if ([...sel.options].map((o) => o.value).join("|") === items.join("|"))
    return;
  sel.replaceChildren(...items.map((s) => new Option(s, s)));
  if (items.includes(before)) sel.value = before;
}
function showActivity() {
  const working =
    Date.now() - lastList < 30000 &&
    rows.some((r) => r.id === current && r.status === "working");
  setTabBusy(working);
  if (activityOrigin)
    parent.postMessage(
      working ? "terminal-working" : "terminal-idle",
      activityOrigin,
    );
}
function orderedRows() {
  const priority = (r) =>
    r.status === "blocked"
      ? 0
      : pins.includes(r.id)
        ? 1
        : r.status === "working"
          ? 2
          : 3;
  return [...rows].sort(
    (a, b) => priority(a) - priority(b) || b.activity - a.activity,
  );
}
function render() {
  showActivity();
  updateSwap();
  const list = $("#list"),
    nodes = [];
  for (const r of orderedRows()) {
    const item = el("div", "", "item" + (r.id === current ? " selected" : ""));
    const row = el("button", "", "row"),
      title = el("strong", r.name + (r.pane !== "0.0" ? " · " + r.pane : ""));
    const status = el(
      "small",
      r.agent +
        " · " +
        r.status +
        " · " +
        (r.attached ? r.attached + " attached" : "detached"),
    );
    status.dataset.status = r.status;
    const ago = Math.max(0, Math.floor((Date.now() / 1000 - r.activity) / 60));
    row.append(
      title,
      status,
      el(
        "small",
        r.project +
          " · " +
          (ago < 1
            ? "now"
            : ago < 60
              ? ago + "m ago"
              : Math.floor(ago / 60) + "h ago"),
      ),
    );
    row.dataset.use = "term.pane";
    row.onclick = () => select(r.id);
    const pinned = pins.includes(r.id),
      pin = el("button", pinned ? "★" : "☆", pinned ? "pin pinned" : "pin");
    pin.dataset.use = pinned ? "term.unpin" : "term.pin";
    pin.ariaLabel = (pinned ? "Unpin " : "Pin ") + r.name;
    pin.onclick = () => {
      pins = pinned ? pins.filter((p) => p !== r.id) : [...pins, r.id];
      localStorage.pins = JSON.stringify(pins);
      render();
    };
    item.append(row, pin);
    nodes.push(item);
  }
  list.replaceChildren(...nodes);
  $("#count").textContent =
    rows.length + " live pane" + (rows.length === 1 ? "" : "s");
}
async function refresh() {
  const proof = localStorage.proof;
  const data = await api("roster");
  if (proof !== localStorage.proof) return;
  $("#usage").hidden = !data.usage;
  if (data.usage) {
    tracking ??= trackUsage("/usage", { "X-Device": proof });
    $("#usage").textContent = data.usageReady ? "Heat map •" : "Heat map";
  } else {
    tracking?.stop();
    tracking = undefined;
  }
  rows = data.rows;
  lastList = Date.now();
  $("#artifacts").textContent =
    data.latest > Number(localStorage.artifactSeen || 0)
      ? "Artifacts •"
      : "Artifacts";
  projects.update(data.projects);
  options("#model", data.models);
  render();
}
async function open() {
  retrySession = false;
  try {
    const entry = await api("entry", { launch, embedded });
    if (!entry.passkey) {
      household = entry.parent;
      if (entry.proof) localStorage.proof = entry.proof;
    } else if (embedded && launch && !localStorage.proof) {
      localStorage.proof = (await api("resume", { launch })).proof;
    }
    if (heatOnly) {
      await api("usage", { status: true });
      $("#gate").hidden = true;
      tracking ??= trackUsage("/usage", { "X-Device": localStorage.proof });
      void tracking.report(() => {
        if (embedded && activityOrigin) parent.postMessage("close-terminal", activityOrigin);
        else location.replace("/");
      });
      return;
    }
    await refresh();
    $("#gate").hidden = true;
    main.hidden = false;
    if (libraryOnly) {
      if (!embedded || chatFiles) browse();
      return;
    }
    splash("idle");
    if (rows.some((r) => r.id === localStorage.last)) select(localStorage.last, false, fromChat);
    else {
      main.classList.remove("closed");
      delete localStorage.last;
    }
  } catch (e) {
    gate();
    if (e.status !== 401) {
      retrySession = true;
      $("#auth").hidden = false;
      $("#auth").textContent = "Retry connection";
      $("#guide").textContent = heatOnly && e.status === 403
        ? "Terminal heat maps are unavailable."
        : "Cannot reach Ice. Check Tailscale, then try again.";
    }
  }
}
async function update() {
  // Keep the selected pane's status current when the PTY pauses in a background tab.
  if (heatOnly) {
    if (busy || !$("#gate").hidden || document.hidden) return;
    busy = true;
    try {
      await api("usage", { status: true });
      lastList = Date.now();
    } catch (e) {
      if (e.status === 401 || e.status === 403) gate();
    } finally {
      busy = false;
    }
    return;
  }
  if (busy || (document.hidden && !current) || main.hidden) return;
  busy = true;
  try {
    await refresh();
  } catch (e) {
    if (e.status === 401) gate();
    else if (Date.now() - lastList > 30000) {
      $("#count").textContent = "Offline · stale list";
      showActivity();
    }
  } finally {
    busy = false;
  }
}
$("#refresh").onclick = update;
function projectPicker() {
  const dialog = $("#create"), input = $("#project"), menu = $("#projectMenu"),
    list = $("#projectOptions"), note = $("#projectNote");
  let names = [], chosen = "Home", active;
  let browsing = false, pressed = false, unsettled = false;

  // Swipe typing and dictation add spaces, capitals and full stops.
  const plain = (text) => text.toLowerCase().replace(/[\s._-]+/g, "");
  function hide() {
    menu.hidden = true;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
  }
  function highlight(option) {
    active?.setAttribute("aria-selected", "false");
    active = option;
    if (!active) return input.removeAttribute("aria-activedescendant");
    active.setAttribute("aria-selected", "true");
    input.setAttribute("aria-activedescendant", active.id);
    active.scrollIntoView({ block: "nearest" });
  }
  function commit(name) {
    input.value = chosen = name;
    unsettled = false;
    input.setCustomValidity("");
    hide();
  }
  function choose(name) {
    commit(name);
    $("#name").focus();
  }
  function reveal() {
    // Never move a row between the touch and its click. The tap would be lost.
    // Leave the scroll position alone while another field is in use.
    const focused = document.activeElement;
    if (!menu.hidden && !pressed && (focused === input || !dialog.contains(focused)))
      menu.scrollIntoView({ block: "nearest" });
  }
  function suggest(keep) {
    // Browse the full roster on focus, then narrow it as the user types.
    const query = plain(input.value);
    const exact = [], prefix = [], other = [];
    for (const name of names) {
      const key = plain(name);
      if (browsing ? name === chosen : key === query) exact.push(name);
      else if (key.startsWith(query)) prefix.push(name);
      else if (key.includes(query)) other.push(name);
    }
    const matches = [...exact, ...prefix, ...other];
    list.replaceChildren(...matches.map((name, index) => {
      const option = el("button", name);
      option.type = "button";
      option.tabIndex = -1;
      option.id = "project-" + index;
      option.setAttribute("role", "option");
      option.onclick = () => choose(name);
      return option;
    }));
    note.textContent = !matches.length ? "No matching projects. Try a shorter name."
      : unsettled ? matches.length + " projects match. Choose one from the list." : "";
    note.hidden = !note.textContent;
    menu.hidden = false;
    input.setAttribute("aria-expanded", "true");
    reveal();
    highlight(list.children[matches.indexOf(keep)] || list.firstElementChild);
  }
  function match() {
    // The most literal reading that fits just one project wins.
    const text = input.value.trim(), lower = text.toLowerCase(), key = plain(text);
    for (const same of [
      (name) => name === text,
      (name) => name.toLowerCase() === lower,
      (name) => plain(name) === key,
      (name) => plain(name).includes(key),
    ]) {
      const found = names.filter(same);
      if (found.length === 1) return found[0];
    }
  }
  function settle() {
    // Once someone leaves, the field must show the project it will use. If the
    // text fits several or none, keep the results open and say what to do.
    if (!input.value.trim()) input.value = chosen;
    const name = match();
    if (name) return commit(name);
    if (unsettled && !menu.hidden) return;
    unsettled = true;
    suggest(active?.textContent);
  }
  // A press can blur the field before its click arrives. Keep the list in place
  // until that click, so it lands on the row or button that was touched.
  dialog.addEventListener("pointerdown", (e) => {
    pressed = e.target !== input && !!e.target.closest("button, input, select, label");
  });
  dialog.addEventListener("pointercancel", () => { pressed = false; });
  // Listen on the document. iOS flashes a whole dialog that handles clicks.
  document.addEventListener("click", (e) => {
    pressed = false;
    if (dialog.open && !$("#projectField").contains(e.target)) settle();
  });
  // Keep the keyboard up while choosing.
  menu.onpointerdown = (e) => e.preventDefault();
  input.onfocus = () => {
    // Mobile Safari positions the caret after focus, undoing select().
    // Keep the current project as a hint until the first edit instead.
    browsing = input.value === chosen;
    if (browsing) {
      input.placeholder = chosen;
      input.value = "";
    }
    suggest();
  };
  input.onclick = () => { if (menu.hidden) suggest(); };
  input.oninput = () => {
    browsing = pressed = unsettled = false;
    input.placeholder = "Find a project";
    input.setCustomValidity("Choose a project from the list.");
    suggest();
  };
  input.onblur = () => { if (!pressed) settle(); };
  input.onkeydown = (e) => {
    // Predictive text can still be composing when Enter or Next is pressed.
    if (e.isComposing && e.key !== "Enter") return;
    if (e.key === "Escape" && !menu.hidden) {
      e.preventDefault();
      hide();
    } else if (e.key === "Enter") {
      e.preventDefault();
      if (menu.hidden) suggest();
      else if (active) choose(active.textContent);
    } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (menu.hidden) suggest();
      else if (active) highlight(e.key === "ArrowDown"
        ? active.nextElementSibling || list.firstElementChild
        : active.previousElementSibling || list.lastElementChild);
    }
  };
  return {
    reveal,
    update(items) {
      if (pressed || names.join("|") === items.join("|")) return;
      names = items;
      if (!menu.hidden) suggest(active?.textContent);
    },
    reset() {
      pressed = false;
      commit(names.includes(chosen) ? chosen : "Home");
    },
  };
}
const projects = projectPicker();
function newSession() {
  $("#problem").textContent = "";
  $("#name").value = "";
  projects.reset();
  $("#create").showModal();
}
$("#start").onclick = $("#new").onclick = newSession;
$("#cancel").onclick = () => $("#create").close();
$("#agent").onchange = () =>
  ($("#modelField").hidden = $("#agent").value !== "local");
$("form").onsubmit = async (e) => {
  e.preventDefault();
  const button = $("form .primary");
  button.disabled = true;
  try {
    const data = await api(
      "create",
      Object.fromEntries(
        ["project", "name", "agent", "model"].map((k) => [k, $("#" + k).value]),
      ),
    );
    $("#create").close();
    await refresh();
    select(data.id);
  } catch (e) {
    if (e.status === 401) gate();
    else
      $("#problem").textContent =
        e.status === 409
          ? "Choose a different name or check the session list."
          : "Could not start. Check the list before retrying.";
  } finally {
    button.disabled = false;
  }
};
function clearDraft() {
  draft.value = "";
  draft.style.height = "";
  $("#file").value = "";
  for (const item of staged) if (item.url) URL.revokeObjectURL(item.url);
  staged = [];
  showAttachments();
  editDraft(false);
}
// Browsers suppress native confirm/prompt inside a cross-origin frame.
function ask(message, initial) {
  if (!embedded)
    return initial === undefined ? confirm(message) : prompt(message, initial);
  const dialog = $("#ask"),
    entry = $("#answer");
  if (dialog.open) return false;
  $("#question").textContent = message;
  entry.hidden = initial === undefined;
  entry.value = initial ?? "";
  dialog.returnValue = "cancel";
  dialog.showModal();
  if (!entry.hidden) entry.focus();
  return new Promise((resolve) =>
    dialog.addEventListener(
      "close",
      () =>
        resolve(
          dialog.returnValue === "ok"
            ? entry.hidden
              ? true
              : entry.value
            : false,
        ),
      { once: true },
    ),
  );
}
function changeAllowed() {
  return (
    !(draft.value || staged.length) ||
    ask("Discard the message you haven’t inserted?")
  );
}
function status(text, ready = false) {
  live = ready;
  $("#state").textContent = text;
  $("#state").className = ready ? "live" : "warning";
  updateSubmit();
}
let removeSelection, removeScroll;
function shutdown() {
  removeScroll?.();
  removeScroll = null;
  removeSelection?.();
  removeSelection = null;
  links.reset();
  generation++;
  clearTimeout(retry);
  if (ws) {
    ws.onclose = null;
    ws.close();
    ws = null;
  }
  if (pending)
    toast("Connection changed. Check the last command before retrying.");
  pending = 0;
  live = false;
  ctrl = alt = false;
  keys();
  term?.dispose();
  term = null;
  fit = null;
  $("#terminal").replaceChildren();
  scrollSteps = queuedSteps = 0;
  copying = false;
  clearTimeout(scrollTimer);
  scrollTimer = null;
  $("#jump").hidden = true;
}
function detach(ended = false) {
  // A previous confirmation warning belongs to the pane we are leaving.
  clearTimeout(toastTimer);
  $("#toast").hidden = true;
  shutdown();
  current = "";
  delete localStorage.last;
  clearDraft();
  $("#title").textContent = "Terminal";
  status("");
  $("#actions").hidden = screen.hidden = true;
  splash(ended ? "ended" : "idle");
  main.classList.remove("closed");
  render();
}
$("#detach").onclick = async () => {
  if (await changeAllowed()) detach();
};
const manager = $("#manageBox");
$("#manage").onclick = () => {
  const r = rows.find((r) => r.id === current);
  if (!r) return;
  $("#which").textContent = r.name + " · " + r.agent;
  manager.showModal();
  for (const action of ["rename", "end"]) {
    $("#" + action).onclick = async () => {
      manager.close();
      const reply = await ask(
        action === "rename"
          ? "Name this session"
          : "End every window and running process in “" +
              r.name +
              "”? Type the session name to confirm.",
        action === "rename" ? r.name : "",
      );
      if (!reply || current !== r.id) return;
      if (action === "end" && reply !== r.name) {
        toast("Name did not match. Session kept.");
        return;
      }
      try {
        if (action === "end") detach();
        const round = generation;
        await api("manage", { id: r.id, action, confirm: r.name, name: reply });
        // A delayed confirmation must not interrupt a new pane or a locked view.
        if (action === "end" && round === generation) splash("ended");
        await refresh();
        if (action === "rename" && current === r.id)
          $("#title").textContent = reply + " · " + r.agent;
      } catch (error) {
        if (error.status === 401) gate();
        else toast("Session changed or name unavailable. Check the session list.");
      }
    };
  }
};
$("#closeManage").onclick = () => manager.close();
function placeMenu() {
  if (phone.matches) $(".input").append($("#menu"));
  else $("#desk header .target").before($("#menu"));
}
placeMenu();
phone.addEventListener("change", placeMenu);
$("#menu").onclick = () => {
  main.classList.toggle("closed");
  update();
  resize();
};
// Keep neighbors stable when attaching changes the roster's activity order.
// A manual choice starts a new cycle in the order displayed in the list.
let swipeOrder = [];
let previousPane = "";
function neighbor(step, preferred) {
  if (!current || submitting || rows.length < 2) return;
  const byId = new Map(rows.map((row) => [row.id, row]));
  const ids = new Set(swipeOrder.filter((id) => byId.has(id)));
  for (const row of rows) ids.add(row.id);
  swipeOrder = [...ids];
  const n = swipeOrder.length;
  const from = swipeOrder.indexOf(current);
  if (from < 0 || n < 2) return;
  const i = preferred !== current && byId.has(preferred)
    ? swipeOrder.indexOf(preferred)
    : (from + step + n) % n;
  const row = byId.get(swipeOrder[i]);
  return {
    title:
      row.name +
      (row.pane !== "0.0" ? " · " + row.pane : "") +
      " · " +
      (i + 1) +
      "/" +
      n,
    open: () => select(row.id, true),
  };
}
function updateSwap() {
  const button = $("#swap");
  const target = neighbor(1, previousPane);
  button.disabled = !target;
  button.title = target ? "Switch to " + target.title : "Switch pane";
  button.setAttribute("aria-label", button.title);
  button.onclick = target?.open ?? null;
}
async function select(id, swiping = false, restoring = false) {
  const r = rows.find((r) => r.id === id);
  if (!r) return;
  if (id !== current) {
    if (!(await changeAllowed())) return;
    if (
      !r.active &&
      r.attached &&
      !(await ask(
        "Selecting this pane also changes the active view in attached tmux clients. Continue?",
      ))
    )
      return;
    shutdown();
    clearDraft();
    if (current) previousPane = current;
    current = id;
    localStorage.last = id;
    attempts = 0;
  }
  if (!swiping) swipeOrder = orderedRows().map((row) => row.id);
  main.classList.toggle("closed", phone.matches);
  $("#title").textContent =
    r.name + (r.pane !== "0.0" ? " · " + r.pane : "") + " · " + r.agent;
  splash(null);
  screen.hidden = $("#actions").hidden = false;
  render();
  if (!live) connect(false, restoring);
  else resize();
}
function retryLater() {
  shutdown();
  if (!current || document.hidden) return;
  status("Reconnecting…");
  retry = setTimeout(
    () => connect(),
    Math.min(10000, 500 * 2 ** attempts++) * (0.9 + 0.2 * Math.random()),
  );
}
let sentGrid;
function size() {
  if (!fit || !screen.clientWidth) return;
  // Size the actual PTY, including shared sessions, to the available screen.
  // Using the desktop's grid here makes the cursor pan beyond the phone edge.
  const dims = fit.proposeDimensions();
  if (!dims || !Number.isFinite(dims.cols) || !Number.isFinite(dims.rows))
    return;
  dims.cols = Math.max(2, Math.min(420, dims.cols));
  dims.rows = Math.max(2, Math.min(140, dims.rows));
  if (term.cols !== dims.cols || term.rows !== dims.rows)
    term.resize(dims.cols, dims.rows);
  // A redundant SIGWINCH repaints tmux and clears an active touch selection.
  // Compare against this client's request, not the shared tmux window size.
  if (live && (sentGrid?.cols !== dims.cols || sentGrid.rows !== dims.rows)) {
    sendJSON(dims);
    sentGrid = dims;
  }
  return dims;
}
const links = setupLinks();
const touch = matchMedia("(pointer:coarse)");
const mobile = () =>
  touch.matches || (phone.matches && navigator.maxTouchPoints > 0);
// Direct typing belongs to xterm. Dictation needs an editable range until
// the keyboard finishes replacing words, so offer a separate draft on demand.
function editDraft(open, focus = true) {
  $("#actions").classList.toggle("drafting", open);
  draft.hidden = $("#insert").hidden = $("#send").hidden = $("#direct").hidden = !open;
  $("#shortcuts").hidden = open;
  $("#preview").hidden = !open || !staged.length;
  if (open) {
    draft.oninput();
    if (focus) draft.focus({ preventScroll: true });
  } else {
    const saved = !!(draft.value || staged.length);
    $("#compose").classList.toggle("saved", saved);
    $("#compose").ariaLabel = saved ? "Resume draft" : "Draft";
  }
}
$("#compose").onclick = () => editDraft(true);
// Capture the chord before xterm can translate it into PTY input.
$("#desk").addEventListener("keydown", (e) => {
  if (!current || e.isComposing || e.defaultPrevented || e.altKey || e.metaKey) return;
  if (e.code !== "Space" || !e.ctrlKey || !e.shiftKey) return;
  e.preventDefault();
  e.stopPropagation();
  if (!e.repeat) editDraft(true);
}, true);
// Older bundles use this control to toggle direct input. Track the new
// single-purpose return to the terminal separately from those past taps.
$("#direct").dataset.use = "term.fold";
function minimizeDraft() {
  editDraft(false);
  term?.focus();
}
$("#direct").onclick = minimizeDraft;
screen.addEventListener("focusin", (e) => {
  if (e.target === term?.textarea && !draft.hidden) editDraft(false);
});
for (const id of ["slash", "dollar"]) {
  const button = $("#" + id);
  button.onpointerdown = (e) => e.preventDefault();
  button.onclick = () => {
    term?.focus();
    // These buttons always insert a literal symbol, even after a modifier.
    if (ctrl || alt) {
      ctrl = alt = false;
      keys();
    }
    write(button.textContent);
  };
}
let frame,
  fullHeight = innerHeight,
  lastWidth = innerWidth;
function keyboard(height) {
  // In the household iframe the layout and visual viewport shrink together.
  if (Math.abs(innerWidth - lastWidth) > 50) fullHeight = innerHeight;
  lastWidth = innerWidth;
  fullHeight = Math.max(fullHeight, innerHeight, height);
  const raised =
    fullHeight - height > Math.min(140, Math.max(85, fullHeight * 0.16));
  const keys = $("#keys");
  if (!keys.hidden && mobile() && !raised) term?.blur();
  keys.hidden = mobile() && !raised;
}
function resize() {
  cancelAnimationFrame(frame);
  frame = requestAnimationFrame(() => {
    const vv = visualViewport, height = vv?.height || innerHeight;
    const resized = document.body.style.getPropertyValue("--height") !== height + "px";
    keyboard(height);
    document.body.style.setProperty("--height", height + "px");
    document.body.style.setProperty("--top", (vv?.offsetTop || 0) + "px");
    if (resized) projects.reveal();
    size();
  });
}
addEventListener("resize", resize);
visualViewport?.addEventListener("resize", resize);
visualViewport?.addEventListener("scroll", resize);
new ResizeObserver(resize).observe(screen);
resize();
function zoom(by) {
  localStorage.font = Math.max(9, Math.min(24, font() + by));
  if (term) {
    term.options.fontSize = font();
    resize();
  }
}
$("#smaller").onclick = () => zoom(-1);
$("#larger").onclick = () => zoom(1);
function sendJSON(data) {
  if (ws?.readyState === 1) ws.send(JSON.stringify(data));
}
function write(text) {
  if (!live || ws?.readyState !== 1 || ws.bufferedAmount > 65536) {
    toast("Waiting for a live connection. Nothing sent.");
    return false;
  }
  if (ctrl && text.length === 1)
    text = String.fromCharCode(text.toUpperCase().charCodeAt(0) & 31);
  if (alt) text = "\x1b" + text;
  if (alt || ctrl) {
    alt = ctrl = false;
    keys();
  }
  ws.send(new TextEncoder().encode(text));
  pending++;
  return true;
}
// Phone keyboards can replace an entire phrase several times during speech.
// Keep the keyboard on its original field so a focus change can't stop the mic.
// Mirror only the new range into Draft, never the helper's earlier contents.
function bindTerminalInput(terminal) {
  const field = terminal.textarea;
  let revision, editStart;
  // Some keyboards omit InputEvent.data. Remember only the offset, so we
  // can recover the inserted text without copying an earlier terminal line.
  field.addEventListener("beforeinput", (e) => {
    editStart = e.inputType.startsWith("insert") ? field.selectionStart : undefined;
  });
  function capture(e) {
    if (draft.hidden) revision = undefined;
    if (terminal !== term || e.target !== field || !mobile()) return;
    const text = e.data ??
      (editStart == null ? "" : field.value.slice(editStart, field.selectionStart));
    editStart = undefined;
    if (!revision) {
      if (e.isComposing || !text) return;
      const replacement = /dictation|replacement/i.test(e.inputType);
      if (!replacement && !/^.{2}/su.test(text)) return;
      if (!field.value.endsWith(text)) return;
      revision = { start: field.value.length - text.length, base: draft.value };
      editDraft(true, false);
    }
    if (e.type === "input") e.stopPropagation();
    const { base } = revision;
    // Some keyboards send each growing hypothesis as a fresh insertion.
    const previous = draft.value.slice(base.length);
    if (text && field.value.endsWith(text)) {
      const start = field.value.length - text.length;
      if (start < revision.start || (previous && text.length > 1 && text.startsWith(previous)))
        revision.start = start;
    }
    const value = base + field.value.slice(revision.start);
    draft.value = value.slice(0, draft.maxLength);
    draft.oninput();
    draft.scrollTop = draft.scrollHeight;
    if (value.length > draft.maxLength) toast("Draft limit reached. Review before sending.");
  }
  terminal.element.addEventListener("input", capture, true);
  terminal.element.addEventListener("compositionend", capture, true);
  field.addEventListener("blur", () => { revision = editStart = undefined; });
  for (const event of ["keydown", "keypress", "keyup"]) {
    terminal.element.addEventListener(event, (e) => {
      if (!revision || draft.hidden) return;
      e.stopPropagation();
      if (event === "keydown" && e.key === "Enter" && !e.isComposing && !e.shiftKey) {
        e.preventDefault();
        if (!e.repeat) {
          draft.focus();
          submitDraft(true);
        }
      }
    }, true);
  }
  terminal.onData((text) => {
    // xterm can also emit a deferred copy of a keyboard edit after keyCode 229.
    if (terminal !== term) return;
    if (mobile() && !draft.hidden && !inserting && !text.startsWith("\x1b")) return;
    write(text);
  });
}
let inserting = false;
async function connect(takeover = false, restoring = false) {
  shutdown();
  if (!current || main.hidden || document.hidden) return;
  const round = generation;
  status("Attaching…");
  try {
    const data = await api("ticket", { id: current, view, takeover });
    if (round !== generation) return;
    term = new Terminal({
      fontSize: font(),
      fontFamily: "ui-monospace, Menlo, monospace",
      cursorBlink: false,
      linkHandler: { activate: links.preview },
      scrollback: 3000,
      allowProposedApi: false,
      theme: {
        background: "#101225",
        foreground: "#f2f2ff",
        cursor: "#b6adff",
      },
    });
    fit = new FitAddon();
    term.loadAddon(fit);
    term.loadAddon(new WebLinksAddon(links.preview));
    links.attach(term);
    term.open($("#terminal"));
    removeScroll = desktopScroll($("#terminal"), scrollBySteps);
    removeSelection = touchSelection(
      term,
      screen,
      scrollBySteps,
      toast,
      neighbor,
    );
    bindTerminalInput(term);
    term.onScroll(() => {
      updateJump();
    });
    const dims = size() || { cols: 80, rows: 24 };
    const socket = (ws = new WebSocket("wss://" + location.host + "/stream"));
    socket.binaryType = "arraybuffer";
    lastSeen = Date.now();
    socket.onopen = () => {
      if (round !== generation) return;
      sendJSON({ ticket: data.ticket, ...dims });
      sentGrid = dims;
    };
    socket.onmessage = (e) => {
      if (round !== generation) return;
      lastSeen = Date.now();
      if (typeof e.data !== "string") {
        // A restored PTY may paint well after the host finished its fade.
        if (restoring) {
          restoring = false;
          term.element.classList.add("restored");
        }
        term.write(new Uint8Array(e.data));
        return;
      }
      const msg = JSON.parse(e.data);
      if (msg.ready) {
        attempts = 0;
        status("Live", true);
        resize();
        if (!mobile() && draft.hidden) term.focus();
      }
      if (msg.ack) pending = Math.max(0, pending - 1);
      if (msg.cols) {
        if (copying && !msg.copying) scrollSteps = 0;
        copying = msg.copying;
        updateJump();
        status(msg.clients > 1 ? "Live · shared" : "Live", live);
        resize();
      }
    };
    socket.onclose = (e) => {
      if (round !== generation) return;
      if (e.code === 4001) {
        gate();
        return;
      }
      if ([4003, 4004].includes(e.code)) {
        detach();
        toast(
          e.code === 4003
            ? "Opened in another view."
            : "Pane changed. Select it again.",
        );
        update();
        return;
      }
      retryLater();
    };
  } catch (e) {
    if (round !== generation) return;
    if (e.status === 401) {
      gate();
      return;
    }
    if (e.status === 409) {
      if (await ask("This pane is open in another BopBop view. Take over?"))
        connect(true);
      else detach();
    } else if (e.status === 410) {
      detach(true);
      update();
    } else retryLater();
  }
}
let scrollSteps = 0,
  queuedSteps = 0,
  scrollTimer,
  copying = false;
function updateJump() {
  $("#jump").hidden =
    !term ||
    !(
      copying ||
      scrollSteps ||
      term.buffer.active.viewportY !== term.buffer.active.baseY
    );
}
function scrollBySteps(steps) {
  if (!live || !steps) return;
  scrollSteps = Math.max(0, scrollSteps + steps);
  queuedSteps += steps;
  updateJump();
  if (!scrollTimer)
    scrollTimer = setTimeout(() => {
      if (queuedSteps && live) sendJSON({ wheel: queuedSteps });
      queuedSteps = 0;
      scrollTimer = null;
    }, 40);
}
$("#jump").onclick = () => {
  clearTimeout(scrollTimer);
  scrollTimer = null;
  let remaining = Math.min(500, Math.max(0, scrollSteps - queuedSteps));
  if (!copying)
    while (remaining > 0) {
      const n = Math.min(100, remaining);
      sendJSON({ wheel: -n });
      remaining -= n;
    }
  sendJSON({ wheel: 0 });
  scrollSteps = queuedSteps = 0;
  copying = false;
  term?.scrollToBottom();
  updateJump();
};

function resume() {
  if (document.hidden) {
    shutdown();
    if (current) status("Paused");
    return;
  }
  if (retrySession) {
    void open();
    return;
  }
  if (main.hidden && !heatOnly) return;
  update();
  if (current && !live) connect();
}
document.addEventListener("visibilitychange", resume);
addEventListener("pagehide", shutdown);
addEventListener("pageshow", (e) => {
  if (e.persisted) resume();
});
addEventListener("online", resume);
setInterval(() => {
  if (document.hidden || !ws) return;
  if (Date.now() - lastSeen > 10000) retryLater();
  else sendJSON({ ping: true });
}, 3500);
setInterval(() => {
  if (current || libraryOnly || library?.open || Date.now() - lastList >= 10000)
    update();
}, 2500);
const arrows = {
  up: ["A", "M12 20V4m-7 7 7-7 7 7"],
  down: ["B", "M12 4v16m-7-7 7 7 7-7"],
  right: ["C", "M4 12h16m-7-7 7 7-7 7"],
  left: ["D", "M20 12H4m7-7-7 7 7 7"],
  shiftLeft: ["1;2D", "M2 13 11 4l9 9h-5v7H7v-7z M43 12H27m7-7-7 7 7 7"],
};
function arrow(direction) {
  const [code, path] = arrows[direction];
  const button = el("button", "", "arrow");
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const shifted = direction === "shiftLeft";
  svg.setAttribute("viewBox", shifted ? "0 0 46 24" : "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  const line = document.createElementNS(svg.namespaceURI, "path");
  line.setAttribute("d", path);
  svg.append(line);
  button.append(svg);
  button.dataset.use = "key." + direction;
  button.setAttribute("aria-label", shifted ? "Shift + Left Arrow" : "Arrow " + direction);
  if (shifted) button.title = "Shift + Left Arrow";
  button.onpointerdown = (e) => e.preventDefault();
  // Navigate a picker without raising the phone keyboard or losing focus.
  button.onclick = () => write("\x1b[" + code);
  return button;
}
$("#compose").before(arrow("up"), arrow("down"));
function keys() {
  const actions = [
    ["Enter", "\r"],
    ["Esc", "\x1b"],
    ["Ctrl"],
    ["Tab", "\t"],
    ["Alt"],
    ["^C", "\x03"],
    ["Copy"],
    ["Paste"],
    ["Prefix", "\x02"],
    ["left"],
    ["right"],
    ["shiftLeft"],
    ["History"],
  ];
  const bar = $("#keys");
  bar.replaceChildren(
    ...actions.map(([label, sequence]) => {
      if (label in arrows) return arrow(label);
      const b = el("button", label === "History" ? "Hist" : label);
      if (label === "History") {
        b.setAttribute("aria-label", label);
        b.title = "Scroll up · Hold the middle mouse button and move up or down for continuous scrolling";
      }
      b.dataset.use = "key." + (label === "^C" ? "stop" : label.toLowerCase());
      if (["Ctrl", "Alt"].includes(label))
        b.ariaPressed = String(label === "Ctrl" ? ctrl : alt);
      b.onpointerdown = (e) => e.preventDefault();
      b.onclick = async () => {
        if (sequence) {
          write(sequence);
          return;
        }
        if (label === "History") {
          scrollBySteps(5);
          return;
        }
        if (label === "Copy") {
          const text = term?.getSelection();
          if (!text) {
            toast("Select text in the terminal first.");
            return;
          }
          try {
            await navigator.clipboard.writeText(text);
            toast("Copied.");
          } catch {
            toast("Clipboard unavailable.");
          }
        } else if (label === "Paste") {
          await pasteClipboard();
        } else {
          if (label === "Ctrl") ctrl = !ctrl;
          else alt = !alt;
          keys();
          term?.focus();
        }
      };
      return b;
    }),
  );
}
keys();
$("#artifacts").onclick = browse;
$("#attach").onclick = () => $("#fileMenu").showModal();
$("#cancelFile").onclick = () => $("#fileMenu").close();
$("#choose").onclick = () => {
  $("#fileMenu").close();
  $("#file").click();
};
$("#recent").onclick = () => {
  $("#fileMenu").close();
  browse();
};
function updateSubmit() {
  const blocked = !live || submitting || (!draft.value && !staged.length) ||
    staged.some((item) => !item.data);
  $("#send").disabled = $("#insert").disabled = blocked;
}

function showAttachments() {
  const count = staged.length;
  const list = $("#attachments");
  $("#preview").hidden = draft.hidden || !count;
  const images = staged.every((item) => item.image);
  $("#caption").textContent = count
    ? count + (images ? " image" : " file") + (count === 1 ? "" : "s")
    : "";
  list.replaceChildren(
    ...staged.map((item, i) => {
      const card = el("div", "", "attachment");
      card.setAttribute("role", "listitem");
      card.title = item.name + " · Artifacts · 30 days unless saved";
      if (item.url) {
        const thumb = el("img", "");
        thumb.src = item.url;
        thumb.alt = item.name;
        card.append(thumb);
      } else {
        const name = el(
          "span",
          item.error
            ? "Failed · " + item.name
            : item.data
              ? item.name
              : "Preparing…",
        );
        card.append(name);
        if (item.error) card.classList.add("failed");
      }
      card.append(el("b", String(i + 1)));
      const remove = el("button", "×", "remove");
      remove.dataset.use = "term.remove";
      remove.setAttribute(
        "aria-label",
        "Remove attachment " + (i + 1) + " " + item.name,
      );
      remove.onpointerdown = (e) => e.preventDefault();
      remove.onclick = () => {
        if (item.url) URL.revokeObjectURL(item.url);
        staged = staged.filter((other) => other !== item);
        showAttachments();
      };
      card.append(remove);
      return card;
    }),
  );
  updateSubmit();
}

// Reserve the position synchronously. Decode one image at a time to keep
// phone memory bounded even if several screenshots arrive in a single paste.
let preparing = Promise.resolve();
function stage(file, ref) {
  if (!file || !current) return;
  const item = {
    name: file.name || "Image",
    image: file.type.startsWith("image/"),
    ref,
  };
  staged = [...staged, item];
  editDraft(true);
  showAttachments();
  const list = $("#attachments");
  list.scrollLeft = list.scrollWidth;
  preparing = preparing.then(async () => {
    if (!staged.includes(item)) return;
    try {
      if (!file.size || file.size > 64 * 1024 ** 2) throw Error();
      item.data = item.image && !ref ? await prepareImage(file) : file;
      if (!staged.includes(item)) return;
      if (item.image) item.url = URL.createObjectURL(item.data);
    } catch {
      if (!staged.includes(item)) return;
      item.error = true;
      item.data = null;
      toast(
        "Remove the failed attachment. Use an image under 20 MB or a file under 64 MB.",
      );
    }
    showAttachments();
    if (item === staged.at(-1)) list.scrollLeft = list.scrollWidth;
  });
}
async function prepareImage(file) {
  if (file.size > 20 * 1024 ** 2) throw Error();
  const img = new Image(),
    src = URL.createObjectURL(file);
  img.src = src;
  try {
    await img.decode();
  } finally {
    URL.revokeObjectURL(src);
  }
  const canvas = document.createElement("canvas");
  const ratio = Math.min(1, 2048 / Math.max(img.width, img.height));
  canvas.width = Math.max(1, Math.round(img.width * ratio));
  canvas.height = Math.max(1, Math.round(img.height * ratio));
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "white";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
  const blob = await new Promise((resolve) =>
    canvas.toBlob(resolve, "image/jpeg", 0.93),
  );
  canvas.width = canvas.height = 0;
  if (!blob || blob.size > 6 * 1024 ** 2) throw Error();
  return blob;
}

$("#file").onchange = (e) => {
  for (const file of e.target.files) stage(file);
  e.target.value = "";
};
function appendPaste(text) {
  const room = draft.maxLength - draft.value.length;
  draft.value += text.slice(0, room);
  editDraft(true);
  if (text.length > room)
    toast("Draft limit reached. Only part of the paste fits.");
}
async function pasteClipboard() {
  const pane = current;
  try {
    const clipboard = navigator.clipboard;
    if (!clipboard.read) {
      const text = await clipboard.readText();
      if (current === pane) appendPaste(text);
      return;
    }
    const items = await clipboard.read();
    const parts = await Promise.all(
      items.map(async (item) => {
        // Representations of one clipboard item describe the same content.
        const type = item.types.find((mime) => mime.startsWith("image/"));
        if (type)
          return new File([await item.getType(type)], "Clipboard image", {
            type,
          });
        if (item.types.includes("text/plain"))
          return (await item.getType("text/plain")).text();
      }),
    );
    if (current !== pane) return;
    if (!parts.some(Boolean)) throw Error();
    for (const part of parts) {
      if (part instanceof File) stage(part);
      else if (part) appendPaste(part);
    }
  } catch {
    if (current !== pane) return;
    editDraft(true);
    toast("Paste into the draft.");
  }
}
main.addEventListener(
  "paste",
  (e) => {
    if (!current || !e.clipboardData) return;
    const incoming = e.clipboardData.files;
    if (!incoming.length && e.target === draft) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    if (incoming.length) {
      for (const file of incoming) stage(file);
    } else {
      appendPaste(e.clipboardData.getData("text/plain"));
      toast("Review and insert the pasted text.");
    }
  },
  true,
);
main.ondragover = (e) => e.preventDefault();
main.ondrop = (e) => {
  e.preventDefault();
  for (const file of e.dataTransfer.files) stage(file);
};
draft.oninput = () => {
  updateSubmit();
  draft.style.height = "auto";
  draft.style.height = Math.min(100, draft.scrollHeight + 2) + "px";
};
let submitting = false;
$("#insert").onclick = () => submitDraft(false);
$("#send").onclick = () => submitDraft(true);
draft.onkeydown = (e) => {
  if (e.isComposing || e.repeat) return;
  if (e.key === "Escape" && !e.altKey && !e.metaKey && !e.ctrlKey && !e.shiftKey) {
    e.preventDefault();
    minimizeDraft();
  } else if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    submitDraft(true);
  }
};
async function submitDraft(send) {
  const selected = generation,
    batch = staged,
    pane = current,
    text = draft.value;
  if (!live || submitting) return;
  if (batch.some((item) => !item.data)) {
    toast(
      batch.some((item) => item.error)
        ? "Remove failed attachments before sending."
        : "Preparing attachments…",
    );
    return;
  }
  if (!batch.length && !text) return;
  submitting = true;
  updateSwap();
  let transferring = 0;
  $("#send").disabled = $("#insert").disabled = true;
  try {
    let input = text.replace(/[\x00-\x09\x0b-\x1f\x7f]/g, "");
    if (
      input.includes("\n") &&
      !(await ask(
        "Insert multiple lines into this terminal? A shell may execute pasted lines.",
      ))
    )
      return;
    const unchanged = () =>
      live &&
      selected === generation &&
      pane === current &&
      !draft.hidden &&
      batch === staged &&
      text === draft.value;
    if (!unchanged()) return;
    const agent = rows.find((r) => r.id === pane)?.agent;
    const instructions = ["claude", "codex"].includes(agent);
    const paths = [];
    // No partial paste. Transfer in order and recheck the draft and pane
    // after each request, including the upload before a file is attached.
    for (const item of batch) {
      transferring++;
      if (item.data instanceof File && !item.ref) {
        item.ref = await files.upload(item.data);
        if (!unchanged()) return;
      }
      const { path } = item.ref
        ? await api("artifacts", {
            action: "attach",
            id: item.ref,
            target: pane,
          })
        : await api("image", item.data, true);
      if (!unchanged()) {
        toast("Target or draft changed. Nothing inserted.");
        return;
      }
      paths.push(
        instructions
          ? (item.image ? "the image at " : "the file at ") + path
          : path,
      );
    }
    transferring = 0;
    if (paths.length)
      input =
        (instructions ? "Read " + paths.join(" and ") : paths.join(" ")) +
        " " +
        input;
    if (new TextEncoder().encode(input).length > 65500) {
      toast("This paste is too large. Send it in smaller groups.");
      return;
    }
    // Respect bracketed-paste mode in the foreground application.
    ctrl = alt = false;
    keys();
    if (ws?.readyState !== 1 || ws.bufferedAmount > 65536) {
      toast("Connection busy. Try inserting again.");
      return;
    }
    if (scrollSteps || copying) $("#jump").click();
    inserting = true;
    try {
      term.paste(input);
    } finally {
      inserting = false;
    }
    if (!batch.length) tracking?.command(input);
    if (send) write("\r");
    clearDraft();
    term?.focus();
    if (!send) toast("Inserted. Press Enter to submit.");
  } catch (e) {
    if (e.status === 401) gate();
    else if (transferring)
      toast(
        "Attachment " +
          transferring +
          " failed. Nothing inserted. Retry or remove it.",
      );
    else toast("Check the terminal before retrying.");
  } finally {
    submitting = false;
    updateSwap();
    updateSubmit();
  }
}
const header = $("#desk header");
let swipe;
header.ontouchstart = (e) => {
  swipe = e.touches.length === 1 ? e.touches[0] : null;
};
header.ontouchcancel = () => {
  swipe = null;
};
header.ontouchend = (e) => {
  if (!swipe) return;
  const end = e.changedTouches[0];
  const dx = end.clientX - swipe.clientX,
    dy = end.clientY - swipe.clientY;
  swipe = null;
  if (Math.abs(dx) > 65 && Math.abs(dx) > 2 * Math.abs(dy)) {
    e.preventDefault();
    neighbor(dx < 0 ? 1 : -1)?.open();
  }
};
// Chat keeps its loading state until the frame can show the workspace,
// an actionable login prompt or an error. Never wait on the pane stream.
open().then(() => {
  if (fromChat) parent.postMessage("terminal-ready", "*");
});
