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
    const password=randomUUID();
    await p.getByLabel('New password').fill(password);
    await click('Save and sign in');
    await expect(p.getByText('My apps')).toBeVisible();
    await fits();
    const shot = async id => {
      if(process.env.BOP_FIXTURE_DIR)await p.screenshot({path:process.env.BOP_FIXTURE_DIR+'/'+name+id+'.png'});
    };
    await expect(p.getByRole('button',{name:'Terminal',exact:true})).toHaveCount(name==='alpha'?1:0);
    await shot('home');
    if(name==='alpha'){
      await p.route("https://terminal.example.com/inside",route=>route.fulfill({
        contentType:"text/html",body:"<script>parent.postMessage('terminal-ready','*')</script>Private test"
      }));
      await click('Terminal');
      const embed=p.locator('iframe.ready');
      await expect(embed).toBeVisible();
      expect(p.url()).toBe(origin+'/');
      await p.setViewportSize({width:390,height:844});
      await expect.poll(()=>embed.evaluate(f=>f.clientHeight)).toBeLessThan(844);
      expect(await embed.evaluate(f=>f.clientHeight)).toBeGreaterThan(740);
      await click('BopBop');
      await expect(p.locator('iframe')).toHaveCount(0);
      await p.setViewportSize({width,height});
    }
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
    const settingsSize = async () => {
      await expect.poll(()=>p.getByRole('dialog').evaluate(d=>d.getBoundingClientRect().height<=innerHeight-23)).toBe(true);
      const size = await p.getByRole('dialog').evaluate(dialog => ({
        width: dialog.offsetWidth, height: dialog.offsetHeight,
        headingLines: dialog.querySelector('h2').offsetHeight / parseFloat(getComputedStyle(dialog.querySelector('h2')).lineHeight),
        horizontal: dialog.scrollWidth > dialog.clientWidth,
        columns: getComputedStyle(dialog.querySelector('.settings-grid')).gridTemplateColumns.split(' ').length
      }));
      console.log('settings dimensions', size);
      expect(size.headingLines).toBeCloseTo(1, 1);
      expect(size.horizontal).toBe(false);
      expect(size.columns).toBe(width >= 820 ? 2 : 1);
      if (width >= 820) expect(size.width).toBeGreaterThan(size.height);
    };
    await settingsSize();
    await shot('settings');
    await click('Close');
    await p.goto(origin+'/?code=fixture&state=test-state');
    await expect(p.getByText(name+'@example.com')).toBeVisible();
    expect(p.url()).toBe(origin+'/');
    await settingsSize();
    await expect(p.getByRole('button',{name:'Close',exact:true})).toBeFocused();
    await shot('linked');
    const small=width>820 ? {width:1024,height:700} : {width:320,height:568};
    await p.setViewportSize(small);
    await expect(p.getByRole('dialog')).toBeVisible();
    await settingsSize();
    await shot('small');
    await p.setViewportSize({width,height});
    await p.emulateMedia({colorScheme:'dark'});
    await shot('dark');
    await p.emulateMedia({colorScheme:'light'});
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
    const face = p.locator('.portrait #pearl-face');
    await expect(face).toHaveAttribute('data-expression','smiling');
    await expect(face.locator('#pearl-open ellipse')).toHaveCount(0);
    await shot('response');
    await p.getByLabel('Message',{exact:true}).fill('Wink');
    await click('Send message');
    await expect(face).toHaveAttribute('data-expression','winking');
    await expect(face).toHaveAttribute('data-expression','smiling');
    await p.getByLabel('Message',{exact:true}).fill('whats our latest movie added to jellyfin?');
    await click('Send message');
    await expect(p.locator('article').last()).toContainText(name==='alpha'?'Sample Movie':'unavailable');
    await expect(face).toHaveAttribute('data-expression','smiling');
    await click('Settings');
    await click('Sign out');
    await expect(p.getByLabel('Username')).toBeVisible();
    await expect(p.locator('article')).toHaveCount(0);
    await p.getByLabel('Username').fill(name);
    await p.getByLabel('Password or setup code').fill(password);
    await click('Sign in');
    await expect(p.locator('article')).toHaveCount(3);
    await p.reload();
    await expect(p.locator('article')).toHaveCount(3);
    await expect(p.locator('article').first()).toHaveText('Local answer');
    await expect(p.locator('article').last()).toContainText(name==='alpha'?'Sample Movie':'unavailable');
    await fits();
    await shot('restored');
    await click('Morning brief ↗');
    await click('Close');
    await click('New chat');
    await expect(p.getByText('Show earlier chats')).toBeVisible();
    await p.reload();
    await expect(p.getByText('Show earlier chats')).toBeVisible();
    await expect(p.locator('article')).toHaveCount(0);
    await click('Show earlier chats');
    await expect(p.locator('article')).toHaveCount(3);
    await p.getByLabel('Message',{exact:true}).fill('Fresh context');
    await click('Send message');
    await expect(p.locator('article')).toHaveText('Local answer');
    await click('Show earlier chats');
    await expect(p.locator('article')).toHaveCount(4);
    await click('Settings');
    p.once('dialog',d=>d.accept());
    await click('Delete chat history');
    await expect(p.getByText('Chat history deleted.')).toBeVisible();
    await p.reload();
    await expect(p.getByText('My apps')).toBeVisible();
    await expect(p.locator('article, .previous')).toHaveCount(0);
    await p.locator('input[type=file]').setInputFiles({name:'sample.png',mimeType:'image/png',buffer:await p.screenshot()});
    await expect(p.getByText('Gemma 3 · Image used once')).toBeVisible();
    await click('Send message');
    await expect(p.locator('article')).toHaveText('Local answer');
    await expect(p.locator('.question')).toContainText('📷');
    console.log(engine.name(), 'household checks passed');
  } finally {
    await browser.close();
  }
}
