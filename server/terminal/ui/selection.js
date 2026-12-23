// Quick sideways swipes change panes. Hold or drag slowly to select cells.
// Delegate wrapping, wide characters and the clipboard text to xterm.
export function touchSelection(term, screen, scroll, toast, neighbor) {
  const target = document.querySelector("#swipeTarget");
  const grid = screen.querySelector(".xterm-screen");
  const toolbar = document.querySelector("#selection");
  const start = document.querySelector("#selectionStart");
  const end = document.querySelector("#selectionEnd");
  const button = document.querySelector("#copySelection");
  const abort = new AbortController();
  const opts = { capture: true, passive: false, signal: abort.signal };
  const fallback = document.querySelector("#copyText");
  const output = fallback.querySelector("textarea");
  let gesture, timer, range;

  function clear() {
    clearTimeout(timer);
    gesture = null;
    target.hidden = toolbar.hidden = start.hidden = end.hidden = true;
    if (range) {
      range = null;
      term.clearSelection();
    }
  }

  function cell(x, y) {
    const rect = grid.getBoundingClientRect();
    const col = Math.floor(((x - rect.left) * term.cols) / rect.width);
    const row = Math.floor(((y - rect.top) * term.rows) / rect.height);
    return (
      Math.max(0, Math.min(term.rows - 1, row)) * term.cols +
      Math.max(0, Math.min(term.cols - 1, col))
    );
  }

  function draw(a, b) {
    const { cols, rows } = term;
    const top = term.buffer.active.viewportY;
    const left = Math.min(a, b),
      right = Math.max(a, b);
    range = { left, right };
    term.select(left % cols, top + Math.floor(left / cols), right - left + 1);
    const rect = grid.getBoundingClientRect();
    for (const [handle, index, offset] of [
      [start, left, 0],
      [end, right, 1],
    ]) {
      const x = rect.left + (((index % cols) + offset) * rect.width) / cols;
      const y =
        rect.top + ((Math.floor(index / cols) + offset) * rect.height) / rows;
      handle.style.left = Math.max(10, Math.min(innerWidth - 10, x)) + "px";
      handle.style.top = y + "px";
      handle.hidden = false;
    }
    toolbar.hidden = false;
    const above =
      rect.top +
      (Math.floor(left / cols) * rect.height) / rows -
      toolbar.offsetHeight -
      16;
    toolbar.style.top =
      (above >= rect.top
        ? above
        : Math.min(
            rect.bottom - toolbar.offsetHeight,
            rect.top +
              ((Math.floor(right / cols) + 1) * rect.height) / rows +
              16,
          )) + "px";
    button.disabled = !term.getSelection();
  }

  function hold() {
    const { anchor } = gesture;
    const col = anchor % term.cols;
    const line = term.buffer.active.getLine(
      term.buffer.active.viewportY + Math.floor(anchor / term.cols),
    );
    const word = (i) => /\S/u.test(line?.getCell(i)?.getChars() || "");
    let left = col,
      right = col;
    if (word(col)) {
      while (left > 0 && word(left - 1)) left--;
      while (right < term.cols - 1 && word(right + 1)) right++;
    }
    gesture.selecting = true;
    gesture.wordStart = anchor - col + left;
    gesture.wordEnd = anchor - col + right;
    draw(gesture.wordStart, gesture.wordEnd);
  }

  screen.addEventListener(
    "touchstart",
    (e) => {
      clearTimeout(timer);
      if (e.touches.length !== 1) return clear();
      const { clientX: x, clientY: y } = e.touches[0];
      if (range && (e.target === start || e.target === end)) {
        e.preventDefault();
        e.stopPropagation();
        const first = e.target === start;
        gesture = {
          x,
          y,
          anchor: first ? range.right : range.left,
          handle: first ? range.left : range.right,
          selecting: true,
        };
        return;
      }
      clear();
      gesture = { x, y, anchor: cell(x, y), started: e.timeStamp };
      timer = setTimeout(hold, 420);
    },
    opts,
  );
  screen.addEventListener(
    "touchmove",
    (e) => {
      if (e.touches.length !== 1 || !gesture) return;
      e.preventDefault();
      e.stopPropagation();
      const { clientX: x, clientY: y } = e.touches[0];
      const dx = x - gesture.x,
        dy = y - gesture.y;
      if (!gesture.selecting && !gesture.scrolling) {
        if (Math.hypot(dx, dy) < 8) return;
        clearTimeout(timer);
        if (Math.abs(dx) > Math.abs(dy)) gesture.selecting = true;
        else gesture.scrolling = true;
      }
      if (gesture.scrolling) {
        const step = term.options.fontSize * 2;
        const steps = Math.trunc(dy / step);
        gesture.y += steps * step;
        scroll(steps);
      } else if (gesture.handle !== undefined) {
        const i = gesture.handle,
          rect = grid.getBoundingClientRect();
        const cx =
          rect.left + (((i % term.cols) + 0.5) * rect.width) / term.cols;
        const cy =
          rect.top +
          ((Math.floor(i / term.cols) + 0.5) * rect.height) / term.rows;
        draw(gesture.anchor, cell(cx + dx, cy + dy));
      } else if (gesture.wordStart !== undefined) {
        const i = cell(x, y);
        draw(Math.min(i, gesture.wordStart), Math.max(i, gesture.wordEnd));
      } else {
        // A held word or a handle always stays in selection mode. Only
        // commit to navigation after a deliberate, fast horizontal stroke.
        const threshold = Math.max(100, Math.min(150, grid.clientWidth * 0.3));
        const far =
          Math.abs(dx) >= threshold && Math.abs(dx) > 2 * Math.abs(dy);
        const elapsed = e.timeStamp - gesture.started;
        if (far && (gesture.swipe || elapsed < 380)) {
          gesture.swipe = neighbor(dx < 0 ? 1 : -1);
          if (gesture.swipe) {
            if (range) {
              range = null;
              term.clearSelection();
              toolbar.hidden = start.hidden = end.hidden = true;
            }
            target.textContent =
              dx < 0 ? gesture.swipe.title + " →" : "← " + gesture.swipe.title;
            target.hidden = false;
            return;
          }
        }
        gesture.swipe = null;
        target.hidden = true;
        // Wait briefly so a flick doesn't flash selection handles.
        gesture.lastCell = cell(x, y);
        if (elapsed >= 150) draw(gesture.anchor, gesture.lastCell);
      }
    },
    opts,
  );
  screen.addEventListener(
    "touchend",
    (e) => {
      clearTimeout(timer);
      if (gesture?.selecting || gesture?.scrolling) {
        e.preventDefault();
        e.stopPropagation();
      }
      const swipe = gesture?.swipe;
      if (!swipe && !range && gesture?.lastCell !== undefined)
        draw(gesture.anchor, gesture.lastCell);
      gesture = null;
      target.hidden = true;
      swipe?.open();
    },
    opts,
  );
  screen.addEventListener("touchcancel", clear, opts);
  screen.addEventListener(
    "contextmenu",
    (e) => {
      if (gesture || range) e.preventDefault();
    },
    opts,
  );
  toolbar.addEventListener("pointerdown", (e) => e.preventDefault(), opts);
  toolbar
    .querySelector("#cancelSelection")
    .addEventListener("click", clear, opts);
  button.addEventListener(
    "click",
    async () => {
      const text = term.getSelection();
      if (!text) return clear();
      try {
        await navigator.clipboard.writeText(text);
        if (abort.signal.aborted) return;
        clear();
        toast("Copied.");
      } catch {
        if (abort.signal.aborted) return;
        clear();
        output.value = text;
        fallback.showModal();
        output.focus();
        output.select();
      }
    },
    opts,
  );
  fallback
    .querySelector("button")
    .addEventListener("click", () => fallback.close(), opts);
  fallback.addEventListener(
    "close",
    () => {
      output.value = "";
    },
    opts,
  );
  term.onResize(clear);
  term.onScroll(() => {
    if (range) clear();
  });
  term.onSelectionChange(() => {
    if (range && !term.hasSelection()) clear();
  });
  return () => {
    abort.abort();
    fallback.close();
    output.value = "";
    clear();
  };
}
