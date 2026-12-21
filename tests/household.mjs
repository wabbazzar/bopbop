import { chromium, webkit, expect } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { randomUUID } from 'node:crypto';

const [origin, dir] = process.argv.slice(2);
if (!/^https:\/\/127\.0\.0\.1:\d+$/.test(origin)) throw Error('Expected the local test fixture');
for (const [engine, width, height, name] of [[chromium, 1320, 850, 'alpha'], [webkit, 390, 844, 'beta']]) {
  const browser = await engine.launch(engine === chromium ? {args: ['--ignore-certificate-errors']} : {});
  try {
    const p = await browser.newPage({
      ignoreHTTPSErrors: true, serviceWorkers: 'block', reducedMotion: 'reduce',
      viewport: { width, height }, isMobile: width < 500, hasTouch: width < 500
    });
    p.setDefaultTimeout(6000);
    const click = label => p.getByRole('button', { name: label, exact: true }).first().click();
    const fits = async () => expect(await p.evaluate(() =>
      document.querySelector('.home').scrollWidth <= innerWidth &&
      document.querySelector('.status-bar-fill').getBoundingClientRect().height === 11
    )).toBe(true);
    await p.goto(origin);
    await p.getByLabel('Username').fill(name);
    await fits();
    await p.getByLabel('Password or setup code').fill(readFileSync(dir + '/' + name, 'utf8').trim());
    await click('Sign in');
    await p.getByLabel('New password').fill(randomUUID());
    await click('Save and sign in');
    await expect(p.getByText('My apps')).toBeVisible();
    await fits();
    await click('Settings');
    await expect(p.getByRole('switch', { name: 'Quizly' })).toHaveCount(name === 'alpha' ? 1 : 0);
    const workouts = p.getByRole('switch', { name: 'Shredly' });
    await workouts.click();
    await expect(workouts).toHaveAttribute('aria-checked', 'false');
    await click('Close');
    await click('Living room TV');
    if (name === 'alpha') {
      await click('Pin YouTube');
      await expect(p.getByLabel('Unpin YouTube')).toBeVisible();
      await p.getByLabel('App name').fill('VLC');
      await click('Request');
    } else {
      await expect(p.getByLabel('Pin YouTube', { exact: true })).toBeVisible();
    }
    await expect(p.getByText('VLC', { exact: true })).toBeVisible();
    await click('Close');
    await p.getByLabel('Message', { exact: true }).fill('Hello');
    await click('Send message');
    await expect(p.locator('article')).toHaveText('Local answer');
    await click('Settings');
    await click('Sign out');
    await expect(p.getByLabel('Username')).toBeVisible();
    console.log(engine.name(), 'household checks passed');
  } finally {
    await browser.close();
  }
}
