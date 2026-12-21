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
    for (const path of ["/about", "/privacy"]) {
      const info = await p.request.get(origin + path);
      expect(info.status()).toBe(200);
      expect(await info.text()).toContain("BopBop Home");
    }
    await p.getByLabel('Username').fill(name);
    await fits();
    await p.getByLabel('Password or setup code').fill(readFileSync(dir + '/' + name, 'utf8').trim());
    await click('Sign in');
    await p.getByLabel('New password').fill(randomUUID());
    await click('Save and sign in');
    await expect(p.getByText('My apps')).toBeVisible();
    await fits();
    const shot = async id => {
      if(process.env.BOP_FIXTURE_DIR)await p.screenshot({path:process.env.BOP_FIXTURE_DIR+'/'+name+id+'.png'});
    };
    await shot('home');
    await p.locator('.brief-button').click();
    await click('This week');
    await expect(p.getByRole('heading',{name:'Week ahead'})).toBeVisible();
    await shot('brief');
    if(name==='alpha'){
      await p.getByText('Plan an evening together').click();
      const day=p.getByLabel('Evening this week');
      await day.fill(await day.getAttribute('min'));
      await p.getByLabel('Plan to share').fill('Shared walk');
      await click('Share in both briefs');
      await expect(p.getByRole('button',{name:'Remove shared plan'})).toBeVisible();
    }else{
      await expect(p.getByRole('button',{name:'Remove shared plan'})).toHaveCount(0);
    }
    await expect(p.getByRole('dialog').getByText(/Shared plan · .*Shared walk/)).toBeVisible();
    await click('Close');
    await click('Settings');
    await expect(p.getByRole('switch',{name:'Memos'})).toHaveCount(name==='alpha'?1:0);
    await expect(p.getByRole('button',{name:'Connect Google',exact:true})).toBeEnabled();
    await shot('settings');
    await click('Close');
    await p.goto(origin+'/?code=fixture&state=test-state');
    await expect(p.getByText(name+'@example.com')).toBeVisible();
    expect(p.url()).toBe(origin+'/');
    await click('Disconnect');
    await expect(p.getByRole('button',{name:'Connect Google',exact:true})).toBeVisible();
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
    await p.getByLabel('Message',{exact:true}).fill('whats our latest movie added to jellyfin?');
    await click('Send message');
    await expect(p.locator('article').last()).toContainText(name==='alpha'?'Sample Movie':'unavailable');
    await click('Settings');
    await click('Sign out');
    await expect(p.getByLabel('Username')).toBeVisible();
    console.log(engine.name(), 'household checks passed');
  } finally {
    await browser.close();
  }
}
