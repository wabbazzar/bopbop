// Never follow terminal output automatically. Show the actual destination,
// including for OSC 8 where the displayed label can be unrelated to the URL.
function webAddress(text) {
  if (!/^https?:\/\//i.test(text) || /[\s\\\x00-\x1f]/.test(text)) return;
  try {
    const url = new URL(text);
    if (!url.username && !url.password) return url.href;
  } catch {}
}

function recentLinks(term) {
  const buffer = term.buffer.active;
  const found = new Set();
  let line = "";
  for (let i = buffer.length - 1; i >= 0 && found.size < 30; i--) {
    const row = buffer.getLine(i);
    line = row.translateToString(true) + line;
    if (row.isWrapped && i && line.length < 8192) continue;
    for (const [match] of line.matchAll(/https?:\/\/[^\s<>"'`]+/gi)) {
      const url = webAddress(
        match
          .replace(/[.,!?;:\]}]+$/, "")
          .replace(/\)$/, (end) => (match.includes("(") ? end : "")),
      );
      if (url) found.add(url);
    }
    line = "";
  }
  return found;
}

export function setupLinks() {
  const button = document.querySelector("#links");
  const dialog = document.querySelector("#linkBox");
  const list = document.querySelector("#destinations");
  document.querySelector("#closeLinks").onclick = () => dialog.close();
  dialog.onclose = () => list.replaceChildren();
  function show(addresses) {
    list.replaceChildren();
    for (const href of addresses) {
      const a = document.createElement("a");
      a.dataset.use = "term.link";
      a.href = a.textContent = href;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      list.append(a);
    }
    if (!list.childElementCount) {
      const p = document.createElement("p");
      p.textContent =
        "No web links here. Scroll to the agent’s reply and try again.";
      list.append(p);
    }
    dialog.showModal();
    list.scrollTop = 0;
  }
  return {
    attach(term) {
      button.hidden = false;
      button.onclick = () => show(recentLinks(term));
    },
    preview(event, text) {
      const href = webAddress(text);
      if (href) show([href]);
    },
    reset() {
      button.hidden = true;
      button.onclick = null;
      dialog.close();
      list.replaceChildren();
    },
  };
}
