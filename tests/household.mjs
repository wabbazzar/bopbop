import { chromium, webkit, expect } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { randomUUID } from 'node:crypto';

const [origin, dir] = process.argv.slice(2);
if (!/^https:\/\/127\.0\.0\.1:\d+$/.test(origin)) throw Error('Expected the local test fixture');

// Use the cookbook account before its recipe checks to keep the main
// household journeys within the per-member API rate limit.
const cookPassword=randomUUID();
for(const engine of [chromium,webkit]){
  const browser=await engine.launch();
  try{
    const p=await browser.newPage({ignoreHTTPSErrors:true,serviceWorkers:'block',reducedMotion:'reduce',
      ...(engine===webkit?{viewport:{width:320,height:568},isMobile:true,hasTouch:true}:{})});
    const click=name=>p.getByRole('button',{name,exact:true}).first().click();
    await p.goto(origin);
    await p.getByLabel('Username').fill('cook');
    await p.getByLabel('Password or setup code').fill(engine===chromium?readFileSync(dir+'/cook','utf8').trim():cookPassword);
    await click('Sign in');
    if(engine===chromium){
      await p.getByLabel('New password').fill(cookPassword);
      await click('Save and sign in');
    }
    await expect(p.getByText('My apps')).toBeVisible();
    const input=p.getByLabel('Message',{exact:true});
    // Simulate returning from the background without disturbing the fixture clock.
    const resume=()=>p.evaluate(()=>{
      const now=Date.now;
      Date.now=()=>now()-40_000;
      Object.defineProperty(document,'hidden',{value:true,configurable:true});
      document.dispatchEvent(new Event('visibilitychange'));
      Date.now=now;
      Reflect.deleteProperty(document,'hidden');
      document.dispatchEvent(new Event('visibilitychange'));
    });
    const update=p.getByRole('button',{name:'Refresh',exact:true});
    await p.route('**/_app/version.json',route=>route.fulfill({json:{version:'next'}}),{times:2});
    await input.fill('stay here');
    await Promise.all([p.waitForResponse('**/_app/version.json'),resume()]);
    await expect(input).toHaveValue('stay here');
    await expect(update).toHaveCount(0);
    await input.fill('');
    await expect(update).toBeVisible();
    await Promise.all([p.waitForEvent('load'),resume()]);
    await expect(p.getByText('My apps')).toBeVisible();
    await expect(update).toHaveCount(0);
    let sends=0;
    p.on('request',r=>{if(r.url().endsWith('/api/chat'))sends++});
    // A proxy can replace a committed response with a JSON error. Match
    // the exact request ID before offering to restore anything.
    const restore=p.getByRole('button',{name:'Restore draft',exact:true});
    const checks=[];
    p.on('request',r=>{
      if(r.url().endsWith('/api/history')&&r.headers()['x-turn'])checks.push(r.headers()['x-turn']);
    });
    for(const status of [502,409]){
      const before=sends;
      const message=engine.name()+' committed before HTTP '+status;
      let id;
      await p.route('**/api/chat',async route=>{
        id=route.request().postDataJSON().requestId;
        expect((await route.fetch()).ok()).toBe(true);
        await route.fulfill({status,json:{error:'Fixture lost the response'}});
      },{times:1});
      await input.fill(message);
      await expect(p.getByRole('button',{name:'Send message',exact:true})).toBeEnabled();
      if(engine===chromium)await input.press('Enter');
      else await click('Send message');
      await expect.poll(()=>id).toBeTruthy();
      await expect(p.locator('link[rel="icon"]')).toHaveJSProperty('href',origin+'/bopbop.svg');
      await expect(input).toHaveValue('');
      await expect(p.locator('article').last()).toHaveText('Local answer');
      await expect(p.getByText(message,{exact:true})).toHaveCount(1);
      await expect(restore).toHaveCount(0);
      await expect(p.getByRole('alert')).toHaveCount(0);
      expect(checks.at(-1)).toBe(id);
      expect(sends).toBe(before+1);
    }
    // An actual lost request leaves the prompt free for the next draft.
    const beforeFailure=sends;
    await p.route('**/api/chat',r=>r.abort('connectionreset'),{times:1});
    await input.fill('  Unsent draft  ');
    await click('Send message');
    await expect(p.getByRole('alert')).toContainText('Couldn’t confirm delivery',{timeout:10000});
    await expect(input).toHaveValue('');
    await click('Restore draft');
    await expect(input).toHaveValue('  Unsent draft  ');
    await expect(input).toBeFocused();
    expect(sends).toBe(beforeFailure+1);
    // A rejected attachment cannot be silently attached to a later message.
    await p.locator('input[type=file]').setInputFiles({name:'private.txt',mimeType:'text/plain',buffer:Buffer.from('Only for this draft')});
    await expect(p.locator('.photo')).toContainText('private.txt');
    let reject;
    const blocked=new Promise(resolve=>{reject=resolve});
    await p.route('**/api/chat',async route=>{
      await blocked;
      await route.fulfill({status:400,json:{error:'Fixture rejected the file'}});
    },{times:1});
    await click('Send message');
    await expect(input).toHaveValue('');
    await input.fill('New thought');
    reject();
    await expect(p.getByRole('alert')).toContainText('Fixture rejected the file');
    await expect(input).toHaveValue('New thought');
    await expect(p.getByLabel('Remove attachment')).toHaveCount(0);
    await expect(restore).toBeDisabled();
    expect(await p.evaluate(()=>document.querySelector('.home').scrollWidth<=innerWidth)).toBe(true);
    await input.fill('');
    await click('Restore draft');
    await expect(input).toHaveValue('  Unsent draft  ');
    await expect(p.locator('.photo')).toContainText('private.txt');
    expect(sends).toBe(beforeFailure+2);
    await click('Remove attachment');
    // A stale revision after a reset in another tab cannot carry the old
    // submission over to the new thread.
    await p.route('**/api/chat',async route=>{
      const {revision}=route.request().postDataJSON();
      const changed=await route.fetch({url:origin+'/api/history',postData:{action:'new',revision}});
      expect(changed.ok()).toBe(true);
      await route.fulfill({status:409,json:{error:'Chat changed on another device.'}});
    },{times:1});
    await click('Send message');
    await expect(p.getByText('Show earlier chats')).toBeVisible();
    await expect(p.getByRole('alert')).toContainText('Chat changed');
    await expect(input).toHaveValue('');
    await expect(restore).toHaveCount(0);
    expect(sends).toBe(beforeFailure+3);
    await p.goto(origin+'/?code=fixture&state=test-state');
    await expect(p.getByRole('button',{name:'Enable Gmail filters'})).toBeEnabled();
    await click('Close');
    await p.getByLabel('Message',{exact:true}).fill('Create a Gmail filter for DMARC reports');
    await click('Send message');
    const card=p.getByRole('region',{name:'Gmail filter'});
    await expect(card).toContainText('manage basic mail settings and labels');
    // Simulate the entire permissions round trip locally. Granting access must
    // return to the same draft without submitting it.
    await p.route('https://accounts.google.com/**',route=>route.fulfill({
      contentType:'text/html',body:`<a href="${origin}/?code=fixture&amp;state=filter-state">Grant fixture access</a>`
    }));
    const filters=[];
    p.on('request',r=>{if(r.url().endsWith('/api/gmail-filter'))filters.push(r.postDataJSON())});
    await click('Enable Gmail filters');
    await p.getByRole('link',{name:'Grant fixture access'}).click();
    const review=card.getByRole('button',{name:'Review filter'});
    await expect(review).toBeDisabled();
    await expect(p.getByRole('dialog')).toHaveCount(0);
    await card.getByLabel('Sender email').fill('sender@example.org');
    await card.getByLabel('Subject contains').fill('Report domain');
    await card.getByLabel('Apply label').fill('Mail reports');
    if(engine===chromium)await card.getByLabel('Skip the Inbox').check();
    await expect(review).toBeEnabled();
    expect(await card.evaluate(el=>el.scrollWidth<=el.clientWidth && el.parentElement.scrollWidth<=el.parentElement.clientWidth)).toBe(true);
    if(engine===webkit)await p.setViewportSize({width:390,height:844});
    if(process.env.BOP_FIXTURE_DIR)await p.screenshot({path:process.env.BOP_FIXTURE_DIR+'/'+engine.name()+'-gmail-review.png'});
    let prompt;
    p.once('dialog',d=>{prompt=d.message();return d.dismiss()});
    await review.click();
    expect(prompt).toContain('sender@example.org and with “Report domain”');
    expect(prompt).toContain(engine===chromium?'Skip the Inbox':'Leave the Inbox unchanged');
    expect(prompt).toContain('Mail reports');
    expect(filters).toHaveLength(0);
    p.once('dialog',d=>d.accept());
    await review.click();
    const result=engine===chromium?'Gmail filter created':'Check your filters in Gmail';
    await expect(card).toContainText(result);
    await p.reload();
    await expect(card).toContainText(result);
    await expect(review).toHaveCount(0);
    expect(filters).toHaveLength(1);
    expect(filters[0].confirmed).toBe(true);
    await click('Settings');
    await expect(p.getByText('Gmail filters enabled',{exact:true})).toBeVisible();
    await click('Disconnect');
    await expect(p.getByRole('button',{name:'Connect Google',exact:true})).toBeVisible();
    console.log(engine.name(), 'confirmed, unconfirmed, attachment and stale prompt checks passed');
  }finally{await browser.close()}
}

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
      const host=p.locator('.private-console');
      const loader=host.getByRole('status');
      const holdGrant=async()=>{
        const grant=Promise.withResolvers();
        await p.route('**/api/terminal',grant.resolve,{times:1});
        await click('Terminal');
        await expect(host).toBeVisible();
        await expect(p.locator('.home')).toHaveJSProperty('inert',true);
        await expect(host.locator('iframe')).toHaveCount(0);
        return grant.promise;
      };
      // Back works even before the grant arrives. A late response cannot reopen Terminal.
      const cancelled=await holdGrant();
      await expect(host).toHaveCSS('animation-name','none');
      await expect(loader).toHaveCSS('animation-name','none');
      await host.getByRole('button',{name:'BopBop'}).click();
      await cancelled.fulfill({json:{url:'https://terminal.example.com/'}});
      await expect(p.getByRole('button',{name:'Terminal',exact:true})).toBeEnabled();
      await expect(host).toHaveCount(0);
      await p.emulateMedia({reducedMotion:'no-preference'});
      const denied=await holdGrant();
      await denied.fulfill({status:403,json:{error:'Terminal grant denied.'}});
      await expect(p.getByRole('region',{name:'Chat'}).getByRole('alert')).toHaveText('Terminal grant denied.');
      await expect(host).toHaveCount(0);
      await expect(p.locator('.home')).toHaveJSProperty('inert',false);
      let delayed=true;
      await p.route("https://terminal.example.com/inside",route=>route.fulfill({
        contentType:"text/html",body:`<script>
          onmessage=e=>{if(e.data==='watch-activity'){
            parent.postMessage('terminal-working',e.origin);
            document.querySelector('button').onclick=()=>parent.postMessage('close-terminal',e.origin);
          }};
          if(!${delayed})parent.postMessage('terminal-ready','*');
        </script><button>Back to BopBop</button>`
      }));
      // Sample rendered frames across the handoff, including a fast ready signal.
      const observe=()=>p.evaluate(()=>{
        window.reveal=[];
        requestAnimationFrame(function sample(){
          const frame=document.querySelector('.private-console iframe');
          if(frame?.classList.contains('ready')){
            const opacity=+getComputedStyle(frame).opacity;
            const outgoing=[...document.querySelectorAll('.console-nav,.console-message')];
            const overlap=outgoing.length===2 && outgoing.every(el=>el.inert && +getComputedStyle(el).opacity>0);
            window.reveal.push({opacity,overlap,interactive:document.elementFromPoint(10,10)===frame});
            if(opacity===1)return;
          }
          requestAnimationFrame(sample);
        });
      });
      const embed=p.locator('iframe.ready');
      const back=p.frameLocator('iframe').getByText('Back to BopBop');
      for(const mode of ['slow','fast','reduced']){
        delayed=mode==='slow';
        if(mode==='reduced')await p.emulateMedia({reducedMotion:'reduce'});
        await observe();
        await click('Terminal');
        if(delayed){
          await expect(loader).toHaveCSS('opacity','1');
          const frame=host.locator('iframe');
          await expect(frame).toHaveJSProperty('clientHeight',height);
          await expect(frame).toHaveJSProperty('inert',true);
          await expect(frame).toHaveCSS('opacity','0');
          await back.evaluate(()=>parent.postMessage('terminal-ready','*'));
        }
        await p.waitForFunction(()=>window.reveal.at(-1)?.opacity===1);
        const intermediate=await p.evaluate(()=>window.reveal.filter(f=>f.opacity>0 && f.opacity<1));
        if(mode==='reduced')expect(intermediate).toHaveLength(0);
        else expect(intermediate.some(f=>f.interactive && (!delayed || f.overlap))).toBe(true);
        await expect(embed).toBeVisible();
        await expect(loader).toHaveCount(0);
        await expect(icon).toHaveJSProperty('href', origin + '/bopbop-busy.svg');
        expect(p.url()).toBe(origin+'/');
        await p.setViewportSize({width:390,height:844});
        await expect(p.locator('.console-nav')).toHaveCount(0);
        await expect.poll(()=>embed.evaluate(f=>f.clientHeight)).toBe(844);
        await back.click();
        await expect(p.locator('iframe')).toHaveCount(0);
        await expect(icon).toHaveJSProperty('href', origin + '/bopbop.svg');
      }
      await p.setViewportSize({width,height});
    }
    await p.locator('.brief-button').click();
    await click('This week');
    await expect(p.getByRole('heading',{name:'Week ahead'})).toBeVisible();
    await expect(p.getByRole('heading',{name:'Evening brief'})).toBeVisible();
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
    // Check the initial viewport before Playwright scrolls down to the switches.
    if(name==='alpha')await expect(p.getByRole('button',{name:'Chat heat map'})).toBeInViewport();
    const naughtybot=p.getByRole('switch',{name:'NaughtyBot'});
    await expect(naughtybot).toHaveAttribute('aria-checked','true');
    await naughtybot.click();
    await expect(naughtybot).toHaveAttribute('aria-checked','false');
    await naughtybot.click();
    await expect(naughtybot).toHaveAttribute('aria-checked','true');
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
      await p.emulateMedia({reducedMotion:'no-preference'});
      await click('Terminal heat map');
      await expect(p.locator('iframe.ready')).toBeVisible();
      await expect(p.locator('.private-console')).toHaveCSS('animation-name','none');
      await p.emulateMedia({reducedMotion:'reduce'});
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
    const advice=p.getByLabel('Shredly advice');
    if(name==='alpha'){
      await expect(advice).toHaveValue('auto');
      await advice.selectOption('ask');
      await expect(advice).toHaveValue('ask');
      await expect(p.getByText(/Uses the app’s zero-retention/)).toBeVisible();
    }else await expect(advice).toHaveCount(0);
    await workouts.click();
    await expect(advice).toHaveCount(0);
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
    await p.getByRole('button',{name:/^(Morning|Evening) brief ↗$/}).click();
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
    // Keep the POST hanging until the independent history check succeeds.
    let unstick;
    const stalled=new Promise(resolve=>{unstick=resolve});
    await p.route('**/api/chat',async route=>{
      expect((await route.fetch()).ok()).toBe(true);
      await stalled;
      await route.abort('connectionreset');
    },{times:1});
    await p.getByLabel('Message',{exact:true}).fill('/search public example');
    await click('Send message');
    await expect(p.getByRole('link',{name:'Native page'})).toHaveAttribute('href','https://example.org/native',{timeout:20000});
    unstick();
    // Lose only the response, after the worker has committed the turn.
    const dropReply=async route=>{
      expect((await route.fetch()).ok()).toBe(true);
      await route.abort('connectionreset');
    };
    const input=p.getByLabel('Message',{exact:true});
    let sends=0;
    p.on('request',r=>{if(r.url().endsWith('/api/chat'))sends++});
    await p.route('**/api/chat',dropReply,{times:1});
    await p.getByLabel('Message',{exact:true}).fill('/naughtybot public example');
    await click('Send message');
    await expect(p.getByRole('link',{name:'Source page'})).toHaveAttribute('href','https://example.org/');
    await expect(input).toHaveValue('');
    await expect(p.getByText('/naughtybot public example',{exact:true})).toHaveCount(1);
    expect(sends).toBe(1);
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
    await click('Settings');
    await models.selectOption('cloud:codex');
    await expect(models).toBeEnabled();
    await click('Close');
    await p.locator('input[type=file]').setInputFiles({name:'test.png',mimeType:'image/png',buffer:await p.screenshot()});
    await expect(p.locator('.photo')).toContainText('Photo to Codex · ChatGPT plan');
    await p.route('**/api/vision',dropReply,{times:1});
    await click('Send message');
    await expect(p.locator('article').last()).toHaveText('Codex saw the image');
    await expect(p.locator('.photo')).toHaveCount(0);
    const beforeFailure=sends;
    await p.route('**/api/chat',r=>r.abort('connectionreset'),{times:1});
    await input.fill('Unsent draft');
    await click('Send message');
    await expect(p.getByRole('alert')).toContainText('Couldn’t confirm delivery',{timeout:10000});
    await expect(input).toHaveValue('');
    await click('Restore draft');
    await expect(input).toHaveValue('Unsent draft');
    expect(sends).toBe(beforeFailure+1);
    console.log(engine.name(), 'household checks passed');
  } finally {
    await browser.close();
  }
}

