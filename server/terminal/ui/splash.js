import art from "../../../assets/pearl/art/pearl.svg";
import tracks from "../../../assets/pearl/motion.json";

export function playTerminalHop() {
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  if (reduced.matches || document.hidden) return;
  const scene = document.createElement("div");
  scene.id = "terminalHop";
  scene.setAttribute("aria-hidden", "true");
  scene.innerHTML = `
    <div class="hop-prompt">
      <svg viewBox="0 0 48 80" fill="none" stroke="currentColor" stroke-width="11"
        stroke-linecap="round" stroke-linejoin="round"><path d="M8 8l32 32L8 72"/></svg>
      <img src="/bopbop.svg" alt="">
      <span class="hop-cursor"></span>
      <span class="hop-stars"><i>✦</i><i>✧</i><i>✦</i><i>✦</i></span>
    </div>`;
  document.body.append(scene);
  const events = new AbortController();
  const options = { capture: true, signal: events.signal };
  function dismiss() {
    events.abort();
    scene.remove();
  }
  // The underlying pane is live throughout. The first input goes straight to it.
  window.addEventListener("pointerdown", dismiss, options);
  window.addEventListener("keydown", dismiss, options);
  reduced.addEventListener("change", dismiss, options);
  scene.onanimationend = (event) => {
    if (event.target === scene) dismiss();
  };
}

export function setupSplash(phone) {
  const scene = document.querySelector("#empty");
  const bop = scene.querySelector("#bop");
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  // Only the bundled character art enters this SVG. Keep one set of gradient
  // IDs by moving the whole scene between the desk and the phone session list.
  scene.querySelector("#pearl").innerHTML = art;
  const face = scene.querySelector("#pearl-face");
  face.insertAdjacentHTML("beforeend", `
    <g id="pearl-joy" fill="none" stroke="#402043" stroke-width="6" stroke-linecap="round">
      <path d="M-61 -2 Q-47 -23 -33 -2 M33 -2 Q47 -23 61 -2"/>
      <path fill="#56214d" d="M-20 16 Q0 20 20 16 C17 47 -17 47 -20 16Z"/>
    </g>`);

  let reaction, state;
  function smile(happy) {
    clearTimeout(reaction);
    bop.classList.toggle("happy", happy);
    face.dataset.expression = happy ? "happy" : "awake";
    if (happy) reaction = setTimeout(() => smile(false), 1100);
  }
  bop.onclick = () => smile(true);

  const motion = [];
  function animate() {
    for (const animation of motion) animation.cancel();
    motion.length = 0;
    smile(false);
    if (scene.hidden || document.hidden || reduced.matches) return;
    for (const track of tracks) {
      motion.push(bop.querySelector("#" + track.name).animate(track.keys, {
        duration: track.duration,
        direction: track.alternate ? "alternate" : "normal",
        iterations: Infinity,
      }));
    }
  }
  function place() {
    const anchor = document.querySelector(phone.matches ? "#list" : "#screen");
    if (scene.nextElementSibling !== anchor) anchor.before(scene);
    scene.hidden = !state || (phone.matches && state !== "ended");
    animate();
  }
  phone.addEventListener("change", place);
  document.addEventListener("visibilitychange", animate);
  reduced.addEventListener("change", animate);

  return (next) => {
    state = next;
    const ended = state === "ended";
    scene.dataset.ended = String(ended);
    scene.querySelector("#splashTitle").textContent = ended ? "Session ended" : "Ready when you are";
    scene.querySelector("#splashHint").textContent = ended
      ? "Catch you on the next bop!"
      : "Pick a session or start a new one.";
    place();
  };
}
