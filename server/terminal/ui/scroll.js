// One step is three history lines or one report to the foreground application.
// Use the same pane-aware path as touch, without changing the user's tmux keys.
export function desktopScroll(grid, scroll) {
  const controller = new AbortController();
  const options = { capture: true, passive: false, signal: controller.signal };
  let partial = 0, drag, frame, releasing;

  // Capture before xterm turns wheel input into a single raw mouse report.
  grid.addEventListener("wheel", (event) => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || !event.deltaY ||
        Math.abs(event.deltaX) > Math.abs(event.deltaY)) return;
    event.preventDefault();
    event.stopPropagation();
    const delta = -event.deltaY;
    if (event.deltaMode !== WheelEvent.DOM_DELTA_PIXEL || Math.abs(delta) >= 50) {
      partial = 0;
      scroll(4 * Math.sign(delta));
      return;
    }
    // Keep sub-step trackpad movement without multiplying each tiny event.
    if (partial * delta < 0) partial = 0;
    partial += delta / 25;
    const steps = Math.trunc(partial);
    partial -= steps;
    if (steps) scroll(steps);
  }, options);

  function stop() {
    if (!drag) return;
    cancelAnimationFrame(frame);
    // Chromium on Linux may paste the primary selection into the focused
    // field during middle release, even when auxclick is cancelled.
    clearTimeout(releasing);
    releasing = setTimeout(() => { releasing = null; }, 0);
    if (grid.hasPointerCapture(drag.id)) grid.releasePointerCapture(drag.id);
    grid.classList.remove("middle-scroll");
    drag = null;
  }
  function tick(now) {
    const elapsed = Math.max(0, Math.min(50, now - drag.time));
    drag.time = now;
    // A small neutral zone lets the user pause without releasing the button.
    // Accelerate with distance while keeping small adjustments precise.
    // Even at full speed a 40ms batch stays below the server's 100 steps.
    const distance = Math.max(0, Math.abs(drag.dy) - 7);
    const speed = Math.min(540, distance * (0.4 + distance / 160));
    drag.fraction += Math.sign(drag.dy) * speed * elapsed / 1000;
    const steps = Math.trunc(drag.fraction);
    drag.fraction -= steps;
    if (steps) scroll(steps);
    frame = requestAnimationFrame(tick);
  }
  grid.addEventListener("pointerdown", (event) => {
    if (event.pointerType !== "mouse" || event.button !== 1) return;
    event.stopPropagation();
    grid.setPointerCapture(event.pointerId);
    drag = { id: event.pointerId, y: event.clientY, dy: 0, fraction: 0, time: performance.now() };
    grid.style.setProperty("--anchor-x", event.clientX + "px");
    grid.style.setProperty("--anchor-y", event.clientY + "px");
    grid.classList.add("middle-scroll");
    frame = requestAnimationFrame(tick);
  }, options);
  grid.addEventListener("pointermove", (event) => {
    if (drag?.id !== event.pointerId) return;
    if (!(event.buttons & 4)) return stop();
    drag.dy = drag.y - event.clientY;
  }, options);
  for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) {
    grid.addEventListener(type, (event) => {
      if (drag?.id === event.pointerId) stop();
    }, options);
  }
  // Suppress middle paste and native autoscroll, including on Linux.
  for (const type of ["mousedown", "mouseup", "auxclick"]) {
    grid.addEventListener(type, (event) => {
      if (event.button !== 1) return;
      event.preventDefault();
      event.stopPropagation();
    }, options);
  }
  window.addEventListener("paste", (event) => {
    if (!drag && !releasing) return;
    event.preventDefault();
    event.stopImmediatePropagation();
  }, options);
  window.addEventListener("blur", stop, options);
  return () => {
    stop();
    clearTimeout(releasing);
    controller.abort();
  };
}
