import { chromium, webkit, expect } from "@playwright/test";
import { readFileSync, existsSync } from "node:fs";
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
  p.on("pageerror", (e) => console.log("page error", e.message));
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
  const shot = async (name) => {
    if (process.env.TEST_SHOTS)
      await p.screenshot({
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
  await p.goto(origin + "/#ticket");
  await click("#auth");
  await expect(p.locator("#list .item")).toHaveCount(2);
  // Reuse only the disposable in-memory test authorization to check WebKit.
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
    await mobile.goto(origin);
    await mobile.locator(".row").filter({ hasText: "workshop" }).click();
    await expect(mobile.locator("#state")).toContainText("Live");
    await fits(mobile);
    await mobile
      .locator("#draft")
      .fill(
        "webkit shared session wraps this complete line of text without moving sideways or hiding its ending",
      );

    await mobile.locator("#insert").click();
    await expect(mobile.locator(".xterm-rows")).toContainText("webkit");
    await expect(mobile.locator(".xterm-rows")).toContainText("ending");
    await mobile.locator("#keys button:first-child").click();
    await mobile.setViewportSize({ width: 320, height: 568 });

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
    await mobile.locator("#draft").fill("webkit restored");
    await mobile.locator("#insert").click();
    await expect(mobile.locator(".xterm-rows")).toContainText(
      "webkit restored",
    );
    await mobile.reload();
    await expect(mobile.locator(".xterm-rows")).toContainText("webkit");
    if (process.env.TEST_SHOTS)
      await mobile.screenshot({ path: process.env.TEST_SHOTS + "/webkit.png" });
    console.log("WebKit terminal input and restoration passed");
  } finally {
    await wk.close();
  }
  await expect.poll(columns).toBe(212);
  await shot("list");
  await p.locator(".row").filter({ hasText: "atlas" }).click();
  await expect(p.locator("#state")).toContainText("Live");
  await p.locator("#draft").fill("hello private shell");
  await click("#keys button:first-child");
  await expect.poll(() => pane("atlas")).toContain("hello private shell");
  await expect(p.locator(".xterm-rows")).toContainText("hello private shell");
  await shot("mobile");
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
  await p.setViewportSize({ width: 320, height: 568 });
  await shot("narrow");
  await p.setViewportSize({ width: 390, height: 844 });
  await p.evaluate(() => {
    document.querySelector("#draft").dispatchEvent(
      new ClipboardEvent("paste", {
        bubbles: true,
        clipboardData: (() => {
          const dt = new DataTransfer(),
            bytes = Uint8Array.from(
              atob(
                "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==",
              ),
              (c) => c.charCodeAt(0),
            );
          dt.items.add(new File([bytes], "test.png", { type: "image/png" }));
          return dt;
        })(),
      }),
    );
  });
  await expect(p.locator("#preview")).toBeVisible();
  await p.locator("#draft").fill("describe this");
  await click("#insert");
  await expect.poll(() => pane("atlas")).toContain("describe this");
  const path = (await pane("atlas"))
    .replaceAll("\n", "")
    .match(/\/tmp\/[^ ]*\.png/)[0];
  expect(existsSync(path)).toBeTruthy();
  expect(readFileSync(path).subarray(1, 4).toString()).toBe("PNG");
  await click("#keys button:first-child");
  await p.reload();
  await expect(p.locator("#state")).toContainText("Live");
  await expect(p.locator(".xterm-rows")).toContainText("describe this");
  await p.setViewportSize({ width: 1350, height: 850 });
  await click("#menu");
  await shot("wide");
  await click("#new");
  await p.selectOption("#agent", "local");
  await expect(p.locator("#model")).toBeVisible();
  await shot("new");
  await p.selectOption("#agent", "shell");
  await p.fill("#name", "fixture-shell");
  await click("form .primary");
  await expect(p.locator("#title")).toContainText("fixture-shell");
  await expect(p.locator("#state")).toContainText("Live");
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
    await p.locator("#draft").fill(text);
    await p.locator("#draft").press("Enter");
  };
  await shell("seq 101 300");
  await expect
    .poll(() =>
      Number(
        cmd("display-message", "-p", "-t", "fixture-shell", "#{history_size}"),
      ),
    )
    .toBeGreaterThan(20);
  await expect(p.locator(".xterm-rows")).toContainText("300");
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
  await swipeDown();
  await expect(p.locator(".xterm-rows")).toContainText("earlier-message");
  await click("#jump");
  await expect(p.locator(".xterm-rows")).toContainText("newest-message");
  console.log("Swipe and return passed in shell and alternate-screen app");
  await click("#lock");
  await expect(p.locator("main")).toBeHidden();
  await click("#auth");
  await expect(p.locator("#state")).toContainText("Live");
  await click("#manage");
  p.once("dialog", (d) => d.accept("edited"));
  await click("#rename");
  await expect(p.locator("#title")).toContainText("edited");
  await click("#manage");
  p.once("dialog", (d) => d.accept("wrong"));
  await click("#end");
  expect(cmd("list-sessions", "-F", "#{session_name}")).toContain("edited");
  await click("#manage");
  p.once("dialog", (d) => d.accept("edited"));
  await click("#end");
  await expect(p.locator("#list .item")).toHaveCount(2);
  await p.locator(".row").filter({ hasText: "atlas" }).click();
  await expect(p.locator("#state")).toContainText("Live");
  await click("#lock");
  const parent = process.argv[4] + "/app";
  await p.setViewportSize({ width: 390, height: 844 });
  await p.goto(parent);
  await shot("embedstart");
  const inside = p.frameLocator("iframe");
  await inside.locator("#auth").click();
  await expect(inside.locator("#list .item")).toHaveCount(2);
  if (!(await inside.locator("aside").isVisible()))
    await inside.locator("#menu").click();
  await inside.locator(".row").filter({ hasText: "workshop" }).click();
  await expect(inside.locator("#state")).toContainText("Live");
  await fits(inside);
  await shot("embedded");
  expect(p.url()).toBe(parent);
  (await import("node:fs")).writeFileSync(tmp + "/locked", "");
  await expect(inside.locator("#gate")).toBeVisible({ timeout: 6000 });
  await expect.poll(columns).toBe(212);
  expect(identity()).toBe(initial);
  console.log(
    "Passkey, real tmux, image delivery, reload, new shell, lock and sign-in passed",
  );
} finally {
  await browser.close();
}
