import { test, expect, type Page } from '@playwright/test';
import { createServer } from 'node:http';
import { once } from 'node:events';
import type { AddressInfo } from 'node:net';

async function returnAfter(page: Page, seconds: number) {
  await page.evaluate(seconds => {
    const now = Date.now;
    Date.now = () => now() - seconds * 1000;
    Object.defineProperty(document, 'hidden', { value: true, configurable: true });
    document.dispatchEvent(new Event('visibilitychange'));
    Date.now = now;
    Reflect.deleteProperty(document, 'hidden');
    document.dispatchEvent(new Event('visibilitychange'));
  }, seconds);
}

test('a new worker can activate with two tabs open, refresh one and defer the other', async ({ page, context, request, baseURL }) => {
  // Earlier tests change the shared server's model.
  expect((await request.post('/api/fixture/reset')).ok()).toBe(true);
  // Serve the built fixture unchanged except for the next release stamp. Worker
  // update requests bypass page.route(), so exercise a real origin and caches.
  const { version } = await (await fetch(baseURL + '/_app/version.json')).json();
  const next = String(Number(version) + 1);
  let deployed = false;
  const server = createServer(async (req, res) => {
    const url = new URL(req.url!, baseURL);
    const response = await fetch(baseURL + url.pathname);
    res.writeHead(response.status, { 'Content-Type': response.headers.get('content-type')!, 'Cache-Control': 'no-store' });
    if (deployed && ['/', '/index.html', '/service-worker.js', '/_app/version.json'].includes(url.pathname)) {
      res.end((await response.text()).replaceAll(version, next));
    } else res.end(Buffer.from(await response.arrayBuffer()));
  });
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  try {
    const origin = 'http://127.0.0.1:' + (server.address() as AddressInfo).port;
    await page.goto(origin);
    await page.evaluate(async () => { await navigator.serviceWorker.ready; });
    const second = await context.newPage();
    await second.goto(origin);
    await second.getByRole('button', { name: 'Settings' }).click();
    await second.getByLabel('Access token', { exact: true }).fill('unsaved');
    await expect.poll(() => page.evaluate(() => !!navigator.serviceWorker.controller)).toBe(true);
    await page.evaluate(() => {
      navigator.serviceWorker.addEventListener('controllerchange', () => {
        document.documentElement.dataset.activated = 'yes';
      }, { once: true });
    });
    deployed = true;
    await returnAfter(second, 35);
    await returnAfter(page, 5);
    const refresh = page.getByRole('button', { name: 'Refresh', exact: true });
    await expect(refresh).toBeVisible();
    await expect(page.locator('html')).toHaveAttribute('data-activated', 'yes');
    expect(await page.evaluate(() => caches.keys())).toEqual(expect.arrayContaining([
      'bopbop-shell-v' + version, 'bopbop-shell-v' + next
    ]));
    await Promise.all([page.waitForEvent('load'), refresh.click()]);
    await expect(page.locator('.connection')).toContainText('gpt-oss:20b');
    await expect(refresh).toHaveCount(0);
    await expect(second.getByLabel('Access token', { exact: true })).toHaveValue('unsaved');
    await second.getByRole('button', { name: 'Close settings' }).click();
    const message = second.getByRole('textbox', { name: 'Message', exact: true });
    await message.fill('keep me');
    await returnAfter(second, 40);
    await expect(message).toHaveValue('keep me');
    await message.fill('');
    await expect(second.getByRole('button', { name: 'Refresh', exact: true })).toBeVisible();
    await Promise.all([second.waitForEvent('load'), returnAfter(second, 40)]);
    await expect(second.locator('.connection')).toContainText('gpt-oss:20b');
    await context.setOffline(true);
    await second.reload();
    await expect(second.getByText(/You’re offline/)).toBeVisible();
    const offlineShell = await second.evaluate(async next => {
      const cache = await caches.open('bopbop-shell-v' + next);
      return (await cache.match('/index.html'))?.text();
    }, next);
    expect(offlineShell).toContain(next);
  } finally {
    server.close();
    server.closeAllConnections();
  }
});
