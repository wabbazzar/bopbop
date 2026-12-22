<script lang="ts">
  import { onMount, tick } from 'svelte';
  import Character from '../lib/components/Character.svelte';
  import { EmoteStripper, type EmoteName } from '../lib/emote';
  import { renderMarkdown } from '../lib/markdown';
  import { watchViewport } from '../lib/viewport';
  import './home.css';

  const services = [
    {key:'shredly',title:'Shredly',url:'https://shredly.me',about:'Training days and last workout',icon:'M3 9v6m3-9v12m12-12v12m3-9v6M6 12h12'},
    {key:'bopthere',title:'BopThere',url:'https://bopthere.com',about:'Trip count and next departure',icon:'M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 1 1 16 0M15 10a3 3 0 1 1-6 0a3 3 0 1 1 6 0'},
    {key:'quizly',title:'Quizly',url:'https://quizly.me',about:'Deck count and scheduled cards due',icon:'M6 7h15v14H6zM3 17V3h14m-7 11 2 2 5-5'}
    ,{key:'jellyfin',title:'Jellyfin',url:'',about:'Latest movie and library count',icon:'M12 3 2 20h20L12 3Zm0 8-3 5h6l-3-5Z'},
    {key:'immich',title:'Immich',url:'',about:'Photo and video counts · Tailscale',icon:'M3 5h18v14H3zM3 16l6-6 7 7 3-3 2 2M16 8a1 1 0 1 0 .1 0'},
    {key:'folio',title:'Folio',url:'',about:'Library and reading progress · Tailscale',icon:'M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14'},
    {key:'memos',title:'Memos',url:'',about:'Note counts and latest edit · Tailscale',icon:'M4 3h16v13l-5 5H4zM8 9h8M8 13h6M15 21v-5h5'},
    {key:'signal',title:'Signal',url:'',about:'Bridge health and last activity date',icon:'M5 17a9 9 0 1 1 4 3l-6 1 2-4Z'}
  ];
  const tvIcon='M3 5h18v13H3zM8 21h8m-4-3v3';
  type Brief={until:string,shared?:boolean,monday:boolean,date:string,day:string[],week:string[],night:string,google:{ready:boolean,linked:boolean,account:string,issue:string,mail:number|null}};
  type Profile = {terminal:boolean,brief:Brief,services:Record<string,{state:string;summary:string;url?:string}>,model:string,asof:number,disabled:string[],pins:string[]};
  type TV = {app:string,power:boolean|null,apps:string[],requests:{name:string,title:string}[]};
  type Turn={user:string,reply:string,plain?:boolean,thread:number,stamp:number};
  type HistoryState={revision:number,thread:number,turns:Turn[]};
  let revision=$state(-1),thread=$state(0),expanded=$state(false);
  const clock=new Intl.DateTimeFormat(undefined,{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'});
  let photo=$state(''),decoding=$state(false),picker=$state<HTMLInputElement>();
  let session = $state<{name:string,csrf:string}|null>(null);
  let profile = $state<Profile|null>(null), tv = $state<TV|null>(null);
  let username=$state(''),password=$state(''),next=$state(''),setup=$state(false);
  let checking=$state(true),working=$state(false),thinking=$state(false),error=$state(''),notice=$state('');
  let turns=$state<Turn[]>([]),draft=$state(''),title=$state(''),pose=$state<EmoteName|'smiling'>('happy');
  let earlier=$derived(turns.some(t=>t.thread!==thread));
  let active=$derived(turns.some(t=>t.thread===thread));
  let visibleTurns=$derived(expanded?turns:turns.filter(t=>t.thread===thread));
  // Keep playful reactions brief. A new question cancels the previous timer.
  $effect(()=>{
    if(!visibleTurns.length || thinking || pose==='smiling' || error)return;
    const settle=setTimeout(()=>pose='smiling',1400);
    return ()=>clearTimeout(settle);
  });
  let panelOpen=$state(false);
  let terminalUrl=$state(''),terminalReady=$state(false),terminalFrame=$state<HTMLIFrameElement>();
  let terminalWait=$state(false);
  $effect(()=>{
    if(!terminalUrl)return;
    const origin=new URL(terminalUrl).origin;
    function ready(e:MessageEvent){
      if(e.source===terminalFrame?.contentWindow && e.origin===origin && e.data==='terminal-ready')terminalReady=true;
    }
    window.addEventListener('message',ready);
    const timer=setTimeout(()=>terminalWait=true,7000);
    return ()=>{clearTimeout(timer);window.removeEventListener('message',ready)};
  });
  function closeTerminal(){
    terminalUrl='';terminalReady=terminalWait=false;
  }
  let sheet = $state<HTMLDialogElement>(), transcript = $state<HTMLDivElement>(), prompt = $state<HTMLTextAreaElement>();
  let exampleText=$state('');
  let nightTitle=$state(''),nightDay=$state('');
  let signingOut=$state(false),weekly=$state(false);
  let tab=$state<'settings'|'tv'|'brief'>('settings'), frame=$state({height:0,top:0,keyboard:false});
  let tvOn=$derived(!profile?.disabled.includes('tv'));
  let displayName=$derived(session?.name ? session.name[0].toUpperCase()+session.name.slice(1) : '');
  function clear(){
    closeTerminal();photo='';revision=-1;thread=0;expanded=false;session=null;profile=null;tv=null;turns=[];draft=title=password=username=next=nightTitle=nightDay=exampleText='';setup=false;
    working=thinking=false;sheet?.close();pose='happy';notice=error='';
  }
  async function api(path:string,body?:object){
    const token=session?.csrf;
    const r=await fetch('/api/'+path,{method:body?'POST':'GET',cache:'no-store',
      keepalive:!!body && (path==='chat'||path==='history'),
      headers:{'Content-Type':'application/json','X-BopBop':'1','X-Session':token??''},
      body:body?JSON.stringify(body):undefined, signal:AbortSignal.timeout(90000)});
    const data=await r.json();
    if(token!==session?.csrf) throw new Error('Session changed.');
    if(!r.ok||data.error){
      if(r.status===401 && session)clear();
      if(r.status===409 && (path==='chat'||path==='vision'||path==='history'))await syncHistory(true);
      throw new Error(data.error||'Could not connect.');
    }
    return data;
  }
  function failure(e:unknown){
    if(e instanceof Error && e.message==='Session changed.')return;
    error=e instanceof Error && !(e instanceof TypeError || e instanceof SyntaxError) ? e.message:'Connection lost. Check your network and retry.';
    pose='puzzled';
  }
  async function run(fn:()=>Promise<void>){
    if(working)return;
    working=true;error=notice='';
    try{await fn()}catch(e){failure(e)}finally{
      const opening=checking;
      working=false;checking=false;
      if(opening){await tick();if(transcript)transcript.scrollTop=transcript.scrollHeight}
    }
  }
  async function load(){profile=await api('profile')}
  async function syncHistory(force=false,saved?:HistoryState){
    const data:HistoryState=saved??await api('history');
    if(data.revision<revision)return;
    if(!force && data.revision===revision && data.turns.length===turns.length)return;
    if(data.thread!==thread||!data.turns.length)expanded=false;
    revision=data.revision;thread=data.thread;turns=data.turns;
    pose=visibleTurns.length?'smiling':'happy';
    await tick();if(transcript)transcript.scrollTop=transcript.scrollHeight;
  }
  async function loadHome(){await Promise.all([syncHistory(),load()])}
  function resetChat(action:'new'|'delete'){
    if(thinking||working)return;
    if(action==='delete'&&!confirm('Permanently delete all saved chats for your account on every device?'))return;
    void run(async()=>{
      await syncHistory(true,await api('history',{action,revision}));
      draft=photo='';expanded=false;
      if(action==='delete'){notice='Chat history deleted.';sheet?.scrollTo(0,0)}
    });
  }
  async function initial(){
    const params=new URLSearchParams(location.search);
    if(!params.has('state'))return restore();
    history.replaceState(null,'','/');
    const data=await api('session');
    if(!data.signedIn){clear();error='Sign in and start Google setup again.';return}
    session=data;
    try{
      if(!params.has('code'))throw new Error('Google connection cancelled.');
      await api('google',{action:'finish',code:params.get('code'),state:params.get('state')});
      notice='Google connected.';
    }finally{await loadHome();tab='settings';sheet?.showModal();panelOpen=true}
  }
  function google(action:'start'|'disconnect'){
    void run(async()=>{
      const data=await api('google',{action});
      if(action==='start'){
        const url=new URL(data.url);
        if(url.origin!=='https://accounts.google.com')throw new Error('Invalid sign-in address.');
        location.assign(url.href);return
      }
      await loadHome();notice='Google disconnected. You can also remove BopBop in your Google Account.'
    })
  }
  async function restore(){
    const data=await api('session');
    if(!data.signedIn){clear();return}
    if(session?.csrf!==data.csrf){clear();session=data}
    await loadHome();
  }
  let channel:BroadcastChannel;
  onMount(()=>{
    const stop=watchViewport(v=>frame=v);
    void run(initial);
    const visible=()=>{if(!document.hidden && session && !thinking) void run(restore)};
    const timer=setInterval(()=>{if(!document.hidden&&session&&!thinking&&!working&&!sheet?.open) void run(restore)},120000);
    document.addEventListener('visibilitychange',visible);
    channel=new BroadcastChannel('bop-session');
    channel.onmessage=()=>clear();
    return ()=>{stop();clearInterval(timer);channel.close();document.removeEventListener('visibilitychange',visible)};
  });
  function broadcast(){channel.postMessage('changed')}
  async function login(){
    await run(async()=>{
      const data=await api('login',{name:username,password,new:next});
      if(data.setup){setup=true;return}
      password=next='';setup=false;session=data;broadcast();pose='winking';await loadHome();pose=active?'smiling':'happy';
    });
  }
  function terminal(){
    void run(async()=>{
      const url=new URL((await api('terminal',{})).url);
      if(url.protocol!=='https:'||url.username||url.password)throw new Error('Check the private terminal address.');
      url.pathname='/inside';
      terminalReady=terminalWait=false;
      terminalUrl=url.href;
    });
  }
  async function logout(){
    if(signingOut)return;
    signingOut=true;
    const key=session?.csrf;
    try{
      const response=await fetch('/api/logout',{method:'POST',cache:'no-store',signal:AbortSignal.timeout(8000),
        headers:{'Content-Type':'application/json','X-BopBop':'1','X-Session':key??''},body:'{}'});
      if(session?.csrf!==key)return;
      if(!response.ok && response.status!==401)throw new Error();
      clear();broadcast()
    }catch{error='Could not confirm sign-out. Check your connection and retry.'}
    finally{signingOut=false}
  }
  function change(body:object){void run(async()=>{
    await api('settings',body);await loadHome();tv=null;notice='service' in body&&body.service==='terminal'?'Shortcut updated.':'Saved. Started a fresh chat.';pose='happy';
  })}
  function submitExample(){
    void run(async()=>{
      await api('example',{example:exampleText,submit:true});
      exampleText='';notice='Example saved on Ice for up to 35 days.';sheet?.scrollTo(0,0);
    })
  }
  function night(action:'share'|'remove'){
    void run(async()=>{
      await api('night',{action,day:nightDay,title:nightTitle});
      nightTitle=nightDay='';await load();
      notice=action==='share'?'Shared in both BopBop briefs.':'Shared plan removed.';
    })
  }
  function panel(dest:'settings'|'tv'|'brief'){
    if(dest==='brief')weekly=!!profile?.brief?.monday;
    tab=dest;error=notice='';if(!sheet)return;if(!sheet.open)sheet.showModal();panelOpen=true;sheet.scrollTop=0;
    if(dest==='tv')command('status');
    else void run(load);
  }
  function command(action:string,name=''){
    void run(async()=>{
      tv=await api('tv',{action,name});pose='happy';
      if(action==='pin')await load();
      if(action==='request'){notice='Added to household requests.';title=''}
      if(action==='store')notice='Check the Play Store on the TV to finish installing.';
    })
  }
  async function attachImage(file?:File){
    if(!file||!session||decoding||thinking)return;
    const token=session.csrf;
    const src=URL.createObjectURL(file);
    decoding=true;error='';
    try{
      if(file.size>20*1024*1024)throw new Error();
      const img=new Image();img.src=src;await img.decode();
      if(session?.csrf!==token)return;
      const canvas=document.createElement('canvas'),ctx=canvas.getContext('2d')!;
      const scale=Math.min(1,1440/Math.max(img.width,img.height));
      canvas.width=Math.max(1,Math.round(img.width*scale));canvas.height=Math.max(1,Math.round(img.height*scale));
      ctx.fillStyle='white';ctx.fillRect(0,0,canvas.width,canvas.height);ctx.drawImage(img,0,0,canvas.width,canvas.height);
      const encoded=canvas.toDataURL('image/jpeg',.88);
      photo=encoded.length<1650000?encoded:canvas.toDataURL('image/jpeg',.66);
      if(photo.length>1650000){photo='';throw new Error()}
    }catch{if(session?.csrf===token)error='Choose a smaller image in a supported format.'}
    finally{decoding=false;URL.revokeObjectURL(src)}
  }
  async function send(){
    if((!draft.trim()&&!photo)||decoding||thinking||working||!session)return;
    const current=session.csrf;
    const image=photo;photo='';
    const message=draft.trim()||'Describe this image.';
    const previous=turns;
    draft='';error=notice='';thinking=true;pose='thinking';
    expanded=false;turns=[...turns.slice(-29),{user:(image?'📷 ':'')+message,reply:'',thread,stamp:Date.now()/1000}];
    await tick();if(transcript)transcript.scrollTop=transcript.scrollHeight;
    try{
      const data=await api(image?'vision':'chat',{message,revision,image:image?image.split(',')[1]:undefined});
      if(session?.csrf!==current)return;
      revision=data.revision;turns[turns.length-1].stamp=data.stamp;
      pose='smiling';
      if(data.plain){turns[turns.length-1].plain=true;turns[turns.length-1].reply=data.reply;return}
      const strip=new EmoteStripper(name=>{
        if(['winking','laughing','lovesick','puzzled','sleepy'].includes(name))pose=name;
      });
      turns[turns.length-1].reply=strip.feed(data.reply)+strip.flush();
    }catch(e){
      if(session?.csrf===current){
        if(turns.at(-1)?.reply==='')turns=previous;
        draft ||= message;photo ||= image;failure(e)
      }
    }finally{
      thinking=false;await tick();if(transcript)transcript.scrollTop=transcript.scrollHeight;
    }
  }

  function readable(summary:string){
    return summary.replace(/\d{4}-\d{2}-\d{2}/g,date=>new Date(date+'T12:00:00').toLocaleDateString(undefined,{month:'short',day:'numeric',year:'numeric'}).replaceAll(' ',' '));
  }
  function tvText(){return tv?.power==null?'Couldn’t reach the Sony':tv.power?'On · '+tv.app:'Off'}
</script>

{#snippet icon(d:string)}
  <svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.85" aria-hidden="true"><path {d}/></svg>
{/snippet}
{#snippet feedback()}
  {#if error}<p role="alert">{error}</p>{:else if notice}<p role="status">{notice}</p>{/if}
{/snippet}
{#snippet brand()}<strong class="mark">BopBop<span>.</span></strong>{/snippet}
<div inert={!!terminalUrl} class={['home',{typing:frame.keyboard,chatting:visibleTurns.length}]} style:height={frame.height?frame.height+'px':'100dvh'} style:top={frame.top+'px'}>
  {#if signingOut}<div class="center" role="status">Signing out…</div>
  {:else if checking}<div class="center" role="status">Opening BopBop…</div>
  {:else if !session}
    <main class="welcome">
      <div class="scene"><div class="mascot"><Character emote={working?'thinking':pose}/></div>{@render brand()}</div>
      <form class="login" onsubmit={e=>{e.preventDefault();void login()}}>
        <h1>{setup?'Choose your password':'Welcome home'}</h1>
        <p>{setup?'Use at least 15 characters. Your setup code works once.':'Sign in to chat and use your connected apps.'}</p>
        {#if !setup}
          <label>Username<input required bind:value={username} autocapitalize="none" autocomplete="username" spellcheck="false" maxlength="40"/></label>
          <label>Password or setup code<input type="password" required bind:value={password} autocomplete="current-password" maxlength="256"/></label>
        {:else}
          <label>New password<input type="password" required bind:value={next} minlength="15" maxlength="256" autocomplete="new-password"/></label>
          <button type="button" class="link" onclick={()=>{setup=false;password=next=''}}>Use a different account</button>
        {/if}
        {@render feedback()}
        <button class="primary" disabled={working}>{working?'Checking…':setup?'Save and sign in':'Sign in'} {@render icon('M5 12h14m-6-6 6 6-6 6')}</button>
        <div class="info-links"><a href="/about" data-sveltekit-reload>About BopBop</a><a href="/privacy" data-sveltekit-reload>Privacy</a></div>
      </form>
    </main>
  {:else}
    <header>{@render brand()}<nav>
      {#if active}<button aria-label="New chat" disabled={thinking||working} onclick={()=>resetChat('new')}>{@render icon('M12 5v14M5 12h14')}<span class="new-label">New chat</span></button>{/if}
      {#if profile?.terminal && !profile.disabled.includes('terminal')}<button aria-label="Terminal" title="Terminal · Tailscale" disabled={working||thinking} onclick={terminal}>{@render icon('M3 4h18v16H3zM6 8l4 4-4 4m7 0h5')}<span>Terminal</span></button>{/if}
      {#if tvOn}<button aria-label="Living room TV" onclick={()=>panel('tv')}>{@render icon(tvIcon)}<span>TV</span></button>{/if}
      <button aria-label="Settings"  onclick={()=>panel('settings')}>{@render icon('M3 7h5m5 0h8M3 17h9m5 0h4M8 4h5v6H8zM12 14h5v6h-5z')}<span>Settings</span></button>
    </nav></header>
    <main class="workspace">
      <section class="conversation" aria-label="Chat">
        <div class="portrait"><Character emote={pose}/></div>
        <div class="log" bind:this={transcript} aria-live="polite">
          {#if earlier}
            <button class="link previous" aria-expanded={expanded} onclick={()=>expanded=!expanded}>{expanded?'Hide earlier chats':'Show earlier chats'}</button>
          {/if}
          {#if !visibleTurns.length}
            <div class="intro"><h1>Hi, {displayName}.</h1><p>What’s on your mind?</p>
              {#if profile?.brief}
                <button class="brief-button" onclick={()=>panel('brief')}>
                  <strong>{profile.brief.monday?'Monday brief':'Today’s brief'} <span>↗</span></strong>
                  <span>{profile.brief.day[0]}</span>
                  <span>{profile.brief.night}</span>
                </button>
              {/if}
            </div>
          {/if}
          {#each visibleTurns as turn,i}
            {#if i===0||turn.thread!==visibleTurns[i-1].thread||new Date(turn.stamp*1000).toDateString()!==new Date(visibleTurns[i-1].stamp*1000).toDateString()}
              <div class="chat-date">{turn.thread===thread?'Current chat':'Earlier chat'} · {clock.format(turn.stamp*1000)}</div>
            {/if}
            <div class="question">{turn.user}</div>
            {#if turn.reply}<article>{#if turn.plain}<div class="literal">{turn.reply}</div>{:else}{@html renderMarkdown(turn.reply)}{/if}</article>{:else}<p>Thinking…</p>{/if}
          {/each}
        </div>
        {#if !panelOpen}{@render feedback()}{/if}
        {#if photo}<div class="photo"><img src={photo} alt="Attachment preview"><small>Gemma 3 · Image used once</small><button aria-label="Remove image" onclick={()=>photo=''}>×</button></div>{/if}
        <input hidden type="file" accept="image/*" bind:this={picker} onchange={e=>{void attachImage(e.currentTarget.files?.[0]);e.currentTarget.value=''}}/>
        <form class="compose" onsubmit={e=>{e.preventDefault();void send()}}>
          <button type="button" class="link" aria-label="Attach image" disabled={thinking||decoding} onclick={()=>picker?.click()}>{@render icon('M3 5h18v14H3zM3 16l5-5 5 5 3-3 5 5M16 8h.01')}</button>
          <textarea onpaste={e=>{const file=e.clipboardData?.files[0];if(file?.type.startsWith('image/')){e.preventDefault();void attachImage(file)}}} bind:this={prompt} rows="1" placeholder="Ask BopBop…" aria-label="Message" maxlength="3000" bind:value={draft}
            onkeydown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing&&(!matchMedia('(pointer:coarse)').matches||e.ctrlKey||e.metaKey)){e.preventDefault();void send()}}}></textarea>
          <button class="primary" disabled={decoding||thinking||working||(!draft.trim()&&!photo)} aria-label="Send message" onpointerdown={e=>e.preventDefault()}>{@render icon('M12 20V4M5 11l7-7 7 7')}</button>
        </form>
        <small>{#if visibleTurns.length && profile?.brief}<button class="link brief-link" onclick={()=>panel('brief')}>Morning brief ↗</button>{/if}Up to 30 exchanges · 35 days</small>
      </section>
      <aside>
        <h2>My apps</h2>
        {#if profile}
          {#each services as item}

            {#if ['connected','unavailable'].includes(profile.services[item.key].state)}
              {#snippet itemDetails(detail:string)}
                <i class={item.key}>{@render icon(item.icon)}</i><div><b>{item.title}</b><p>{readable(detail)||'Summary unavailable'}</p></div>
              {/snippet}
              {#if item.url||profile.services[item.key].url}<a href={item.url||profile.services[item.key].url} target="_blank" rel="noreferrer">{@render itemDetails(profile.services[item.key].summary)}↗</a>
              {:else}<button onclick={()=>panel('settings')}>{@render itemDetails(profile.services[item.key].summary)}›</button>{/if}
            {/if}
          {/each}
          {#if tvOn}<button onclick={()=>panel('tv')}><i>{@render icon(tvIcon)}</i><div><b>Living room TV</b><p>{tv?tvText():'Power, apps and requests'}</p></div>›</button>{/if}
          <button class="link" onclick={()=>panel('settings')}>Manage connections</button>
        {:else}<button onclick={()=>run(restore)}>Reload connections</button>{/if}
      </aside>
    </main>
  {/if}
</div>

<dialog class={{settings:tab==='settings'}} bind:this={sheet} aria-labelledby="sheet-title" style:max-height={frame.height?Math.max(frame.height-24,140)+'px':'94dvh'} onclose={()=>{panelOpen=false;notice=error=''}}>
  <div class="sheet-head"><h2 id="sheet-title">{tab==='tv'?'Living room TV':tab==='brief'?'Morning brief':'Settings'}</h2>
    <button class="dismiss" aria-label="Close" onclick={()=>sheet?.close()}>{@render icon('M6 6l12 12M18 6 6 18')}</button>
    {#if tab==='settings' && session}
      <div class="account">
        <span class="avatar" aria-hidden="true">{displayName.slice(0,1)}</span>
        <b>{displayName}</b>
        <button class="link" disabled={signingOut} onclick={logout}>{signingOut?'Signing out…':'Sign out'}</button>
      </div>
    {/if}
  </div>
  {@render feedback()}
  {#if profile && tab==='brief'}
    <div class="controls">
      <button class={{primary:!weekly}} aria-pressed={!weekly} onclick={()=>weekly=false}>Today</button>
      <button class={{primary:weekly}} aria-pressed={weekly} onclick={()=>weekly=true}>This week</button>
    </div>
    <h3>{readable(profile.brief.date)} · Central time</h3>
    {#if weekly}
      <h3>Week ahead</h3>
      {#each profile.brief.week as line}<p class="entry">{line}</p>{/each}
    {/if}
    <h3>Today</h3>
    {#each profile.brief.day as line}<p class="entry">{line}</p>{/each}
    <h3>Date night</h3><p class="entry">{profile.brief.night}</p>
    {#if profile.brief.shared===undefined}
      <details><summary>Plan an evening together</summary>
        <form onsubmit={e=>{e.preventDefault();night('share')}}>
          <label>Evening this week<input type="date" min={profile.brief.date} max={profile.brief.until} required bind:value={nightDay}/></label>
          <label>Plan to share<input bind:value={nightTitle} maxlength="90" placeholder="Dinner and a walk" required/></label>
          <p>Both accounts will see this through Sunday. No calendar edits or reservations.</p>
          <button class="primary" disabled={working||!nightDay||!nightTitle.trim()}>Share in both briefs</button>
        </form>
      </details>
    {:else if profile.brief.shared}<button class="link" disabled={working} onclick={()=>night('remove')}>Remove shared plan</button>{/if}
    {#if profile.services.bopthere.state==='connected'}<a class="more" href="https://bopthere.com" target="_blank" rel="noreferrer">Open BopThere ↗</a>{/if}
    <button class="link" onclick={()=>panel('settings')}>Manage connections</button>
  {:else if profile && tab==='settings'}
    <div class="settings-grid">
      <section aria-label="Google account">
        <h3>Gmail &amp; Google Calendar</h3>
        <p>Your morning brief includes unread mail counts and events. BopBop checks the past 90 days for date-night ideas.</p>
        <div class="controls google-controls">
          {#if profile.brief.google.linked}<b>{profile.brief.google.account}</b><button onclick={()=>google('disconnect')} disabled={working||thinking}>Disconnect</button>{/if}
          {#if !profile.brief.google.linked || profile.brief.google.issue}<button class="primary" disabled={working||thinking||!profile.brief.google.ready} onclick={()=>google('start')}>{profile.brief.google.linked?'Reconnect Google':'Connect Google'}</button>{/if}
        </div>
        {#if profile.brief.google.issue}<p class="entry">{profile.brief.google.issue}</p>{/if}
        <small>Read-only. Email bodies stay in Gmail. {#if !profile.brief.google.linked || profile.brief.google.issue}Linking starts a new chat. {/if} <a href="/privacy" target="_blank" rel="noreferrer">Privacy policy</a></small>
      </section>
      <section class="connections" aria-label="Connections">
        <h3>Connected apps</h3>
        <p>Manage chat summaries and app shortcuts.</p>
        {#each services as item}
          {#if profile.services[item.key].state!=='unlinked'||item.key==='quizly'}
          <div class="row"><i class={item.key}>{@render icon(item.icon)}</i><div><b>{item.title}</b><p>{profile.services[item.key].state==='unlinked'?'No linked account':profile.services[item.key].state==='unavailable'?'Summary unavailable':item.about}</p></div>
          {#if profile.services[item.key].state!=='unlinked'}<button role="switch" aria-label={item.title} aria-checked={profile.services[item.key].state!=='off'} disabled={working||thinking} onclick={()=>change({service:item.key,enabled:profile?.services[item.key].state==='off'})}></button>{/if}</div>
          {/if}
        {/each}
        {#if profile.terminal}
          <div class="row"><i>{@render icon('M3 4h18v16H3zM6 8l4 4-4 4m7 0h5')}</i>
            <div><b>Terminal</b><p>Show shortcut · Tailscale and passkey</p></div>
            <button role="switch" aria-label="Terminal shortcut" aria-checked={!profile.disabled.includes('terminal')} disabled={working||thinking} onclick={()=>change({service:'terminal',enabled:profile?.disabled.includes('terminal')})}></button>
          </div>
        {/if}
        <div class="row"><i>{@render icon(tvIcon)}</i><div><b>Sony TV</b><p>Shared remote and app requests</p></div><button role="switch" aria-label="TV connection" aria-checked={tvOn} disabled={working||thinking} onclick={()=>change({service:'tv',enabled:!tvOn})}></button></div>
        {#if profile.asof}<small class="sync">Last sync {new Date(profile.asof*1000).toLocaleTimeString()}</small>{/if}
      </section>
      <section aria-label="Chat and privacy">
        <label class="model">Local chat model<select value={profile.model} disabled={working||thinking} onchange={e=>change({service:'model',model:e.currentTarget.value})}>
          <option value="qwen3:4b">Qwen 3 · 4B</option><option value="gemma3:12b">Gemma 3 · 12B</option></select></label>
        <small>Changing your model or connections starts a new chat.</small>
        <h3>Chat &amp; privacy</h3>
        <p>Ice saves your last 30 exchanges for up to 35 days. New chat keeps earlier messages out of context. The model sees up to four previous exchanges in this chat, excluding direct lookups.</p>
        <p>Monthly reviews include activity totals and examples you share. Linking or disconnecting Google removes saved brief lookups.</p>
        {#if turns.length}<button class="link delete-history" disabled={thinking||working} onclick={()=>resetChat('delete')}>Delete chat history</button>{/if}
        <details><summary>Share an example for review</summary>
          <form onsubmit={e=>{e.preventDefault();submitExample()}}>
            <p>Optional. Only the text you type below is saved for the owner to review on Ice for up to 35 days. Leave out personal details and passwords.</p>
            <label>Question and expected result<textarea class="sample" rows="3" bind:value={exampleText} required minlength="5" maxlength="500"></textarea></label>
            <button class="primary" disabled={working||exampleText.trim().length<5}>Save example for review</button>
          </form>
        </details>
      </section>
    </div>
  {:else if tab==='tv'}
    <p role="status">{working?'Contacting the Sony…':tv?tvText():'Check the TV connection.'}</p>
    <div class="controls">
      <button onclick={()=>command('status')} disabled={working}>Refresh</button>
      {#if tv?.power!=null}
      <button disabled={working||!tv.power} onclick={()=>command('home')}>Home</button>
      <button class="primary" disabled={working} onclick={()=>command(tv?.power?'off':'on')}>Turn {tv.power?'off':'on'}</button>
      {/if}
    </div>
    <h3>Household requests</h3><p>Request an app for both of you. Finish installing it on the TV.</p>
    <form class="controls" onsubmit={e=>{e.preventDefault();command('request',title.trim())}}>
      <input aria-label="App name" placeholder="App name" maxlength="48" required bind:value={title}/>
      <button disabled={working||!title.trim()}>Request</button>
    </form>
    {#each tv?.requests??[] as req}
      <div class="row"><div><b>{req.title}</b><p>{req.name}</p></div>
      <button disabled={!tv?.power||working} onclick={()=>command('store',req.title)}>Find on TV</button>
      {#if req.name===session?.name}<button disabled={working} onclick={()=>command('cancel',req.title)}>Remove</button>{/if}</div>
    {/each}
    <h3>Quick launch</h3>
    <p>Open an app on the TV. Pin favorites to the top of your remote.</p>
    {#each [...(profile?.pins??[]),...(tv?.apps??[]).filter(a=>!profile?.pins.includes(a))] as app}

      <div class="app-line"><button disabled={working||!tv?.power} onclick={()=>command('launch',app)}>{app} ↗</button><button class="link" disabled={working} aria-label={(profile?.pins.includes(app)?'Unpin ':'Pin ')+app} onclick={()=>command('pin',app)}>{profile?.pins.includes(app)?'★ Pinned':'☆ Pin'}</button></div>
    {/each}
  {/if}
</dialog>

{#if terminalUrl}
  <section class="private-console" aria-label="Private terminal" style:height={frame.height?frame.height+'px':'100dvh'} style:top={frame.top+'px'}>
    <div class="console-nav">
      <button onclick={closeTerminal}>{@render icon('M15 5l-7 7 7 7')} BopBop</button>
      <span>Private terminal</span>
    </div>
    {#if !terminalReady}
      <div class="console-message" role="status">
        {#if terminalWait}
          <p>Check Tailscale and allow local network access if your browser asks.</p>
          <button disabled={working} onclick={terminal}>Retry</button>
          <a href={terminalUrl.replace('/inside#','/#')} rel="noreferrer" target="_blank">Open separately</a>
        {:else}<p>Opening Terminal…</p>{/if}
      </div>
    {/if}
    <iframe bind:this={terminalFrame} class={{ready:terminalReady}} title="BopBop Terminal" src={terminalUrl}
      allow="publickey-credentials-get; publickey-credentials-create; clipboard-read; clipboard-write; local-network; local-network-access"
      referrerpolicy="no-referrer"></iframe>
  </section>
{/if}
