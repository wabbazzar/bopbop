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
    p.on("pageerror",e=>console.log("Browser error",e.message));
    const click = label => p.getByRole('button', { name: label, exact: true }).first().click();
    const fits = async () => expect(await p.evaluate(() =>
      document.querySelector('.home').scrollWidth <= innerWidth &&
      document.querySelector('.status-bar-fill').getBoundingClientRect().height === 11
    )).toBe(true);
    await p.goto(origin);
    const icon = p.locator('link[rel="icon"]');
    await expect(icon).toHaveJSProperty('href', origin + '/bopbop.svg');
    for (const path of ['/bopbop.svg','/bopbop-busy.svg']) {
      const file = await p.request.get(origin+path);
      expect(file.headers()['content-type']).toContain('image/svg+xml');
    }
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
        contentType:"text/html",body:`<script>
          onmessage=e=>{if(e.data==='watch-activity'){
            parent.postMessage('terminal-working',e.origin);
            document.querySelector('button').onclick=()=>parent.postMessage('close-terminal',e.origin);
          }};
          parent.postMessage('terminal-ready','*');
        </script><button>Back to BopBop</button>`
      }));
      await click('Terminal');
      const embed=p.locator('iframe.ready');
      await expect(embed).toBeVisible();
      await expect(icon).toHaveJSProperty('href', origin + '/bopbop-busy.svg');
      expect(p.url()).toBe(origin+'/');
      await p.setViewportSize({width:390,height:844});
      await expect(p.locator('.console-nav')).toHaveCount(0);
      await expect.poll(()=>embed.evaluate(f=>f.clientHeight)).toBe(844);
      await p.frameLocator('iframe').getByText('Back to BopBop').click();
      await expect(p.locator('iframe')).toHaveCount(0);
      await expect(icon).toHaveJSProperty('href', origin + '/bopbop.svg');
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
    if(name==='alpha'){
      await expect(p.getByRole('button',{name:'Chat heat map'})).toBeInViewport();
      await click('Chat heat map');
      const report=p.locator('.usage-report');
      const map=report.locator('.hm-canvas');
      await expect(map.locator('[data-heat="nav.settings"] strong')).toHaveText(/^[1-9]/);
      await expect(map.locator('[data-use]')).toHaveCount(0);
      await expect(report).not.toContainText('Shared walk');
      await shot('usage');
      await map.locator('[data-heat="chat.send"]').click();
      await expect(report.locator('.hm-picked b')).toHaveText('Send');
      await report.getByLabel('Map screen').selectOption('Settings');
      await map.locator('[data-heat="settings.logout"]').click();
      await expect(report.locator('.hm-picked b')).toHaveText('Sign out');
      await report.getByText('All controls',{exact:true}).click();
      await report.locator('.hm-breakdown button').filter({hasText:/^Settings/}).first().click();
      await expect(report.getByLabel('Map screen')).toHaveValue('Chat');
      await expect(report.locator('.hm-picked b')).toHaveText('Settings');
      // Returning from Terminal can briefly expose the chat header at phone width.
      // Artifacts was visible on desktop, but this new user has no earlier chats.
      await map.locator('[data-heat="nav.artifacts"]').click();
      await expect(report.locator('.hm-picked strong')).toHaveText('0');
      await report.getByLabel('Screen layout').selectOption('phone');
      await report.getByLabel('Map screen').selectOption('Chat');
      await map.locator('[data-heat="chat.previous"]').click();
      await expect(report.locator('.hm-picked strong')).toHaveText('–');
      await expect(report).toContainText('No data for this control');
      await expect(map.locator('.hm-apps')).toHaveCount(0);
      await shot('usage-phone');
      await click('Close usage');
      await p.route('https://terminal.example.com/inside?usage=1',route=>route.fulfill({
        contentType:'text/html',body:`<script>
          onmessage=e=>{
            if(e.data==='chat-files') document.body.innerHTML='unexpected file access';
            if(e.data==='watch-activity') document.querySelector('button').onclick=()=>parent.postMessage('close-terminal',e.origin);
          };
          parent.postMessage('terminal-ready','*');
        </script><button>Return from heat map</button>`
      }));
      await click('Terminal heat map');
      await expect(p.locator('iframe.ready')).toBeVisible();
      await p.frameLocator('iframe').getByText('Return from heat map').click();
      await expect(p.locator('iframe')).toHaveCount(0);
      await expect(p.getByRole('button',{name:'Terminal heat map'})).toBeVisible();
    } else {
      await expect(p.getByRole('button',{name:/heat map/i})).toHaveCount(0);
    }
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
    if(name==='alpha'){
      await click('Close');
      await p.getByLabel('Message',{exact:true}).fill('Use my potato gratin recipe tomorrow before Gallery evening and add a calendar event for when to start.');
      await click('Send message');
      await expect(p.locator('.calendar-draft')).toContainText('Start Potato gratin');
      await expect(p.locator('.literal')).toContainText('4:00 PM');
      await shot('calendar-draft');
      p.once('dialog',d=>d.dismiss());
      await click('Review & add event');
      await expect(p.locator('.calendar-draft')).toContainText('Draft');
      p.once('dialog',d=>d.accept());
      await click('Review & add event');
      await expect(p.locator('.calendar-draft')).toContainText('Added to primary calendar');
      await click('Settings');
    }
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
    let release;
    const hold = new Promise(resolve => { release=resolve; });
    await p.route('**/api/chat',async route=>{await hold;await route.continue()},{times:1});
    await p.getByLabel('Message', { exact: true }).fill('Hello');
    await click('Send message');
    await expect(icon).toHaveJSProperty('href', origin + '/bopbop-busy.svg');
    release();
    await expect(p.locator('article')).toHaveText('Local answer');
    await expect(icon).toHaveJSProperty('href', origin + '/bopbop.svg');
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
    const models = p.getByLabel('Chat model');
    await expect(models.locator('option')).toHaveCount(7);
    await models.selectOption({label:'GPT-OSS · 20B'});
    await expect(models).toBeEnabled();
    await expect(models).toHaveValue('gpt-oss:20b');
    await click('Close');
    await expect(p.locator('article')).toHaveCount(3);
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
    await models.selectOption('cloud:codex');
    await expect(models).toBeEnabled();
    await click('Close');
    await expect(p.getByLabel('Attach file')).toBeEnabled();
    // Direct paste under a cloud selection keeps the draft local until Send.
    const paste=()=>p.getByLabel('Message',{exact:true}).evaluate(el=>{
      const transfer=new DataTransfer();
      transfer.items.add(new File(['sample text'],'example.txt',{type:'text/plain'}));
      el.dispatchEvent(new ClipboardEvent('paste',{clipboardData:transfer,bubbles:true,cancelable:true}));
    });
    if(engine===chromium){
      await paste();
      await expect(p.locator('.photo')).toContainText('example.txt');
      await click('Remove attachment');
      await click('Artifacts');
      await expect(p.locator('.art-feed')).toContainText('Your uploads');
      await click('Close artifacts');
    }
    await expect(p.getByText('Codex · ChatGPT plan · Change')).toBeVisible();
    await expect(p.locator('article')).toHaveCount(4);
    await p.getByLabel('Message',{exact:true}).fill('New text');
    await click('Send message');
    await expect(p.locator('article').last()).toHaveText('Cloud answer');
    await click('Settings');
    await models.selectOption('qwen3:4b');
    await expect(models).toBeEnabled();
    p.once('dialog',d=>d.accept());
    await click('Delete chat history');
    await expect(p.getByText('Chat history deleted.')).toBeVisible();
    await p.reload();
    await expect(p.getByText('My apps')).toBeVisible();
    await expect(p.locator('article, .previous')).toHaveCount(0);
    await p.locator('input[type=file]').setInputFiles({name:'sample.png',mimeType:'image/png',buffer:await p.screenshot()});
    await expect(p.getByText('Gemma 3 · 12B · Local image analysis')).toBeVisible();
    await click('Send message');
    await expect(p.locator('article')).toHaveText('Local answer');
    await expect(p.locator('article')).toHaveCSS('user-select','text');
    await expect(p.locator('.question')).toContainText('📷');
    await click('View attachment ↗');
    await expect(p.locator('.art-preview img')).toBeVisible();
    await click('Close artifacts');
    await click('Artifacts');
    const library=p.locator('.artifact-library');
    await expect(library.locator('.art-row')).toHaveCount(1);
    const thumb=type=>library.locator('.art-kind[data-kind="'+type+'"] img');
    await expect.poll(()=>thumb('Image').evaluateAll(images=>images[0]?.naturalWidth||0)).toBeGreaterThan(0);
    expect(await thumb('Image').evaluate(img=>Math.max(img.naturalWidth,img.naturalHeight))).toBeLessThanOrEqual(200);
    await click('Star sample.png');
    await click('★ Saved');
    await expect(thumb('Image')).toBeVisible();
    await library.locator('.art-open').click();
    await expect(library.locator('.art-preview img')).toBeVisible();
    await click('Attach to chat');
    await expect(p.locator('.photo')).toBeVisible();
    await click('Remove attachment');
    await click('Attach file');
    await click('Recent & saved artifacts');
    const upload=async (name,content,mimeType='text/plain')=>{
      await library.locator('input[type=file]').setInputFiles({name,mimeType,buffer:Buffer.from(content)});
      await expect(library.getByText(name,{exact:true})).toBeVisible();
    };
    await upload('details.txt','Only this turn');
    await upload('report.html',`<button onclick="this.textContent=2+3">Calculate</button>
      <script>try { parent.document.body.innerHTML='escaped' } catch { document.body.dataset.isolated='yes' }</script>`,'text/html');
    await expect(library.locator('.art-excerpt')).toHaveText(['Calculate','Only this turn']);
    await expect(library.locator('iframe, .art-kind script, .art-kind button')).toHaveCount(0);
    await expect(thumb('Image')).toBeVisible();
    await shot('library');
    await library.getByText('report.html',{exact:true}).click();
    await click('Open interactive report');
    const report=library.frameLocator('iframe');
    await expect(report.locator('body')).toHaveAttribute('data-isolated','yes');
    await report.getByText('Calculate').click();
    await expect(report.getByText('5')).toBeVisible();
    await click('‹ All');
    if(engine===chromium){
      const pdf=await p.pdf();
      await upload('proof.pdf',pdf,'application/pdf');
      await expect(thumb('PDF')).toBeVisible();
      await library.getByText('proof.pdf',{exact:true}).click();
      await expect(library.locator('canvas')).toBeVisible();
      await expect(library.locator('.art-preview')).toContainText('1 /');
      const pdfText=library.locator('.art-pdf-text span').filter({hasText:/^Artifacts$/}).last();
      await expect(pdfText).toBeVisible();
      await expect(pdfText).toHaveCSS('user-select','text');
      expect(await pdfText.evaluate(node=>{
        const sel=getSelection();
        sel.selectAllChildren(node);
        return sel.toString().trim().length>0;
      })).toBe(true);
      await shot('pdfselect');
      await click('‹ All');
    }
    await library.locator('input[type=file]').setInputFiles([
      {name:'screen.png',mimeType:'image/png',buffer:await p.screenshot()},
      {name:'readme.md',mimeType:'text/markdown',buffer:Buffer.from('## Example group')},
    ]);
    await expect(library.locator('.art-kind[data-count="2"] img')).toBeVisible();
    await library.getByLabel('Search artifacts').fill('details');
    await expect(library.locator('.art-excerpt')).toHaveText('Only this turn');
    await library.getByText('details.txt',{exact:true}).click();
    await expect(library.locator('pre')).toHaveText('Only this turn');
    await expect(library.locator('.art-preview')).toHaveCSS('user-select','text');
    await click('Attach to chat');
    await click('Send message');
    await expect(p.locator('article')).toHaveCount(2);
    await click('Settings');
    await p.getByLabel('Text size').selectOption({label:'150%'});
    await click('Close');
    await p.reload();
    await expect(p.locator('.question').last()).toHaveCSS('font-size','24px');
    await fits();
    await shot('large');
    await click('Settings');
    await expect(p.getByLabel('Text size')).toHaveValue('150');
    await settingsSize();
    await click('Close');
    console.log(engine.name(), 'household checks passed');
  } finally {
    await browser.close();
  }
}