const cookBrowser=await webkit.launch();
try {
  const p=await cookBrowser.newPage({ignoreHTTPSErrors:true,serviceWorkers:'block',
    viewport:{width:390,height:844},isMobile:true,hasTouch:true});
  const click=name=>p.getByRole('button',{name,exact:true}).click();
  const send=async question=>{
    await p.getByLabel('Message',{exact:true}).fill(question);
    await click('Send message');
    await expect(p.locator('article')).toHaveCount(++answers);
  };
  let answers=0;
  await p.goto(origin);
  await p.getByLabel('Username').fill('cook');
  await p.getByLabel('Password or setup code').fill(cookPassword);
  await click('Sign in');
  await expect(p.getByText('My apps')).toBeVisible();
  await send('Potato gratin is in the oven. How do I brown it later?');
  await send('Did u pull up the recipe in stirberry? Please do so- add a note for browning from refrigerator');
  const note=p.getByLabel('Recipe note');
  await expect(note).toHaveValue('browning from refrigerator');
  await expect(p.getByRole('link',{name:'Open recipe in Stirberry'})).toHaveAttribute('href','https://cookbook.example.com/field/?recipe=gratin');
  await note.fill('Check the crust');
  if(process.env.BOP_FIXTURE_DIR)await p.screenshot({path:process.env.BOP_FIXTURE_DIR+'/recipe-note.png'});
  await click('Save note to Stirberry');
  await expect(p.getByText('Saved in Stirberry')).toBeVisible();
  await p.reload();
  await expect(p.getByText('Saved in Stirberry')).toBeVisible();
  await send('Show the notes');
  await expect(p.locator('article').last()).toContainText('Check the crust');
  await send('Show Quizly cards due by deck');
  await expect(p.locator('article').last()).toContainText('Italian · 3 due');
  await expect(p.getByRole('link',{name:'Open deck in Quizly'})).toHaveAttribute('href','https://quizly.me/deck/demo');
  await send('Show my evening brief');
  await expect(p.locator('article').last()).toContainText('Evening brief');
  console.log('WebKit recipe context, direct link, note review, persistence and readback passed');
}finally{
  await cookBrowser.close();
}

