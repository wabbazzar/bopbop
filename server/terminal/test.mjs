import { chromium, webkit, expect } from "@playwright/test";
import { readFileSync, existsSync, mkdirSync } from "node:fs";
const [origin, tmp] = process.argv.slice(2);
if (!/^https:\/\/localhost:\d+$/.test(origin)) throw Error();
const browser = await chromium.launch({
  args: ["--ignore-certificate-errors"],
});
try {
  const p = await browser.newPage({
    ignoreHTTPSErrors: true,
    viewport: { width: 390, height: 844 },
    hasTouch: true,
  });
  p.setDefaultTimeout(6500);
  // Verify that both wire formats decode to the exact built assets.
  for (const ext of ["js", "css"]) {
    const bytes = readFileSync("build/main." + ext);
    for (const encoding of ["br", "gzip", "identity"]) {
      const res = await p.request.get(origin + "/app." + ext, {
        headers: { "Accept-Encoding": encoding },
      });
      expect(res.headers()["content-encoding"] ?? "identity").toBe(encoding);
      expect((await res.body()).equals(bytes)).toBe(true);
      if (encoding !== "identity")
        expect(Number(res.headers()["content-length"])).toBeLessThan(bytes.length / 2);
    }
  }
  const errors = [];
  const observeErrors = page => page.on("pageerror", e => errors.push(e.message));
  observeErrors(p);
  p.on("response", (r) => {
    if (r.status() >= 400)
      console.log("status", r.status(), new URL(r.url()).pathname);
  });
  const cdp = await p.context().newCDPSession(p);
  await cdp.send("WebAuthn.enable");
  await cdp.send("WebAuthn.addVirtualAuthenticator", {
    options: {
      protocol: "ctap2",
      transport: "internal",
      hasResidentKey: true,
      hasUserVerification: true,
      isUserVerified: true,
      automaticPresenceSimulation: true,
    },
  });
  const click = async (s) => p.locator(s).click();
  const shot = async (name, page = p) => {
    if (process.env.TEST_SHOTS)
      await page.screenshot({
        path: process.env.TEST_SHOTS + "/" + name + ".png",
      });
  };
  const tm = (await import("node:child_process")).execFileSync;
  const cmd = (...args) =>
    tm("tmux", ["-S", tmp + "/tmux", ...args], { encoding: "utf8" }).trim();
  const columns = () =>
    Number(cmd("display-message", "-p", "-t", "workshop", "#{window_width}"));
  const fits = async (frame) => {
    await expect.poll(columns).toBeLessThan(64);
    await expect
      .poll(() =>
        frame
          .locator("#screen")
          .evaluate(
            (s) =>
              s.scrollWidth <= s.clientWidth + 1 &&
              s.querySelector(".xterm-screen").clientWidth <= s.clientWidth,
          ),
      )
      .toBe(true);
    console.log("shared width", columns());
  };
  const pane = async (name) =>
    (await import("node:child_process")).execFileSync(
      "tmux",
      ["-S", tmp + "/tmux", "capture-pane", "-p", "-t", name],
      { encoding: "utf8" },
    );
  // Only retain PTY input during targeted checks. Track grid sizes per connection.
  const recording = new WeakMap();
  const duplicateSizes = [];
  const observeInput = (page) => page.on("websocket", (socket) => {
    if (new URL(socket.url()).pathname !== "/stream") return;
    let lastSize;
    socket.on("framesent", ({ payload }) => {
      if (Buffer.isBuffer(payload)) recording.get(page)?.push(payload.toString());
      else {
        const { cols, rows } = JSON.parse(payload);
        if (!cols) return;
        const size = cols + "x" + rows;
        if (size === lastSize) duplicateSizes.push(size);
        lastSize = size;
      }
    });
  });
  const draftShortcut = async (page) => {
    const draft = page.locator("#draft");
    const helper = page.locator(".xterm-helper-textarea");
    const frames = [];
    recording.set(page, frames);
    await page.keyboard.press("Control+Shift+Space");
    await expect(draft).toBeFocused({ timeout: 2000 });
    await page.keyboard.type("keep this draft");
    await page.keyboard.press("Escape");
    await expect(draft).toBeHidden();
    await expect(helper).toBeFocused();
    await page.keyboard.press("Control+Shift+Space");
    await expect(draft).toBeFocused();
    await expect(draft).toHaveValue("keep this draft");
    await draft.fill("");
    await page.keyboard.press("Escape");
    await expect(helper).toBeFocused();
    // Only a plain Escape pressed back in xterm should reach the PTY.
    await page.keyboard.press("Escape");
    await expect.poll(() => frames).toEqual(["\x1b"]);
    recording.delete(page);
  };
  const dictate = async (page, target) => {
    const helper = page.locator(".xterm-helper-textarea");
    const frames = [];
    recording.set(page, frames);
    await helper.focus();
    const values = await helper.evaluate(async (field, missingData) => {
      // A previous terminal command must never become part of a new draft.
      field.value = "previous input";
      const initial = field.value.length;
      const update = async (inputType, text, start = field.value.length, data = text) => {
        field.setSelectionRange(start, field.value.length);
        field.dispatchEvent(new KeyboardEvent("keydown", {
          key: "Unidentified", keyCode: 229, bubbles: true,
        }));
        const event = { inputType, data, bubbles: true };
        field.dispatchEvent(new InputEvent("beforeinput", event));
        field.setRangeText(text, start, field.value.length, "end");
        field.dispatchEvent(new InputEvent("input", event));
        // Allow xterm's deferred keyCode 229 handler to run between edits.
        await new Promise(resolve => setTimeout(resolve, 0));
        return document.querySelector("#draft").value;
      };
      return [
        await update("insertText", "speech test", initial, missingData ? null : "speech test"),
        await update("insertText", "speech test is growing"),
        await update("insertReplacementText", "speech test revised", initial),
        await update("insertReplacementText", "speech test revised", initial),
        await update("insertReplacementText", "final", initial + "speech test ".length, null),
      ];
    }, page === p);
    expect(frames).toEqual([]);
    expect(values).toEqual([
      "speech test", "speech test is growing", "speech test revised",
      "speech test revised", "speech test final",
    ]);
    await expect(helper).toBeFocused();
    await expect(page.locator("#draft")).toBeVisible();
    expect(await pane(target)).not.toContain("speech test");
    await page.locator("#insert").tap();
    await expect(page.locator("#draft")).toBeHidden();
    await expect(helper).toBeFocused();
    await page.keyboard.type("!");
    await expect.poll(() => pane(target)).toContain("speech test final!");
    expect((await pane(target)).match(/speech test/g)).toHaveLength(1);
    const paste = (text) => frames[0]?.startsWith("\x1b[200~")
      ? "\x1b[200~" + text + "\x1b[201~" : text;
    expect(frames).toEqual([paste("speech test final"), "!"]);
    await page.keyboard.press("Enter");
    await expect.poll(() => frames.at(-1)).toBe("\r");
    frames.length = 0;
    // A marked replacement can start with a single letter. Enter on the
    // still-focused phone keyboard should submit the final phrase just once.
    await helper.evaluate((field) => {
      for (const data of ["I", "I said", "I said it twice", "I said it twice"]) {
        field.setRangeText(data, 0, field.value.length, "end");
        field.dispatchEvent(new InputEvent("input", {
          inputType: "insertReplacementText", data, bubbles: true,
        }));
        if (document.querySelector("#draft").value !== data)
          throw Error("Missing dictation replacement");
      }
    });
    expect(frames).toEqual([]);
    await page.keyboard.press("Enter");
    await expect(page.locator("#draft")).toBeHidden();
    await expect.poll(() => pane(target)).toContain("I said it twice");
    await expect.poll(() => frames.at(-1)).toBe("\r");
    expect(frames).toEqual([paste("I said it twice"), "\r"]);
    recording.delete(page);
  };
  const fixedControls = (phone) => [
    "term.attach", "key.slash", "key.dollar", "key.up", "key.down", "term.compose",
    "term.swap", ...(phone ? ["term.menu"] : []),
  ];
  const checkToolbar = async (frame, phone = true) => {
    const row = frame.locator(".input button:visible");
    await expect(row).toHaveCount(phone ? 8 : 7);
    const buttons = await row.evaluateAll((els) => els.map((b) => ({
      x: b.offsetLeft, y: b.offsetTop, w: b.offsetWidth, h: b.offsetHeight,
      fits: b.scrollWidth <= b.clientWidth + 1, id: b.dataset.use,
    })));
    expect(buttons.map(b => b.id)).toEqual(fixedControls(phone));
    const first = buttons[0];
    for (const [i, b] of buttons.entries()) {
      expect(b.fits).toBe(true);
      expect(b.y).toBe(first.y);
      expect(b.h).toBe(first.h);
      expect(Math.abs(b.w - first.w)).toBeLessThanOrEqual(1);
      if (i) expect(Math.abs(b.x - buttons[i-1].x - buttons[i-1].w - (phone ? 3 : 4))).toBeLessThanOrEqual(1);
    }
  };
  const keyboard = async (page, frame, width, height) => {
    // Let Terminal record the full-height viewport after rotation. If two
    // resizes land in one animation frame it sees only the keyboard height.
    await expect.poll(() => frame.locator("body").evaluate(body =>
      body.style.getPropertyValue("--height") === (visualViewport?.height || innerHeight) + "px",
    )).toBe(true);
    await expect(frame.locator("#keys")).toBeHidden();
    await frame.locator(".xterm-helper-textarea").focus();
    await page.setViewportSize({ width, height: height - 265 });
    const keys = frame.locator("#keys");
    await expect(keys).toBeVisible();
    await expect(keys.locator("button")).toHaveCount(13);
    await checkToolbar(frame);
    await expect(keys.locator('[data-use="key.shiftLeft"] svg')).toHaveCSS("width", "34px");
    for (const [lower, upper] of [["up", "left"], ["down", "right"]]) {
      const box = id => frame.locator(`[data-use="key.${id}"]`).boundingBox();
      const a = await box(lower), b = await box(upper);
      expect(a.x).toBeCloseTo(b.x, 0);
      expect(a.width).toBeCloseTo(b.width, 0);
      expect(a.height).toBe(b.height);
    }
    expect(
      await keys.evaluate(
        (el) =>
          el.scrollWidth === el.clientWidth &&
          el.offsetHeight <= 64 &&
          [...el.children].every(
            (b) => b.scrollWidth <= b.clientWidth && b.offsetHeight >= 24,
          ) &&
          new Set([...el.children].map((b) => b.offsetTop)).size === 2,
      ),
    ).toBe(true);
  };
  const dismiss = async (page, frame, width, height) => {
    await page.setViewportSize({ width, height });
    await expect(frame.locator("#keys")).toBeHidden();
  };
  // Every way to pick a project on a phone, up to a real session in its directory.
  // iOS delivers a tap as pointer and touch events and only later as a click at
  // the same point, if the touched element is still there. Focus can move and the
  // keyboard can close in between. Linux WebKit sends it all at once, so tap()
  // never tests that gap. lateTap() plays the slow order by hand.
  const pickProject = async (page, frame, label) => {
    const field = frame.getByRole("combobox", { name: "Project" });
    const row = name => frame.getByRole("option", { name, exact: true });
    const menu = frame.locator("#projectMenu"), dialog = frame.locator("#create");
    const note = dialog.getByRole("status"), start = dialog.locator(".primary");
    const full = { width: 390, height: 844 }, typing = { width: 390, height: 427 };
    let creates = 0;
    const count = r => { if (new URL(r.url()).pathname === "/create") creates++; };
    page.on("request", count);
    const type = async (text) => {
      await field.tap();
      await page.setViewportSize(typing);
      await expect.poll(() => field.evaluate(() => innerHeight)).toBe(typing.height);
      await page.keyboard.type(text);
    };
    const done = async () => {
      await field.evaluate(input => input.blur());
      await page.setViewportSize(full);
    };
    const lateTap = async (target, after = full) => {
      await expect(target).toBeInViewport({ ratio: 0.95 });
      await target.evaluate((node) => {
        const box = node.getBoundingClientRect();
        const x = box.x + Math.min(40, box.width / 2), y = box.y + box.height / 2;
        const touched = document.elementFromPoint(x, y);
        if (!node.contains(touched)) throw Error("covered before the touch");
        const at = { bubbles: true, cancelable: true, composed: true, clientX: x, clientY: y };
        const finger = { ...at, pointerId: 7, pointerType: "touch", isPrimary: true };
        for (const step of ["down", "up"]) {
          touched.dispatchEvent(new PointerEvent("pointer" + step, finger));
          touched.dispatchEvent(new Event(step === "down" ? "touchstart" : "touchend", at));
        }
        document.activeElement.blur();
        window.lateClick = () => {
          if (document.elementFromPoint(x, y) === touched) touched.click();
        };
      });
      await page.setViewportSize(after);
      await field.evaluate(async () => {
        visualViewport.dispatchEvent(new Event("scroll"));
        await new Promise(resolve => setTimeout(resolve, 120));
        window.lateClick();
      });
    };
    const flows = {
      "tap a result": async () => {
        await type("there");
        await row("bop-there").tap();
        await expect(field).toHaveValue("bop-there");
        await expect(frame.locator("#name")).toBeFocused();
      },
      "blur and keyboard close before the click, one result": async () => {
        await type("there");
        await lateTap(row("bop-there"));
        await expect(field).toHaveValue("bop-there");
        await expect(menu).toBeHidden();
      },
      "blur and keyboard close before the click, another project named in full": async () => {
        await type("bop");
        await lateTap(row("bop-there"));
        await expect(field).toHaveValue("bop-there");
        await expect(menu).toBeHidden();
      },
      "Done on the keyboard, then a result": async () => {
        await type("bo");
        await done();
        await expect(field).toHaveValue("bo");
        await expect(note).toContainText("3 projects match");
        await expect(note).toBeInViewport({ ratio: 0.95 });
        await row("bop-there").tap();
        await expect(field).toHaveValue("bop-there");
        await expect(note).toBeHidden();
      },
      "start with several matches on the smallest phone": async () => {
        await frame.locator("#name").fill("never-started");
        await field.tap();
        await page.setViewportSize({ width: 320, height: 303 });
        await page.keyboard.type("bo");
        await field.evaluate(input => input.blur());
        await expect(note).toBeInViewport({ ratio: 0.95 });
        await start.tap();
        await expect(note).toContainText("3 projects match");
        await expect(note).toBeInViewport({ ratio: 0.95 });
        expect(creates).toBe(0);
      },
      "leave a name with one match": async () => {
        await type("there");
        await done();
        await expect(field).toHaveValue("bop-there");
        await expect(menu).toBeHidden();
      },
      "leave a full name in other capitals": async () => {
        await type("BOP");
        await done();
        await expect(field).toHaveValue("bop");
        await expect(menu).toBeHidden();
      },
      "dictated or swiped words": async () => {
        await type("Bop there. ");
        await expect(row("bop-there")).toBeVisible();
        await page.keyboard.press("Enter");
        await expect(field).toHaveValue("bop-there");
      },
      "a name that matches nothing": async () => {
        await frame.locator("#name").fill("never-started");
        await type("zzz");
        await done();
        await expect(note).toContainText("No matching projects");
        await start.tap();
        await expect(note).toBeInViewport({ ratio: 0.95 });
        await expect(dialog).toBeVisible();
        expect(creates).toBe(0);
      },
      "start in the chosen directory": async () => {
        await dialog.locator("#agent").selectOption("shell");
        await type("bop");
        await lateTap(row("bop-there"));
        await expect(field).toHaveValue("bop-there");
        await frame.locator("#name").fill(label);
        await start.tap();
        await expect(frame.locator("#state")).toContainText("Live");
        expect(cmd("display-message", "-p", "-t", label, "#{pane_current_path}")).toBe(tmp + "/bop-there");
      },
      "start straight from a partial name": async () => {
        await dialog.locator("#agent").selectOption("shell");
        await frame.locator("#name").fill(label + "-direct");
        await type("there");
        await start.scrollIntoViewIfNeeded();
        await lateTap(start, typing);
        await expect(frame.locator("#title")).toContainText(label + "-direct");
        await expect(frame.locator("#state")).toContainText("Live");
        expect(cmd("display-message", "-p", "-t", label + "-direct", "#{pane_current_path}")).toBe(tmp + "/bop-there");
      },
    };
    const failed = [];
    for (const [name, flow] of Object.entries(flows)) {
      try {
        await page.setViewportSize(full);
        if (await dialog.isVisible()) await dialog.locator("#cancel").tap();
        if (!(await frame.locator("aside").isVisible())) await frame.locator("#menu").tap();
        await frame.locator("#new").tap();
        await field.fill("Home");
        await field.press("Enter");
        await expect(field).toHaveValue("Home");
        await flow();
      } catch (e) {
        failed.push(name + ": " + e.message.split("\n").slice(0, 6).join(" | "));
      }
    }
    page.off("request", count);
    for (const name of [label, label + "-direct"])
      try { cmd("kill-session", "-t", name); } catch {}
    expect(failed, "project picker on a phone, " + label).toEqual([]);
    console.log("Project picker passed " + Object.keys(flows).length + " phone flows,", label);
  };
  observeInput(p);
  await p.goto(origin + "/#ticket");
  await click("#auth");
  await expect(p.locator("#list .item")).toHaveCount(2);
  await expect(p.locator("#terminalHop")).toHaveCount(0);
  const cache = tmp + "/sessions.json";
  const saved = readFileSync(cache, "utf8");
  const cookie = (await p.context().cookies()).find(c => c.name === "__Host-terminal");
  expect(saved).not.toContain(cookie.value);
  expect(saved).not.toContain(await p.evaluate(() => localStorage.proof));
  expect(cookie.expires - Date.now()/1000).toBeGreaterThan(43180);
  const restart = await p.request.post(process.argv[4]+"/restart-sessions");
  expect(restart.ok()).toBe(true);
  await p.reload();
  await expect(p.locator("#list .item")).toHaveCount(2);
  await p.route(origin + "/roster", r => r.abort(), {times:1});
  await p.reload();
  await expect(p.locator("#auth")).toHaveText("Retry connection");
  await click("#auth");
  await expect(p.locator("#list .item")).toHaveCount(2);
  console.log("12-hour session cache, fixed expiration, browser reload and network retry passed");
  // Reuse only the disposable test authorization to check WebKit.
  const wk = await webkit.launch();
  try {
    const mobile = await wk.newPage({
      ignoreHTTPSErrors: true,
      storageState: await p.context().storageState(),
      isMobile: true,
      hasTouch: true,
      viewport: { width: 390, height: 844 },
    });
    mobile.setDefaultTimeout(7000);
    expect(columns()).toBe(212);
    for (const name of ["bop", "bop-bop", "bop-there"]) mkdirSync(tmp + "/" + name);
    const picker = await wk.newPage({
      ignoreHTTPSErrors: true,
      storageState: await p.context().storageState(),
      isMobile: true,
      hasTouch: true,
      viewport: { width: 390, height: 844 },
    });
    picker.setDefaultTimeout(4000);
    observeErrors(picker);
    await picker.goto(origin);
    await pickProject(picker, picker, "picker-page");
    await picker.close();
    observeErrors(mobile);
    observeInput(mobile);
    await mobile.goto(origin);
    await mobile.locator("#new").tap();
    const field = mobile.getByRole("combobox", { name: "Project" });
    await expect(field).toHaveValue("Home");
    await field.tap();
    await mobile.keyboard.type("amp");
    const suggestion = mobile.getByRole("listbox").getByRole("option", { name: "sample", exact: true });
    // Resize while editing, including the keyboard on a small phone and a rotation.
    for (const [width, height] of [[390, 579], [568, 320], [320, 568], [320, 303]]) {
      await mobile.setViewportSize({ width, height });
      await expect(field).toHaveValue("amp");
      await expect(field).toBeInViewport({ ratio: 0.95 });
      await expect(suggestion).toBeInViewport({ ratio: 0.95 });
      expect((await suggestion.boundingBox()).height).toBeGreaterThanOrEqual(44);
      await shot(`projects-${width}x${height}`, mobile);
    }
    await suggestion.tap();
    await expect(field).toHaveValue("sample");
    await expect(mobile.locator("#name")).toBeFocused();
    await mobile.setViewportSize({ width: 390, height: 844 });
    await mobile.selectOption("#agent", "shell");
    await mobile.fill("#name", "bye-webkit");
    await mobile.locator("#create .primary").tap();
    await expect(mobile.locator("#state")).toContainText("Live");
    await mobile.locator("#manage").tap();
    mobile.once("dialog", d => d.accept("bye-webkit"));
    await mobile.locator("#end").tap();
    await expect(mobile.locator("#splashTitle")).toHaveText("Session ended");
    await expect(mobile.locator("#list .item")).toHaveCount(2);
    for (const [width, height] of [[390, 844], [568, 320], [320, 568]]) {
      await mobile.setViewportSize({ width, height });
      await expect(mobile.locator("#bop")).toBeInViewport({ ratio: 0.95 });
      await expect(mobile.locator("#new")).toBeInViewport({ ratio: 0.95 });
      await expect(mobile.locator(".row").first()).toBeInViewport();
      await shot(`farewell-${width}x${height}`, mobile);
    }
    await mobile.locator("#bop").tap();
    await expect(mobile.locator("#pearl-face")).toHaveAttribute("data-expression", "happy");
    await shot("farewell-tap", mobile);
    await mobile.locator("#new").tap();
    await expect(mobile.locator("#create")).toBeVisible();
    await mobile.locator("#cancel").tap();
    await mobile.setViewportSize({ width: 390, height: 844 });
    await mobile.locator(".row").filter({ hasText: "workshop" }).click();
    await expect(mobile.locator("#state")).toContainText("Live");
    await expect(mobile.locator("#empty")).toBeHidden();
    await fits(mobile);
    await checkToolbar(mobile);
    // No previous live destination after End. Switch to the next pane and back.
    for (const name of ["atlas", "workshop"]) {
      await expect(mobile.locator("#swap")).toHaveAccessibleName(new RegExp(name));
      await mobile.locator("#swap").tap();
      await expect(mobile.locator("#title")).toContainText(name);
      await expect(mobile.locator("#state")).toContainText("Live");
    }
    await fits(mobile);
    await mobile.getByRole("button", {name: "Arrow down"}).tap();
    await mobile.getByRole("button", {name: "Arrow up"}).tap();
    await expect.poll(() => pane("workshop")).toContain("^[[B^[[A");
    await expect(mobile.locator(".xterm-helper-textarea")).not.toBeFocused();
    await mobile.locator(".xterm-screen").tap();
    await expect(mobile.locator("#draft")).toBeHidden();
    await expect(mobile.locator(".xterm-helper-textarea")).toBeFocused();
    await draftShortcut(mobile);
    await mobile.locator("#slash").tap();
    await mobile.locator("#dollar").tap();
    await mobile.keyboard.type("native");
    await expect.poll(() => pane("workshop")).toContain("/$native");
    await mobile.keyboard.press("Enter");
    await dictate(mobile, "workshop");
    await mobile.locator("#compose").tap();
    await expect(mobile.locator("#draft")).toBeFocused();
    await mobile
      .locator("#draft")
      .fill(
        "webkit shared session wraps this complete line of text without moving sideways or hiding its ending",
      );

    const sample = await mobile.screenshot();
    await mobile
      .locator("#file")
      .setInputFiles(
        ["one.png", "two.png"].map((name) => ({
          name,
          mimeType: "image/png",
          buffer: sample,
        })),
      );
    await expect(mobile.locator("#preview img")).toHaveCount(2);
    await mobile.locator("#preview .remove").first().tap();
    await mobile.locator("#preview .remove").tap();
    await expect(mobile.locator("#preview")).toBeHidden();
    await mobile.locator("#insert").click();
    await expect(mobile.locator(".xterm-rows")).toContainText("webkit");
    await expect(mobile.locator(".xterm-rows")).toContainText("ending");
    // Let the cleared multiline draft give its rows back to the terminal.
    await mobile.evaluate(
      () =>
        new Promise((resolve) =>
          requestAnimationFrame(() =>
            requestAnimationFrame(() => requestAnimationFrame(resolve)),
          ),
        ),
    );
    await mobile
      .locator(".xterm-rows > div")
      .filter({ hasText: "webkit" })
      .first()
      .evaluate((row) => {
        const box = row.getBoundingClientRect();
        for (const [type, x] of [
          ["touchstart", 8],
          ["touchmove", 65],
          ["touchend", 0],
        ]) {
          const e = new Event(type, { bubbles: true, cancelable: true });
          Object.defineProperty(e, "touches", {
            value: x ? [{ clientX: box.x + x, clientY: box.y + 5 }] : [],
          });
          row.dispatchEvent(e);
        }
      });
    await expect(mobile.locator("#copySelection")).toBeVisible();
    await expect(mobile.locator("#copySelection")).toBeEnabled();
    await mobile.locator("#cancelSelection").tap();
    await expect(mobile.locator("#selection")).toBeHidden();
    await keyboard(mobile, mobile, 390, 844);
    await mobile.getByRole("button", { name: "Shift + Left Arrow" }).tap();
    await expect.poll(() => pane("workshop")).toContain("^[[1;2D");
    await expect(mobile.locator(".xterm-helper-textarea")).toBeFocused();
    await mobile.locator("#keys button:first-child").click();
    await dismiss(mobile, mobile, 390, 844);
    await mobile.setViewportSize({ width: 320, height: 568 });
    await keyboard(mobile, mobile, 320, 568);
    await dismiss(mobile, mobile, 320, 568);

    await expect.poll(columns).toBeLessThan(44);
    await fits(mobile);
    await mobile.setViewportSize({ width: 390, height: 844 });
    await expect.poll(columns).toBeGreaterThan(43);
    const before = columns();
    await mobile.locator("#larger").click();
    await expect.poll(columns).toBeLessThan(before);
    await mobile.setViewportSize({ width: 716, height: 390 });
    await expect.poll(columns).toBeGreaterThan(64);
    await mobile.setViewportSize({ width: 390, height: 844 });
    await expect.poll(columns).toBeLessThan(60);
    await mobile.locator("#compose").tap();
    await mobile.locator("#draft").fill("webkit restored");
    await mobile.locator("#insert").click();
    await expect(mobile.locator(".xterm-rows")).toContainText(
      "webkit restored",
    );
    await mobile.reload();
    await expect(mobile.locator(".xterm-rows")).toContainText("webkit");
    if (process.env.TEST_SHOTS)
      await mobile.screenshot({ path: process.env.TEST_SHOTS + "/webkit.png" });
    await mobile.locator("#screen").evaluate((screen) => {
      for (const [type, x] of [
        ["touchstart", 320],
        ["touchmove", 64],
        ["touchend", 0],
      ]) {
        const event = new Event(type, { bubbles: true, cancelable: true });
        Object.defineProperty(event, "touches", {
          value: x ? [{ clientX: x, clientY: 180 }] : [],
        });
        screen.dispatchEvent(event);
      }
    });
    await expect(mobile.locator("#title")).toContainText("atlas");
    await expect(mobile.locator("#state")).toContainText("Live");
    console.log("WebKit terminal input, restoration and side swipe passed");
  } finally {
    await wk.close();
  }
  await expect.poll(columns).toBe(212);
  const desktop = await browser.newPage({
    ignoreHTTPSErrors: true,
    viewport: { width: 1350, height: 850 },
    storageState: await p.context().storageState(),
  });
  observeErrors(desktop);
  observeInput(desktop);
  await desktop.goto(origin);
  await expect(desktop.locator("#splashTitle")).toHaveText("Ready when you are");
  await expect(desktop.locator("#bop")).toBeInViewport({ ratio: 0.95 });
  await shot("welcome-desktop", desktop);
  await desktop.locator("#start").click();
  const project = desktop.getByRole("combobox", { name: "Project" });
  const options = desktop.getByRole("listbox").getByRole("option");
  await desktop.fill("#name", "picker-check");
  await project.click();
  await desktop.keyboard.type("SaM");
  await expect(options).toHaveText(["sample"]);
  // Change the real roster while editing. A prefix beats an alphabetically earlier substring.
  mkdirSync(tmp + "/demo-sample");
  await desktop.locator("#refresh").evaluate(button => button.onclick());
  await expect(project).toHaveValue("SaM");
  await expect(options).toHaveText(["sample", "demo-sample"]);
  await shot("projects-desktop", desktop);
  await project.press("ArrowDown");
  await expect(options.last()).toHaveAttribute("aria-selected", "true");
  await project.press("ArrowUp");
  await expect(options.first()).toHaveAttribute("aria-selected", "true");
  await project.press("Escape");
  await expect(project).toHaveAttribute("aria-expanded", "false");
  await expect(desktop.locator("#create")).toBeVisible();
  await project.fill("../missing");
  await expect(desktop.locator("#create").getByRole("status")).toContainText("No matching projects");
  await desktop.locator("#create form").evaluate(form => form.requestSubmit());
  await expect(project).toBeFocused();
  expect(await project.evaluate(el => el.validity.valid)).toBe(false);
  await project.fill("sam");
  await project.press("ArrowDown");
  await project.press("Enter");
  await expect(project).toHaveValue("demo-sample");
  await expect(desktop.locator("#name")).toBeFocused();
  await expect(desktop.locator("#name")).toHaveValue("picker-check");
  await project.fill("sam");
  await options.first().click();
  await expect(project).toHaveValue("sample");
  await expect(desktop.locator("#name")).toBeFocused();
  // Tab away from an unfinished name, then finish it.
  await project.fill("sam");
  await project.press("Tab");
  await expect(desktop.locator("#create").getByRole("status")).toContainText("2 projects match");
  await project.fill("Demo Sample");
  await desktop.locator("#name").click();
  await expect(project).toHaveValue("demo-sample");
  await expect(options.first()).toBeHidden();
  await desktop.locator("#cancel").click();
  await desktop.locator(".row").filter({ hasText: "workshop" }).click();
  await expect(desktop.locator("#state")).toContainText("Live");
  await expect(desktop.locator("#keys")).toBeVisible();
  await expect(desktop.locator("#draft")).toBeHidden();
  await expect(desktop.locator(".xterm-helper-textarea")).toBeFocused();
  await draftShortcut(desktop);
  await checkToolbar(desktop, false);
  const bar = desktop.locator("#actions button:visible");
  await expect(bar).toHaveCount(20);
  expect(await bar.evaluateAll(buttons => new Set(buttons.map(b=>b.offsetTop)).size)).toBe(1);
  if (process.env.TEST_SHOTS)
    await desktop.screenshot({ path: process.env.TEST_SHOTS + "/desktop.png" });
  for (const width of [1319, 1100, 960, 768]) {
    await desktop.setViewportSize({width, height: 800});
    await checkToolbar(desktop, false);
    expect(await bar.evaluateAll(buttons => buttons.every(b => b.scrollWidth <= b.clientWidth + 1))).toBe(true);
  }
  // Restrict this browser's roster without ending either real fixture pane.
  await desktop.route(origin + "/roster", async route => {
    const response = await route.fetch();
    const json = await response.json();
    json.rows = json.rows.filter(row => row.name === "workshop");
    await route.fulfill({ response, json });
  });
  await desktop.locator("#refresh").click();
  await expect(desktop.locator("#list .item")).toHaveCount(1);
  await expect(desktop.locator("#swap")).toBeDisabled();
  await desktop.unroute(origin + "/roster");
  await desktop.locator("#detach").click();
  await expect(desktop.locator("#empty")).toBeVisible();
  await expect(desktop.locator("#splashTitle")).not.toHaveText("Session ended");
  // A confirmed request can still lose a race with another client.
  await expect.poll(columns).toBe(212);
  await desktop.locator(".row").filter({ hasText: "workshop" }).click();
  await expect(desktop.locator("#state")).toContainText("Live");
  await desktop.route(origin + "/manage", r => r.fulfill({ status: 409 }), { times: 1 });
  await desktop.locator("#manage").click();
  desktop.once("dialog", d => d.accept("workshop"));
  await desktop.locator("#end").click();
  await expect(desktop.locator("#toast")).toContainText("Session changed");
  await expect(desktop.locator("#splashTitle")).not.toHaveText("Session ended");
  await desktop.close();
  await shot("list");
  await p.locator(".row").filter({ hasText: "atlas" }).click();
  await expect(p.locator("#state")).toContainText("Live");
  const icon = p.locator('link[rel="icon"]');
  await expect(icon).toHaveJSProperty("href", origin + "/bopbop.svg");
  cmd("set-option", "-p", "-t", "atlas", "@bopbop_worker", String(process.pid));
  await expect(icon).toHaveJSProperty("href", origin + "/bopbop-busy.svg");
  cmd("set-option", "-pu", "-t", "atlas", "@bopbop_worker");
  await expect(icon).toHaveJSProperty("href", origin + "/bopbop.svg");
  await p.locator(".xterm-screen").tap();
  await expect(p.locator(".xterm-helper-textarea")).toBeFocused();
  await keyboard(p, p, 390, 844);
  await shot("keyboard");
  await dictate(p, "atlas");
  await click("#compose");
  await p.locator("#draft").evaluate((el) => {
    for (const text of [
      "h",
      "hello",
      "hello private",
      "hello private shell",
      "hello private shell",
    ]) {
      el.setRangeText(text, 0, el.value.length, "end");
      el.dispatchEvent(
        new InputEvent("input", {
          inputType: "insertReplacementText",
          data: text,
          bubbles: true,
        }),
      );
    }
  });
  expect(await pane("atlas")).not.toContain("hello");
  await p.getByRole("button", {name: "Minimize draft"}).tap();
  await expect(p.locator("#compose")).toHaveAccessibleName("Resume draft");
  await click("#compose");
  await expect(p.locator("#draft")).toHaveValue("hello private shell");
  await click("#send");
  await expect(p.locator("#draft")).toBeHidden();
  await expect.poll(() => pane("atlas")).toContain("hello private shell");
  await expect(p.locator(".xterm-rows")).toContainText("hello private shell");
  await dismiss(p, p, 390, 844);
  // Wait for cat to echo the submitted line before measuring the drag target.
  const lines = p.locator(".xterm-rows > div").filter({ hasText: "hello private shell" });
  await expect(lines).toHaveCount(2);
  await shot("mobile");
  const line = lines.last();
  const rowBox = await line.boundingBox();
  const charWidth =
    rowBox.width /
    Number(cmd("display-message", "-p", "-t", "atlas", "#{pane_width}"));
  const point = (i) => ({
    x: rowBox.x + charWidth * (i + 0.5),
    y: rowBox.y + rowBox.height / 2,
  });
  const drag = (type, pt) =>
    cdp.send("Input.dispatchTouchEvent", {
      type: "touch" + type,
      touchPoints: pt ? [pt] : [],
    });
  await p.evaluate(() => {
    Object.defineProperty(navigator.clipboard, "writeText", {
      configurable: true,
      value: async (text) => {
        window.selectedCopy = text;
      },
    });
  });
  await drag("Start", point(2));
  await expect(p.locator("#copySelection")).toBeVisible();
  // A layout notification without a grid change must leave the selection intact.
  await p.evaluate(() => new Promise(resolve => {
    dispatchEvent(new Event("resize"));
    requestAnimationFrame(() => requestAnimationFrame(() => resolve()));
  }));
  await drag("End");
  await p.locator("#copySelection").tap();
  await expect.poll(() => p.evaluate(() => window.selectedCopy)).toBe("hello");
  expect(duplicateSizes).toEqual([]);
  await drag("Start", point(0));
  await drag("Move", point(6));
  await drag("Move", point(12));
  await drag("End");
  await expect(p.locator("#selection")).toBeVisible();
  const grip = await p.locator("#selectionEnd").boundingBox();
  const gripCenter = {
    x: grip.x + grip.width / 2,
    y: grip.y + grip.height / 2,
  };
  await drag("Start", gripCenter);
  await drag("Move", { x: gripCenter.x + charWidth * 6, y: gripCenter.y });
  await drag("End");
  await shot("highlight");
  await p.locator("#copySelection").tap();
  await expect
    .poll(() => p.evaluate(() => window.selectedCopy))
    .toBe("hello private shell");
  await p.evaluate(
    () =>
      Object.defineProperty(navigator.clipboard, "writeText", {
        configurable: true,
        value: async () => {
          throw Error("denied");
        },
      }) && true,
  );
  await drag("Start", point(8));
  await expect(p.locator("#copySelection")).toBeVisible();
  await drag("End");
  await p.locator("#copySelection").tap();
  await expect(p.locator("#copyText textarea")).toHaveValue("private");
  await p.locator("#copyText button").tap();
  await expect(p.locator("#copyText textarea")).toHaveValue("");
  await p.evaluate(() => delete navigator.clipboard.writeText);
  console.log("Long press, drag, handle adjustment and clipboard text passed");
  const identity = () =>
    cmd("display-message", "-p", "-t", "atlas", "#{pane_pid} #{pane_id}");
  const initial = identity();
  await expect
    .poll(
      async () => (await pane("atlas")).match(/hello private shell/g)?.length,
    )
    .toBe(2);
  for (let i = 0; i < 3; i++) {
    const start = Date.now();
    cmd("detach-client", "-s", "atlas");
    await expect
      .poll(() =>
        cmd("display-message", "-p", "-t", "atlas", "#{session_attached}"),
      )
      .toBe("1");
    await expect(p.locator("#state")).toContainText("Live");
    console.log("Local reattach ms", Date.now() - start);
    expect(identity()).toBe(initial);
  }
  expect((await pane("atlas")).match(/hello private shell/g).length).toBe(2);
  expect(await pane("workshop")).not.toContain("hello private shell");
  // Reconnect must neither replay dictated input nor install a second writer.
  expect((await pane("atlas")).match(/I said it twice/g)).toHaveLength(2);
  await p.locator(".xterm-helper-textarea").focus();
  await p.keyboard.type("rejoined");
  await expect.poll(() => pane("atlas")).toContain("rejoined");
  expect((await pane("atlas")).match(/rejoined/g)).toHaveLength(1);
  await p.keyboard.press("Enter");
  await expect.poll(async () => (await pane("atlas")).match(/rejoined/g)?.length).toBe(2);
  await expect(p.locator("#draft")).toBeHidden();
  await p.setViewportSize({ width: 320, height: 568 });
  await shot("narrow");
  await keyboard(p, p, 320, 568);
  await shot("smallkeys");
  await dismiss(p, p, 320, 568);
  await p.setViewportSize({ width: 390, height: 844 });
  const pasteImages = async (frame, groups) =>
    frame.locator("#screen").evaluate((draft, groups) => {
      for (const colors of groups) {
        const dt = new DataTransfer();
        for (const color of colors) {
          const canvas = document.createElement("canvas");
          canvas.width = 120;
          canvas.height = 100;
          const ctx = canvas.getContext("2d");
          ctx.fillStyle = color;
          ctx.fillRect(0, 0, 120, 100);
          const bytes = Uint8Array.from(
            atob(canvas.toDataURL().split(",")[1]),
            (c) => c.charCodeAt(0),
          );
          dt.items.add(
            new File([bytes], color + ".png", { type: "image/png" }),
          );
        }
        draft.dispatchEvent(
          new ClipboardEvent("paste", {
            bubbles: true,
            cancelable: true,
            clipboardData: dt,
          }),
        );
      }
    }, groups);
  await click("#compose");
  await p.locator("#draft").fill("describe this");
  await pasteImages(p, [["red", "green"], ["blue"]]);
  await expect(p.locator("#preview img")).toHaveCount(3);
  await expect(p.locator("#caption")).toHaveText("3 images");
  await p.getByRole("button", { name: "Remove attachment 2 green.png" }).tap();
  await expect(p.locator("#draft")).toHaveValue("describe this");
  await expect(p.locator("#preview img")).toHaveCount(2);
  await expect(p.locator("#caption")).toHaveText("2 images");
  await shot("multi-paste");
  let attempts = 0;
  await p.route("**/image", (route) =>
    ++attempts === 2 ? route.abort() : route.continue(),
  );
  await click("#send");
  await expect(p.locator("#toast")).toContainText("Attachment 2 failed");
  await expect(p.locator("#preview img")).toHaveCount(2);
  await expect(p.locator("#draft")).toHaveValue("describe this");
  expect(await pane("atlas")).not.toContain("/images/");
  await p.unroute("**/image");
  const imagePaths = [];
  p.on("response", async (r) => {
    if (new URL(r.url()).pathname === "/image" && r.ok())
      imagePaths.push((await r.json()).path);
  });
  await click("#insert");
  await expect
    .poll(async () => (await pane("atlas")).replaceAll("\n", ""))
    .toContain("describe this");
  await expect(p.locator("#preview")).toBeHidden();
  await expect.poll(() => imagePaths.length).toBe(2);
  const pasted = (await pane("atlas")).replaceAll("\n", "");
  expect(pasted).toContain(imagePaths.join(" ") + " describe this");
  const colors = [];
  for (const path of imagePaths) {
    expect(existsSync(path)).toBeTruthy();
    const png = readFileSync(path);
    expect(png.subarray(1, 4).toString()).toBe("PNG");
    colors.push(
      await p.evaluate(async (bytes) => {
        const img = new Image();
        img.src = URL.createObjectURL(
          new Blob([Uint8Array.from(atob(bytes), (c) => c.charCodeAt(0))], {
            type: "image/png",
          }),
        );
        await img.decode();
        URL.revokeObjectURL(img.src);
        const ctx = document.createElement("canvas").getContext("2d");
        ctx.drawImage(img, 0, 0);
        const pixel = ctx.getImageData(0, 0, 1, 1).data;
        return pixel[0] > 240 ? "red" : pixel[2] > 240 ? "blue" : "other";
      }, png.toString("base64")),
    );
  }
  expect(colors).toEqual(["red", "blue"]);
  console.log(
    "Multiple pastes, individual removal and ordered tmux delivery passed",
  );
  await p.locator(".xterm-helper-textarea").press("Enter");
  await click("#attach");
  await click("#recent");
  await expect(p.locator(".art-open")).toHaveCount(2);
  await p.locator(".art-open").first().click();
  await expect(p.locator(".art-preview img")).toBeVisible();
  await p.getByRole("button", { name: "Attach to terminal" }).click();
  await expect(p.locator("#preview")).toBeVisible();
  await click("#preview .remove");
  await p.locator("#file").setInputFiles({
    name: "Quarterly report.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("package"),
  });
  await expect(p.locator("#attachments")).toContainText("Quarterly report.txt");
  await click("#insert");
  await expect.poll(() => pane("atlas")).toContain("transfers/");
  await p.locator(".xterm-helper-textarea").press("Enter");
  await click("#attach");
  await click("#recent");
  await expect(p.locator(".art-open")).toHaveCount(3);
  await expect(p.locator(".art-kind img")).toHaveCount(2);
  await expect(p.locator(".art-excerpt")).toHaveText("package");
  await shot("private-artifacts");
  await p.locator(".art-close").click();
  const url =
    "https://example.org/reports/today/this-is-a-long-address?filter=latest&view=all";
  await click("#compose");
  await p.locator("#draft").fill(url);
  await click("#send");
  await expect(p.locator(".xterm-rows")).toContainText("view=all");
  await click("#links");
  await shot("links");
  await expect(p.locator("#destinations a")).toHaveCount(1);
  await expect(p.locator("#destinations a")).toHaveAttribute("href", url);
  await expect(p.locator("#destinations a")).toHaveAttribute(
    "rel",
    "noopener noreferrer",
  );
  const popupPage = p.context().waitForEvent("page");
  await p
    .context()
    .route("https://example.org/**", (route) =>
      route.fulfill({ body: "fixture", contentType: "text/html" }),
    );
  await p.locator("#destinations a").tap();
  const popup = await popupPage;
  await popup.waitForLoadState();
  expect(popup.url()).toBe(url);
  expect(await popup.evaluate(() => !window.opener && !document.referrer)).toBe(
    true,
  );
  await popup.close();
  await click("#closeLinks");
  await p.reload();
  await expect(p.locator("#state")).toContainText("Live");
  await expect(p.locator(".xterm-rows")).toContainText("describe this");
  await click("#links");
  await expect(p.locator("#destinations a").first()).toHaveAttribute(
    "href",
    url,
  );
  await click("#closeLinks");
  await p.setViewportSize({ width: 1350, height: 850 });
  await click("#menu");
  await shot("wide");
  const printed = p
    .locator(".xterm-rows > div")
    .filter({ hasText: "https://example.org" })
    .first();
  // Wait for tmux and xterm to finish reflowing the narrow, wrapped URL.
  await expect(printed).toContainText(url);
  await expect
    .poll(async () => {
      const { x, y } = await printed.boundingBox();
      await p.mouse.move(x + 80, y - 10);
      await p.mouse.move(x + 80, y + 6);
      return p.locator(".xterm-cursor-pointer").count();
    })
    .toBe(1);
  await p.mouse.down();
  await p.mouse.up();
  await expect(p.locator("#destinations a")).toHaveAttribute("href", url);
  await click("#closeLinks");
  console.log("Link picker, wrapping, isolated tab and terminal clicks passed");
  await click("#new");
  await p.selectOption("#agent", "bopbop");
  await expect(p.locator("#modelField")).toBeHidden();
  // Press Enter while the keyboard is still composing the word.
  await p.locator("#project").tap();
  await cdp.send("Input.imeSetComposition", { text: "bop-t", selectionStart: 5, selectionEnd: 5 });
  await p.keyboard.press("Enter");
  await expect(p.locator("#project")).toHaveValue("bop-there");
  await expect(p.locator("#name")).toBeFocused();
  await expect(p.locator("#name")).toHaveValue("");
  await p.fill("#project", "sam");
  await p.locator("#project").press("Enter");
  await expect(p.locator("#project")).toHaveValue("sample");
  await p.fill("#name", "fixture-bopbop");
  await click("form .primary");
  await expect(p.locator("#title")).toContainText("fixture-bopbop");
  await expect(p.locator(".xterm-rows")).toContainText(
    /local agent|LOCAL AGENT/,
  );
  expect(
    cmd(
      "display-message",
      "-p",
      "-t",
      "fixture-bopbop",
      "#{pane_current_path}",
    ),
  ).toBe(tmp + "/sample");
  await expect(p.locator("#draft")).toBeHidden();
  await p.locator(".xterm-screen").tap();
  await p.locator("#slash").tap();
  await p.keyboard.type("help");
  await expect(p.locator(".xterm-rows")).toContainText("/help");
  await click("#manage");
  p.once("dialog", (d) => d.accept("fixture-bopbop"));
  await click("#end");
  await expect(p.locator("#list .item")).toHaveCount(2);
  const farewell = p.locator("#splashTitle");
  const face = p.locator("#pearl-face");
  await expect(farewell).toHaveText("Session ended");
  await expect(farewell).toBeVisible();
  await expect(face).toHaveAttribute("data-expression", "awake");
  await shot("farewell-desktop");
  await p.locator("#bop").press("Enter");
  await expect(face).toHaveAttribute("data-expression", "happy");
  await shot("farewell-keyboard");
  await click("#new");
  await p.selectOption("#agent", "local");
  await expect(p.locator("#model")).toBeVisible();
  await shot("new");
  await p.selectOption("#agent", "shell");
  await p.fill("#name", "fixture-shell");
  await p.setViewportSize({ width: 390, height: 844 });
  await click("form .primary");
  await expect(p.locator("#title")).toContainText("fixture-shell");
  await expect(p.locator("#state")).toContainText("Live");
  await expect(p.locator("#empty")).toBeHidden();
  // The roster reorders on attach. A fixed swipe cycle must still reach
  // each pane exactly once, even if none of them is pinned.
  const across = async (left, header = false, cancel = false) => {
    const box = await p
      .locator(header ? "#desk header" : "#screen")
      .boundingBox();
    const pt = (fraction) => ({
      x: box.x + box.width * (left ? 1 - fraction : fraction),
      y: box.y + box.height / 2,
    });
    await drag("Start", pt(0.2));
    for (const amount of [0.28, 0.43, 0.6, 0.8]) await drag("Move", pt(amount));
    if (!header) await expect(p.locator("#swipeTarget")).toBeVisible();
    if (cancel) await shot("swipe-preview");
    await drag(cancel ? "Cancel" : "End");
    await expect(p.locator("#swipeTarget")).toBeHidden();
  };
  const checkPane = async (name) => {
    await expect(p.locator("#title")).toContainText(name);
    await expect(p.locator("#state")).toContainText("Live");
    await expect(p.locator("#selection")).toBeHidden();
  };
  await across(true, false, true);
  await checkPane("fixture-shell");
  const visited = [];
  for (let i = 0; i < 3; i++) {
    const before = await p.locator("#title").textContent();
    await across(true);
    await expect(p.locator("#title")).not.toHaveText(before);
    const name = (await p.locator("#title").textContent()).split(" · ")[0];
    visited.push(name);
    await checkPane(name);
  }
  expect(new Set(visited)).toEqual(
    new Set(["atlas", "workshop", "fixture-shell"]),
  );
  expect(visited[2]).toBe("fixture-shell");
  await across(false);
  await checkPane(visited[1]);
  await across(true, true);
  await checkPane("fixture-shell");
  // With three panes a forward cycle is different from returning to the last pane.
  await p.locator("#swap").tap();
  await checkPane(visited[1]);
  await p.locator("#swap").tap();
  await checkPane("fixture-shell");
  await click("#compose");
  await p.locator("#draft").fill("unsent test");
  p.once("dialog", (d) => d.dismiss());
  await across(false);
  await checkPane("fixture-shell");
  await expect(p.locator("#draft")).toHaveValue("unsent test");
  await click("#direct");
  const discard = p.waitForEvent("dialog");
  p.once("dialog", d => d.dismiss());
  await p.locator("#swap").tap();
  expect((await discard).message()).toContain("Discard");
  await checkPane("fixture-shell");
  await click("#compose");
  await expect(p.locator("#draft")).toHaveValue("unsent test");
  await p.locator("#draft").fill("");
  console.log(
    "Sideways swipe, wrap, reverse, title, cancel and draft protection passed",
  );
  await p.setViewportSize({ width: 1350, height: 850 });
  await click("#menu");
  await p.locator(".xterm-screen").tap();
  await p.keyboard.type("echo fixture-ok");
  await p.keyboard.press("Enter");
  await expect.poll(() => pane("fixture-shell")).toContain("fixture-ok");
  const swipeDown = async () => {
    const b = await p.locator("#screen").boundingBox();
    const touch = (type, offset) =>
      cdp.send("Input.dispatchTouchEvent", {
        type,
        touchPoints:
          type === "touchEnd" ? [] : [{ x: b.x + 100, y: b.y + offset }],
      });
    await touch("touchStart", 60);
    for (let step = 1; step <= 7; step++)
      await touch("touchMove", 60 + step * 30);
    await touch("touchEnd", 0);
    await expect(p.locator("#jump")).toBeVisible();
  };
  const shell = async (text) => {
    await click("#compose");
    await p.locator("#draft").fill(text);
    await p.locator("#draft").press("Enter");
  };
  await shell("seq 1 300");
  await expect
    .poll(() =>
      Number(
        cmd("display-message", "-p", "-t", "fixture-shell", "#{history_size}"),
      ),
    )
    .toBeGreaterThan(20);
  await expect(p.locator(".xterm-rows")).toContainText("300");
  await expect(p.locator("#compose")).toBeVisible();
  const position = () => Number(cmd("display-message", "-p", "-t", "fixture-shell", "#{scroll_position}"));
  const grid = await p.locator(".xterm-screen").boundingBox();
  const x = grid.x + grid.width / 2, y = grid.y + grid.height / 2;
  await p.mouse.move(x, y);
  await p.mouse.wheel(0, -100);
  await expect.poll(position).toBe(12);
  await p.mouse.wheel(0, -100);
  await expect.poll(position).toBe(24);
  await p.mouse.wheel(0, 100);
  await expect.poll(position).toBe(12);
  for (let n = 0; n < 5; n++) await p.mouse.wheel(0, -5);
  await expect.poll(position).toBe(15);
  await p.mouse.wheel(0, 25);
  await expect.poll(position).toBe(12);
  await p.mouse.down({ button: "middle" });
  await expect(p.locator("#terminal")).toHaveClass(/middle-scroll/);
  await p.mouse.move(x, y - 3);
  await p.waitForTimeout(120);
  expect(position()).toBe(12);
  // A long pull should traverse several screens without waiting seconds.
  await p.mouse.move(x, y - 180);
  await expect.poll(position, {timeout: 1000, intervals: [50]}).toBeGreaterThan(155);
  await p.mouse.move(x, y);
  await p.waitForTimeout(150);
  const stopped = position();
  await p.waitForTimeout(150);
  expect(position()).toBe(stopped);
  await p.mouse.move(x, y + 45);
  await expect.poll(position).toBeLessThan(stopped);
  await p.mouse.up({ button: "middle" });
  await expect(p.locator("#terminal")).not.toHaveClass(/middle-scroll/);
  await expect(p.locator("#draft")).toBeHidden();
  await p.waitForTimeout(150);
  const released = position();
  await p.waitForTimeout(150);
  expect(position()).toBe(released);
  await click("#jump");
  await expect.poll(position).toBe(0);
  console.log("Desktop wheel and middle-button speed, reverse and release passed");
  await swipeDown();
  await expect
    .poll(() =>
      cmd("display-message", "-p", "-t", "fixture-shell", "#{pane_mode}"),
    )
    .toBe("copy-mode");
  await expect
    .poll(() =>
      Number(
        cmd(
          "display-message",
          "-p",
          "-t",
          "fixture-shell",
          "#{scroll_position}",
        ),
      ),
    )
    .toBeGreaterThan(0);
  await click("#compose");
  await p.locator("#draft").fill("echo back-live");
  await click("#send");
  await expect.poll(() => pane("fixture-shell")).toContain("back-live");
  await expect
    .poll(() =>
      cmd("display-message", "-p", "-t", "fixture-shell", "#{pane_in_mode}"),
    )
    .toBe("0");
  await shell("python3 " + tmp + "/wheel.py");
  await expect(p.locator(".xterm-rows")).toContainText("agent-ready");
  await p.mouse.move(x, y);
  await p.mouse.wheel(0, -100);
  await expect(p.locator(".xterm-rows")).toContainText("up=4 down=0");
  await p.mouse.wheel(0, 100);
  await expect(p.locator(".xterm-rows")).toContainText("up=4 down=4");
  await expect(p.locator("#jump")).toBeHidden();
  await swipeDown();
  await expect(p.locator(".xterm-rows")).toContainText("earlier-message");
  await click("#jump");
  await expect(p.locator(".xterm-rows")).toContainText("newest-message");
  console.log("Swipe and return passed in shell and alternate-screen app");
  await click("#lock");
  await expect(p.locator("main")).toBeHidden();
  expect(existsSync(cache)).toBe(false);
  await click("#auth");
  await expect(p.locator("#state")).toContainText("Live");
  await click("#manage");
  p.once("dialog", (d) => d.accept("edited"));
  await click("#rename");
  await expect(p.locator("#title")).toContainText("edited");
  await click("#manage");
  p.once("dialog", d => d.dismiss());
  await click("#end");
  await expect(p.locator("#empty")).toBeHidden();
  await click("#manage");
  p.once("dialog", (d) => d.accept("wrong"));
  await click("#end");
  await expect(p.locator("#toast")).toContainText("Session kept");
  expect(cmd("list-sessions", "-F", "#{session_name}")).toContain("edited");
  await expect(p.locator("#empty")).toBeHidden();
  await p.emulateMedia({ reducedMotion: "reduce" });
  await click("#manage");
  p.once("dialog", (d) => d.accept("edited"));
  await click("#end");
  await expect(p.locator("#list .item")).toHaveCount(2);
  await expect(farewell).toHaveText("Session ended");
  await expect(p.locator("#toast")).toBeHidden();
  await p.locator("#bop").press("Space");
  await expect(face).toHaveAttribute("data-expression", "happy");
  expect(await p.locator("#empty").evaluate(el => el.getAnimations({ subtree: true }).length)).toBe(0);
  await shot("farewell-reduced");
  await p.emulateMedia({ reducedMotion: "no-preference" });
  await p.locator(".row").filter({ hasText: "atlas" }).click();
  await expect(p.locator("#state")).toContainText("Live");
  await expect(p.locator("#empty")).toBeHidden();
  await click("#lock");
  const parent = process.argv[4] + "/app";
  await p.setViewportSize({ width: 390, height: 844 });
  // The host crossfades only a usable workspace or an actual unlock prompt.
  const watchEntrance = await p.addInitScript(() => {
    window.entrances = [];
    window.signals = 0;
    addEventListener("message", e => {
      if (e.data === "terminal-ready") window.signals++;
    });
    addEventListener("animationstart", e => {
      if (e.target.matches("main, #terminal .xterm")) {
        window.entrances.push(e.animationName);
        if (e.target.matches(".xterm")) {
          const sample = () => {
            const alpha = +getComputedStyle(e.target).opacity;
            if (alpha > 0 && alpha < 1) window.blended = true;
            else if (alpha === 0) requestAnimationFrame(sample);
          };
          requestAnimationFrame(sample);
        }
      }
    });
  });
  let continueEntry;
  const held = new Promise(resolve => { continueEntry = resolve; });
  await p.route(origin + "/entry", async route => {
    await held;
    await route.continue();
  }, { times: 1 });
  await p.goto(parent);
  const inside = p.frameLocator("iframe");
  const backIcon = inside.locator("main .back-chat img:visible");
  const noCover = () => expect(inside.locator("#terminalHop")).toHaveCount(0);
  await expect(inside.locator("#guide")).toContainText("Checking");
  expect(await p.evaluate(() => window.signals)).toBe(0);
  await noCover();
  await expect(backIcon).toHaveCount(0);
  await expect(inside.locator("#gate")).toHaveCSS("opacity", "1");
  expect(await inside.locator("main").evaluate(() => window.entrances)).toEqual([]);
  continueEntry();
  await expect(inside.locator("#gate .back-chat")).toBeVisible();
  expect(await p.evaluate(() => window.signals)).toBe(1);
  await inside.locator("#auth").click();
  await expect(inside.locator("#list .item")).toHaveCount(2);
  await expect(backIcon).toHaveCount(1);
  await expect(backIcon).toHaveCSS("pointer-events", "none");
  await expect(backIcon).toHaveAttribute("alt", "");
  await backIcon.evaluate(img => img.decode());
  await expect.poll(() => backIcon.evaluate(() => window.entrances)).toContain("workspace-in");
  for (const [width, height] of [[320,568], [1350,850], [390,844]]) {
    await p.setViewportSize({width, height});
    await expect(backIcon).toBeInViewport({ratio: 0.95});
    expect(await backIcon.evaluate(img => img.offsetWidth)).toBeLessThanOrEqual(26);
    const inSession = await inside.locator("#desk").isVisible();
    await expect(inside.locator(inSession ? "#detach" : "#lock")).toBeInViewport({ratio: 0.95});
    await shot("terminal-entry-" + width);
    if (width === 320) {
      if (inSession) await inside.locator("#menu").click();
      await expect(inside.locator("#lock")).toBeInViewport({ratio: 0.95});
      await expect(backIcon).toBeInViewport({ratio: 0.95});
      await shot("terminal-sessions-320");
    }
  }
  // Simulate an iPhone relaunch with the partitioned cookie intact but
  // third-party localStorage gone. The grant alone cannot unlock Terminal.
  const embeddedSession = () => Object.values(JSON.parse(readFileSync(cache, "utf8")).sessions)[0];
  const original = embeddedSession();
  expect(original.login).toBeTruthy();
  await inside.locator("#gate").evaluate(() => delete localStorage.proof);
  await p.emulateMedia({ reducedMotion: "reduce" });
  await p.goto(parent + "?other");
  await expect(inside.locator("#auth")).toBeVisible();
  await expect(inside.locator("#gate .back-chat")).toBeVisible();
  await noCover();
  expect(await inside.locator("#gate").evaluate(el => el.getAnimations().length)).toBe(0);
  expect(embeddedSession()).toEqual(original);
  await p.emulateMedia({ reducedMotion: "no-preference" });
  let releaseTicket;
  const blocked = new Promise(resolve => { releaseTicket = resolve; });
  await p.route(origin + "/ticket", async route => {
    await blocked;
    await route.continue();
  }, { times: 1 });
  await p.goto(parent);
  await expect(inside.locator("#list .item")).toHaveCount(2);
  await noCover();
  // Hold the stream past the host fade. Late text gets its own first paint,
  // without replaying the workspace entrance or blocking the controls.
  await expect(backIcon).toBeVisible();
  await expect(inside.locator("#state")).toContainText("Attaching");
  await p.waitForTimeout(400);
  expect(await p.evaluate(() => window.signals)).toBe(1);
  expect(await backIcon.evaluate(() => window.entrances)).toEqual([]);
  releaseTicket();
  await expect(inside.locator("#state")).toContainText("Live");
  await expect.poll(() => backIcon.evaluate(() => window.blended)).toBe(true);
  await expect(inside.locator("#terminal .xterm")).toHaveCSS("opacity", "1");
  expect(await backIcon.evaluate(() => window.entrances)).toEqual(["pane-in"]);
  await expect(backIcon).toBeVisible();
  expect(embeddedSession().expires).toBe(original.expires);
  expect(embeddedSession().at).toBe(original.at);
  expect(embeddedSession().proof).not.toBe(original.proof);
  const used = await p.locator("iframe").evaluate(frame => new URL(frame.src).hash.slice(1));
  expect(await inside.locator("#gate").evaluate(async (_, launch) => (await fetch("/resume", {
    method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({launch})
  })).status,used)).toBe(401);
  console.log("Embedded device proof restored, separate login and replay rejected, deadline unchanged");
  if (!(await inside.locator("aside").isVisible()))
    await inside.locator("#menu").click();
  // A phone may wake up with a ticket the service has already pruned.
  let tickets = 0;
  p.on("request", r => { if (r.url() === origin + "/ticket") tickets++; });
  await p.route(origin + "/ticket", route => route.fulfill({
    json: {ticket: "stale-test-ticket"}
  }), {times:1});
  await inside.locator(".row").filter({ hasText: "workshop" }).click();
  await expect(inside.locator("#state")).toContainText("Live");
  expect(tickets).toBeGreaterThanOrEqual(2);
  await fits(inside);
  await expect(inside.locator("#desk header .back-chat")).toBeVisible();
  await expect(inside.locator(".input > #menu")).toBeVisible();
  await expect(inside.locator("#desk header #menu")).toHaveCount(0);
  await shot("embedded");
  await pasteImages(inside, [["red"], ["blue"]]);
  await expect(inside.locator("#preview img")).toHaveCount(2);
  await shot("embedded-queue");
  await inside.locator("#desk .back-chat").tap();
  await inside.locator('#ask button[value="cancel"]').tap();
  await expect(inside.locator("#preview img")).toHaveCount(2);
  await inside.locator("#menu").tap();
  await expect(inside.locator("aside")).toBeVisible();
  await inside.locator(".row").filter({ hasText: "workshop" }).click();
  await expect(inside.locator("#preview img")).toHaveCount(2);
  await inside.locator("#preview .remove").first().tap();
  await inside.locator("#preview .remove").tap();
  await keyboard(p, inside, 390, 844);
  await dismiss(p, inside, 390, 844);
  expect(p.url()).toBe(parent);
  const metrics=[];
  p.on("request",r=>{if(r.url().endsWith("/usage"))metrics.push(r.postData())});
  await inside.locator("#dollar").tap();
  await p.keyboard.type("private-input");
  await p.keyboard.press("Enter");
  await inside.locator("#compose").tap();
  await inside.locator("#draft").fill("/status never-record-this");
  await inside.locator("#send").tap();
  await expect(inside.locator("#draft")).toHaveValue("");
  await inside.locator("#compose").tap();
  await inside.locator("#draft").fill("/compact never-record-this");
  await inside.locator("#insert").tap();
  await inside.locator("#menu").tap();
  await inside.locator("#usage").tap();
  const report=inside.locator(".usage-report");
  await expect(report).toContainText("2 slash commands");
  await expect(report).toContainText("/status");
  await expect(report).toContainText("/compact");
  await expect(report).toContainText("Sessions → Pane");
  await expect(report).not.toContainText("workshop");
  expect(metrics.join("")).toContain("term.send");
  expect(metrics.join("")).not.toContain("never-record-this");
  expect(metrics.join("")).not.toContain("private-input");
  expect(await report.evaluate(d=>d.scrollWidth<=d.clientWidth)).toBe(true);
  const keysMap=report.locator(".hm-keys [data-heat]");
  await expect(keysMap).toHaveCount(13);
  const fixedMap = report.locator(".hm-fixed [data-heat]");
  const mappedControls = () => fixedMap.evaluateAll(keys => keys.map(k => k.dataset.heat));
  expect(await mappedControls()).toEqual(fixedControls(true));
  // Two WebKit taps, two Chromium taps and the cancelled switch are all presses.
  const swapMap = report.locator('.hm-fixed [data-heat="term.swap"]');
  await expect(swapMap.locator("strong")).toHaveText("5");
  await swapMap.tap();
  await expect(inside.locator("#title")).toContainText("workshop");
  expect(await keysMap.evaluateAll(keys=>new Set(keys.map(k=>k.offsetTop)).size)).toBe(2);
  // This tap was in WebKit before the first device locked its session.
  // Reading the report here must include it in the same server-side total.
  for (const [key, count] of [["slash", "1"], ["dollar", "2"], ["up", "1"], ["down", "1"], ["shiftLeft", "1"], ["left", "0"]])
    await expect(report.locator(`.hm-canvas [data-heat="key.${key}"] strong`)).toHaveText(count);
  await shot("terminal-usage");
  await report.getByLabel("Map screen").selectOption("Draft");
  await report.locator('.hm-canvas [data-heat="term.send"]').tap();
  await expect(report.locator(".hm-picked b")).toHaveText("Send");
  await report.getByLabel("Map screen").selectOption("Sessions");
  await report.locator('.hm-canvas [data-heat="term.lock"]').tap();
  await expect(report.locator(".hm-picked b")).toHaveText("Lock");
  await report.getByLabel("Map screen").selectOption("Terminal");
  await report.getByLabel("Screen layout").selectOption("wide");
  expect(await mappedControls()).toEqual(fixedControls(false));
  await expect(report.locator('.hm-canvas [data-heat="key.slash"] strong')).toHaveText("1");
  await expect(report.locator('.hm-canvas [data-heat="key.dollar"] strong')).toHaveText("0");
  expect(await keysMap.evaluateAll(keys=>new Set(keys.map(k=>k.offsetTop)).size)).toBe(1);
  await report.getByLabel("Close usage").tap();
  await inside.locator(".row").filter({hasText:"workshop"}).click();
  await inside.locator("#desk .back-chat").tap();
  await expect.poll(() => p.evaluate(() => window.returned)).toBe(true);
  await p.evaluate(() => { window.returned = false; });
  const privateRequests = [];
  p.on("request", r => privateRequests.push(new URL(r.url()).pathname));
  await p.locator("iframe").evaluate(frame => {
    frame.src = frame.src.replace("/inside#", "/inside?usage=1#");
  });
  await expect(inside.getByRole("heading", {name:"Terminal heat map"})).toBeVisible();
  await expect(inside.locator(".hm-keys")).toBeVisible();
  await noCover();
  expect(await inside.locator("main").evaluate(() => window.entrances)).toEqual([]);
  expect(privateRequests).not.toContain("/ticket");
  expect(privateRequests).not.toContain("/roster");
  await shot("heat-screen");
  await inside.getByLabel("Close usage").click();
  await expect.poll(() => p.evaluate(() => window.returned)).toBe(true);
  console.log("Private heat map opens without a shell or a second passkey prompt");
  await p.locator("iframe").evaluate(frame => {
    frame.src = frame.src.replace("?usage=1", "?artifacts=1");
  });
  await expect(inside.locator(".artifact-library")).toBeVisible();
  await noCover();
  expect(await inside.locator("main").evaluate(() => window.entrances)).toEqual([]);
  await watchEntrance.dispose();
  await expect(inside.getByText("public.txt", { exact: true })).toBeVisible();
  await inside.getByText("Quarterly report.txt", { exact: true }).click();
  expect(await p.evaluate(() => window.chosen)).toBeUndefined();
  await inside.getByRole("button", { name: "Attach to chat" }).click();
  await expect
    .poll(() => p.evaluate(() => window.chosen))
    .toBe("Quarterly report.txt");
  console.log("Private and household files combined, explicit staging passed");
  (await import("node:fs")).writeFileSync(tmp + "/locked", "");
  await expect(inside.locator("#gate")).toBeVisible({ timeout: 6000 });
  await inside.locator("#gate").evaluate(() => delete localStorage.proof);
  await p.goto(parent);
  await expect(inside.locator("#auth")).toBeVisible();
  await expect.poll(columns).toBe(212);
  expect(identity()).toBe(initial);
  console.log(
    "Passkey, real tmux, image delivery, reload, new shell, lock and sign-in passed",
  );
  expect((await p.request.post(process.argv[4]+"/household-auth")).ok()).toBe(true);
  const authCalls=[];
  p.on("request",r=>{if(/\/(options|verify|resume)$/.test(r.url()))authCalls.push(r.url())});
  await p.goto(origin+"/#invalid");
  await expect(p.locator("#auth")).toHaveText("Open BopBop");
  await p.goto(parent);
  await expect(inside.locator("#list .item")).toHaveCount(2);
  const phoneFrame = await webkit.launch();
  try {
    const host = await phoneFrame.newPage({
      ignoreHTTPSErrors: true,
      isMobile: true,
      hasTouch: true,
      viewport: { width: 390, height: 844 },
    });
    host.setDefaultTimeout(4000);
    observeErrors(host);
    // Linux WebKit drops the partitioned cookie of a cross-site frame. Host this
    // one on the same site and let that page embed it.
    const shell = process.argv[4].replace("127.0.0.1", "localhost");
    await host.route(origin + "/inside", async route => {
      const response = await route.fetch(), headers = response.headers();
      headers["content-security-policy"] = headers["content-security-policy"].replace(process.argv[4], shell);
      await route.fulfill({ response, headers });
    });
    await host.goto(shell + "/app");
    const framed = host.frameLocator("iframe");
    await expect(framed.locator("#list .item")).toHaveCount(2);
    await pickProject(host, framed, "picker-frame");
  } finally {
    await phoneFrame.close();
  }
  const previous=await p.locator("iframe").evaluate(el=>el.src);
  await p.context().clearCookies();
  await inside.locator("#gate").evaluate(()=>localStorage.clear());
  await p.locator("iframe").evaluate((el,url)=>el.src=url,previous);
  await expect(inside.locator("#guide")).toContainText("signed-in BopBop");
  await p.reload();
  await expect(inside.locator("#list .item")).toHaveCount(2);
  if (!(await inside.locator("aside").isVisible())) await inside.locator("#menu").click();
  await inside.locator("#lock").click();
  await expect(inside.locator("#guide")).toContainText("signed-in BopBop");
  expect(authCalls).toHaveLength(0);
  expect(errors, "uncaught Terminal browser errors").toEqual([]);
  console.log("Household launch without passkeys, fresh iPhone storage, replay rejection and Lock passed");
} finally {
  await browser.close();
}
