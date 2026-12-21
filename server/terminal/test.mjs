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
    await mobile.goto(origin);
    await mobile.locator(".row").filter({ hasText: "workshop" }).click();
    await expect(mobile.locator("#state")).toContainText("Live");
    await mobile.locator("#draft").fill("webkit");
    await mobile.locator("#insert").click();
    await expect(mobile.locator(".xterm-rows")).toContainText("webkit");
    await mobile.reload();
    await expect(mobile.locator(".xterm-rows")).toContainText("webkit");
    if (process.env.TEST_SHOTS)
      await mobile.screenshot({ path: process.env.TEST_SHOTS + "/webkit.png" });
    console.log("WebKit terminal input and restoration passed");
  } finally {
    await wk.close();
  }
  await shot("list");
  await p.locator(".row").filter({ hasText: "atlas" }).click();
  await expect(p.locator("#state")).toContainText("Live");
  await p.locator("#draft").fill("hello private shell");
  await click("#insert");
  await click("#keys button:first-child");
  await expect.poll(() => pane("atlas")).toContain("hello private shell");
  await expect(p.locator(".xterm-rows")).toContainText("hello private shell");
  await shot("mobile");
  const tm = (await import("node:child_process")).execFileSync;
  const cmd = (...args) =>
    tm("tmux", ["-S", tmp + "/tmux", ...args], { encoding: "utf8" }).trim();
  const identity = () =>
    cmd("display-message", "-p", "-t", "atlas", "#{pane_pid} #{pane_id}");
  const initial = identity();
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
  (await import("node:fs")).writeFileSync(tmp + "/locked", "");
  await expect(p.locator("#gate")).toBeVisible({ timeout: 6000 });
  expect(identity()).toBe(initial);
  console.log(
    "Passkey, real tmux, image delivery, reload, new shell, lock and sign-in passed",
  );
} finally {
  await browser.close();
}
