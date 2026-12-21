import { Terminal } from "@xterm/xterm";
import { FitAddon } from "@xterm/addon-fit";
import {
  startAuthentication,
  startRegistration,
} from "@simplewebauthn/browser";
import "@xterm/xterm/css/xterm.css";
import "./style.css";

const $ = (s) => document.querySelector(s),
  main = $("main"),
  screen = $("#screen"),
  draft = $("#draft");
const phone = matchMedia("(max-width:740px)");
const launch = location.hash.slice(1);
history.replaceState(null, "", "/");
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
  toastTimer,
  staged,
  shared = false,
  width = 0,
  height = 0;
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
      "X-Device": localStorage.proof || "",
    },
    body: image ? body : JSON.stringify(body),
    signal: AbortSignal.timeout(12000),
  });
  if (!r.ok) throw Object.assign(new Error(), { status: r.status });
  return r.json();
}
function gate() {
  shutdown();
  main.hidden = true;
  $("#gate").hidden = false;
  $("#auth").hidden = false;
  $("#guide").textContent = "Use your passkey to access the terminals on Ice.";
  $("#list").replaceChildren();
  rows = [];
  current = "";
  clearDraft();
  $("#title").textContent = "Terminal";
  $("#create").close();
  $("#manageBox").close();
}
$("#auth").onclick = async () => {
  $("#auth").disabled = true;
  try {
    const data = await api("options", { launch });
    const method = data.register ? startRegistration : startAuthentication;
    const credential = await method({ optionsJSON: data.options });
    localStorage.proof = (
      await api("verify", { ref: data.ref, credential })
    ).proof;
    await open();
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
function render() {
  const list = $("#list"),
    nodes = [];
  const priority = (r) =>
    r.status === "blocked"
      ? 0
      : pins.includes(r.id)
        ? 1
        : r.status === "working"
          ? 2
          : 3;
  for (const r of [...rows].sort(
    (a, b) => priority(a) - priority(b) || b.activity - a.activity,
  )) {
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
    row.onclick = () => select(r.id);
    const pinned = pins.includes(r.id),
      pin = el("button", pinned ? "★" : "☆", pinned ? "pin pinned" : "pin");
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
  rows = data.rows;
  lastList = Date.now();
  options("#project", data.projects);
  options("#model", data.models);
  render();
}
async function open() {
  try {
    await refresh();
    $("#gate").hidden = true;
    main.hidden = false;
    if (rows.some((r) => r.id === localStorage.last)) select(localStorage.last);
    else {
      main.classList.remove("closed");
      delete localStorage.last;
    }
  } catch (e) {
    gate();
    if (e.status !== 401)
      $("#guide").textContent =
        "Cannot reach Ice. Check Tailscale, then try again.";
  }
}
async function update() {
  if (busy || document.hidden || main.hidden) return;
  busy = true;
  try {
    await refresh();
  } catch (e) {
    if (e.status === 401) gate();
    else if (Date.now() - lastList > 30000)
      $("#count").textContent = "Offline · stale list";
  } finally {
    busy = false;
  }
}
$("#refresh").onclick = update;
function newSession() {
  $("#problem").textContent = "";
  $("#name").value = "";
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
  if (staged) URL.revokeObjectURL($("#preview img").src);
  staged = null;
  $("#preview img").removeAttribute("src");
  $("#preview").hidden = true;
}
function changeAllowed() {
  return (
    !(draft.value || staged) ||
    confirm("Discard the message you haven’t inserted?")
  );
}
function status(text, ready = false) {
  live = ready;
  $("#state").textContent = text;
  $("#state").className = ready ? "live" : "warning";
  $("#insert").disabled = !ready;
}
function shutdown() {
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
  $("#jump").hidden = true;
}
function detach() {
  shutdown();
  current = "";
  delete localStorage.last;
  clearDraft();
  $("#title").textContent = "Terminal";
  status("");
  $("#actions").hidden = screen.hidden = true;
  $("#empty").hidden = false;
  main.classList.remove("closed");
  render();
}
$("#detach").onclick = () => {
  if (changeAllowed()) detach();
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
      const reply = prompt(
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
        await api("manage", { id: r.id, action, confirm: r.name, name: reply });
        await refresh();
        if (action === "rename")
          $("#title").textContent = reply + " · " + r.agent;
      } catch {
        toast("Session changed or name unavailable. Check the session list.");
      }
    };
  }
};
$("#closeManage").onclick = () => manager.close();
$("#menu").onclick = () => {
  main.classList.toggle("closed");
  update();
  resize();
};
function select(id) {
  const r = rows.find((r) => r.id === id);
  if (!r) return;
  if (id !== current) {
    if (!changeAllowed()) return;
    if (
      !r.active &&
      r.attached &&
      !confirm(
        "Selecting this pane also changes the active view in attached tmux clients. Continue?",
      )
    )
      return;
    shutdown();
    clearDraft();
    current = id;
    localStorage.last = id;
    attempts = 0;
  }
  main.classList.toggle("closed", phone.matches);
  $("#title").textContent = r.name + " · " + r.agent;
  $("#empty").hidden = true;
  screen.hidden = $("#actions").hidden = false;
  render();
  if (!live) connect();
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
function size() {
  if (!fit || !screen.clientWidth) return;
  $("#terminal").style.width = "100%";
  $("#terminal").style.height = "100%";
  const dims = fit.proposeDimensions();
  if (!dims) return;
  if (shared) {
    const cell = term.element.querySelector(".xterm-screen");
    const w = cell.offsetWidth / term.cols,
      h = cell.offsetHeight / term.rows;
    $("#terminal").style.width = Math.ceil(w * width + 16) + "px";
    $("#terminal").style.height = Math.ceil(h * height) + "px";
    term.resize(width, height);
  } else term.resize(dims.cols, dims.rows);
  if (live) sendJSON(shared ? { cols: width, rows: height } : dims);
  return dims;
}
let frame;
function resize() {
  cancelAnimationFrame(frame);
  frame = requestAnimationFrame(() => {
    const vv = visualViewport;
    document.body.style.setProperty(
      "--height",
      (vv?.height || innerHeight) + "px",
    );
    document.body.style.setProperty("--top", (vv?.offsetTop || 0) + "px");
    size();
  });
}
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
async function connect(takeover = false) {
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
      scrollback: 3000,
      allowProposedApi: false,
      theme: {
        background: "#101225",
        foreground: "#f2f2ff",
        cursor: "#b6adff",
      },
    });
    shared = false;
    fit = new FitAddon();
    term.loadAddon(fit);
    term.open($("#terminal"));
    term.onData(write);
    term.onScroll(() => {
      $("#jump").hidden =
        !term || term.buffer.active.viewportY === term.buffer.active.baseY;
    });
    term.onCursorMove(() => {
      if (!shared || !term || !$("#jump").hidden || !live) return;
      const a = term.buffer.active,
        x = (a.cursorX * $("#terminal").clientWidth) / term.cols,
        y = (a.cursorY * $("#terminal").clientHeight) / term.rows;
      if (
        x < screen.scrollLeft ||
        x + 20 > screen.scrollLeft + screen.clientWidth
      )
        screen.scrollLeft = Math.max(0, x - screen.clientWidth * 0.6);
      if (
        y < screen.scrollTop ||
        y + 26 > screen.scrollTop + screen.clientHeight
      )
        screen.scrollTop = Math.max(0, y - screen.clientHeight * 0.72);
    });
    const dims = size() || { cols: 80, rows: 24 };
    const socket = (ws = new WebSocket("wss://" + location.host + "/stream"));
    socket.binaryType = "arraybuffer";
    lastSeen = Date.now();
    socket.onopen = () => {
      if (round === generation) sendJSON({ ticket: data.ticket, ...dims });
    };
    socket.onmessage = (e) => {
      if (round !== generation) return;
      lastSeen = Date.now();
      if (typeof e.data !== "string") {
        term.write(new Uint8Array(e.data));
        return;
      }
      const msg = JSON.parse(e.data);
      if (msg.ready) {
        attempts = 0;
        status("Live", true);
        if (!phone.matches && !draft.value) term.focus();
      }
      if (msg.ack) pending = Math.max(0, pending - 1);
      if (msg.cols) {
        width = msg.cols;
        height = msg.rows + 1;
        shared = msg.clients > 1;
        status(shared ? "Live · shared " + width + "×" + height : "Live", live);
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
      if (confirm("This pane is open in another BopBop view. Take over?"))
        connect(true);
      else detach();
    } else if (e.status === 410) {
      detach();
      toast("Session ended.");
      update();
    } else retryLater();
  }
}
$("#jump").onclick = () => term?.scrollToBottom();
function resume() {
  if (document.hidden) {
    shutdown();
    if (current) status("Paused");
    return;
  }
  if (main.hidden) return;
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
setInterval(update, 10000);
function keys() {
  const actions = [
    ["Enter", "\r"],
    ["Esc", "\x1b"],
    ["Ctrl"],
    ["Tab", "\t"],
    ["↑", "\x1b[A"],
    ["↓", "\x1b[B"],
    ["←", "\x1b[D"],
    ["→", "\x1b[C"],
    ["Alt"],
    ["^C", "\x03"],
    ["Prefix", "\x02"],
    ["Copy"],
    ["Paste"],
    ["Scroll", "\x02["],
  ];
  const bar = $("#keys"),
    left = bar.scrollLeft;
  bar.replaceChildren(
    ...actions.map(([label, sequence]) => {
      const b = el("button", label);
      if (["Ctrl", "Alt"].includes(label))
        b.ariaPressed = String(label === "Ctrl" ? ctrl : alt);
      b.onpointerdown = (e) => e.preventDefault();
      b.onclick = async () => {
        if (sequence) {
          write(sequence);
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
          try {
            draft.value += await navigator.clipboard.readText();
            draft.focus();
          } catch {
            draft.focus();
            toast("Paste into the message box.");
          }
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
  bar.scrollLeft = left;
}
keys();
$("#attach").onclick = () => $("#file").click();
$("#remove").onclick = () => {
  const text = draft.value;
  clearDraft();
  draft.value = text;
  resize();
};
async function stage(file) {
  if (!file) return;
  const target = current;
  try {
    if (file.size > 20 * 1024 ** 2) throw Error();
    const img = new Image(),
      src = URL.createObjectURL(file);
    img.src = src;
    try {
      await img.decode();
    } finally {
      URL.revokeObjectURL(src);
    }
    const canvas = document.createElement("canvas"),
      ctx = canvas.getContext("2d");
    const ratio = Math.min(1, 2048 / Math.max(img.width, img.height));
    canvas.width = Math.max(1, Math.round(img.width * ratio));
    canvas.height = Math.max(1, Math.round(img.height * ratio));
    ctx.fillStyle = "white";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise((resolve) =>
      canvas.toBlob(resolve, "image/jpeg", 0.93),
    );
    if (target !== current || !blob) return;
    if (staged) URL.revokeObjectURL($("#preview img").src);
    staged = blob;
    $("#preview img").src = URL.createObjectURL(blob);
    $("#caption").textContent =
      "Image · " +
      canvas.width +
      " × " +
      canvas.height +
      " · Ice keeps it for 24h";
    $("#preview").hidden = false;
    resize();
  } catch {
    toast("Choose a supported image under 20 MB.");
  }
}
$("#file").onchange = (e) => stage(e.target.files[0]);
main.addEventListener(
  "paste",
  (e) => {
    if (!current || $("#create").open) return;
    const img = [...e.clipboardData.files].find((f) =>
      f.type.startsWith("image/"),
    );
    const text = e.clipboardData.getData("text/plain");
    if (img || e.target !== draft) {
      e.preventDefault();
      e.stopImmediatePropagation();
      if (img) stage(img);
      else {
        draft.value += text.slice(0, 10000);
        draft.focus();
        toast("Review and insert the pasted text.");
      }
    }
  },
  true,
);
main.ondragover = (e) => e.preventDefault();
main.ondrop = (e) => {
  e.preventDefault();
  if (current) stage(e.dataTransfer.files[0]);
};
draft.oninput = () => {
  draft.style.height = "auto";
  draft.style.height = Math.min(100, draft.scrollHeight + 2) + "px";
};
$("#insert").onclick = async () => {
  const selected = generation,
    img = staged,
    text = draft.value;
  if (!live || (!img && !text)) return;
  $("#insert").disabled = true;
  try {
    let input = text.replace(/[\x00-\x09\x0b-\x1f\x7f]/g, "");
    if (img) {
      const { path } = await api("image", img, true);
      if (selected !== generation || img !== staged || text !== draft.value) {
        toast("Target or draft changed. Nothing inserted.");
        return;
      }
      const agent = rows.find((r) => r.id === current)?.agent;
      input = ["claude", "codex"].includes(agent)
        ? "Read the image at " + path + " " + input
        : path + " " + input;
    }
    if (!live || selected !== generation) return;
    if (
      input.includes("\n") &&
      !confirm(
        "Insert multiple lines into this terminal? A shell may execute pasted lines.",
      )
    )
      return;
    // Respect bracketed-paste mode in the foreground application.
    ctrl = alt = false;
    keys();
    if (ws?.readyState !== 1 || ws.bufferedAmount > 65536) {
      toast("Connection busy. Try inserting again.");
      return;
    }
    term.paste(input);
    clearDraft();
    toast("Inserted. Press Enter to submit.");
  } catch (e) {
    if (e.status === 401) gate();
    else toast("Image transfer failed. Try again.");
  } finally {
    $("#insert").disabled = !live;
  }
};
let swipe;
$("#desk header").ontouchstart = (e) => (swipe = e.touches[0].clientX);
$("#desk header").ontouchend = (e) => {
  const dx = e.changedTouches[0].clientX - swipe,
    available = pins.filter((id) => rows.some((r) => r.id === id));
  if (Math.abs(dx) > 65 && available.length)
    select(
      available[
        (available.indexOf(current) + (dx < 0 ? 1 : -1) + available.length) %
          available.length
      ],
    );
};
open();