// Loose wording goes to the member's model, which reads an app before answering.
const guestBrowser=await webkit.launch();
try {
  const p=await guestBrowser.newPage({ignoreHTTPSErrors:true,serviceWorkers:'block',
    viewport:{width:390,height:844},isMobile:true,hasTouch:true});
  await p.goto(origin);
  await p.getByLabel('Username').fill('guest');
  await p.getByLabel('Password or setup code').fill(readFileSync(dir+'/guest','utf8').trim());
  await p.getByRole('button',{name:'Sign in',exact:true}).click();
  const next=randomUUID();
  await p.getByLabel('New password').fill(next);
  await p.getByRole('button',{name:'Save and sign in',exact:true}).click();
  await expect(p.getByText('My apps')).toBeVisible();
  await p.getByLabel('Message',{exact:true}).fill('whats left to study tonight');
  await p.getByRole('button',{name:'Send message',exact:true}).click();
  for(const reload of [false,true]){
    if(reload)await p.reload();
    const answer=p.locator('article').last();
    await expect(answer).toContainText('Italian has 3 cards due.');
    await expect(answer.locator('strong')).toHaveText('Italian');
    await expect(answer.getByRole('link',{name:'Open Quizly'})).toHaveAttribute('href','https://quizly.me');
    await expect(p.locator('body')).not.toContainText('BOPBOP_TOOL');
  }
  if(process.env.BOP_FIXTURE_DIR)await p.screenshot({path:process.env.BOP_FIXTURE_DIR+'/assistant.png'});
  console.log('WebKit assistant tool answer, formatting, app link and reload passed');
}finally{
  await guestBrowser.close();
}
