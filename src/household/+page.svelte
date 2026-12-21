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
  ];
  const tvIcon='M3 5h18v13H3zM8 21h8m-4-3v3';
  type Profile = {services:Record<string,{state:string;summary:string}>,model:string,asof:number,disabled:string[],pins:string[]};
  type TV = {app:string,power:boolean|null,apps:string[],requests:{name:string,title:string}[]};
  type Turn={user:string,reply:string};
  let session = $state<{name:string,csrf:string}|null>(null);
  let profile = $state<Profile|null>(null), tv = $state<TV|null>(null);
  let username=$state(''),password=$state(''),next=$state(''),setup=$state(false);
  let checking=$state(true),working=$state(false),thinking=$state(false),error=$state(''),notice=$state('');
  let turns=$state<Turn[]>([]),draft=$state(''),title=$state(''),pose=$state<EmoteName>('happy');
  let sheet = $state<HTMLDialogElement>(), transcript = $state<HTMLDivElement>(), prompt = $state<HTMLTextAreaElement>();
  let tab=$state<'settings'|'tv'>('settings'), frame=$state({height:0,top:0,keyboard:false});
  let tvOn=$derived(!profile?.disabled.includes('tv'));
  let displayName=$derived(session?.name ? session.name[0].toUpperCase()+session.name.slice(1) : '');
  function clear(){
    session=null;profile=null;tv=null;turns=[];draft=title=password=username=next='';setup=false;
    working=thinking=false;sheet?.close();pose='happy';notice=error='';
  }
  async function api(path:string,body?:object){
    const token=session?.csrf;
    const r=await fetch('/api/'+path,{method:body?'POST':'GET',cache:'no-store',
      headers:{'Content-Type':'application/json','X-BopBop':'1','X-Session':token??''},
      body:body?JSON.stringify(body):undefined, signal:AbortSignal.timeout(90000)});
    const data=await r.json();
    if(token!==session?.csrf) throw new Error('Session changed.');
    if(!r.ok||data.error){
      if(r.status===401 && session)clear();
      throw new Error(data.error||'Could not connect.');
    }
    return data;
  }
  function failure(e:unknown){
    error=e instanceof Error && !(e instanceof TypeError || e instanceof SyntaxError) ? e.message:'Connection lost. Check your network and retry.';
    pose='puzzled';
  }
  async function run(fn:()=>Promise<void>){
    if(working)return;
    working=true;error=notice='';
    try{await fn()}catch(e){failure(e)}finally{working=false;checking=false}
  }
  async function load(){profile=await api('profile')}
  async function restore(){
    const data=await api('session');
    if(!data.signedIn){clear();return}
    if(session?.csrf!==data.csrf){clear();session=data}
    await load();
  }
  let channel:BroadcastChannel;
  onMount(()=>{
    const stop=watchViewport(v=>frame=v);
    void run(restore);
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
      password=next='';setup=false;session=data;broadcast();pose='winking';await load();pose='happy';
    });
  }
  function logout(){void run(async()=>{await api('logout',{});clear();broadcast()})}
  function change(body:object){void run(async()=>{
    await api('settings',body);await load();tv=null;turns=[];notice='Saved. Started a fresh chat.';pose='happy';
  })}
  function panel(dest:'settings'|'tv'){
    tab=dest;error=notice='';if(!sheet)return;sheet.showModal();sheet.scrollTop=0;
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
  async function send(){
    if(!draft.trim()||thinking||working||!session)return;
    const current=session.csrf;
    const message=draft.trim();
    const history=JSON.stringify(turns.slice(-4)).slice(-6000);
    draft='';error=notice='';thinking=true;pose='thinking';
    turns=[...turns.slice(-29),{user:message,reply:''}];
    await tick();if(transcript)transcript.scrollTop=transcript.scrollHeight;
    try{
      const data=await api('chat',{message,history});
      if(session?.csrf!==current)return;
      pose='happy';
      const strip=new EmoteStripper(name=>pose=name);
      turns[turns.length-1].reply=strip.feed(data.reply)+strip.flush();
    }catch(e){
      if(session?.csrf===current){turns=turns.slice(0,-1);draft ||= message;failure(e)}
    }finally{
      thinking=false;await tick();if(transcript)transcript.scrollTop=transcript.scrollHeight;
    }
  }
  function suggest(text:string){draft=text;prompt?.focus()}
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
<div class={['home',{typing:frame.keyboard,chatting:turns.length}]} style:height={frame.height?frame.height+'px':'100dvh'} style:top={frame.top+'px'}>
  {#if checking}<div class="center" role="status">Opening BopBop…</div>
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
      </form>
    </main>
  {:else}
    <header>{@render brand()}<nav>
      {#if turns.length}<button disabled={thinking} onclick={()=>{turns=[];pose='happy';draft=''}}>{@render icon('M12 5v14M5 12h14')} New chat</button>{/if}
      {#if tvOn}<button aria-label="Living room TV" onclick={()=>panel('tv')}>{@render icon(tvIcon)}<span>TV</span></button>{/if}
      <button aria-label="Settings" onclick={()=>panel('settings')}>{@render icon('M3 7h5m5 0h8M3 17h9m5 0h4M8 4h5v6H8zM12 14h5v6h-5z')}<span>Settings</span></button>
    </nav></header>
    <main class="workspace">
      <section class="conversation" aria-label="Chat">
        <div class="portrait"><Character emote={pose}/></div>
        <div class="log" bind:this={transcript} aria-live="polite">
          {#if !turns.length}
            <div class="intro"><h1>Hi, {displayName}.</h1><p>What’s on your mind?</p>
              <div class="suggestions"><button onclick={()=>suggest('Help me plan my day based on my connected apps.')}>Plan my day ↗</button>
              <button onclick={()=>suggest('What’s new in my connected apps?')}>Catch me up ↗</button></div>
            </div>
          {/if}
          {#each turns as turn}
            <div class="question">{turn.user}</div>
            {#if turn.reply}<article>{@html renderMarkdown(turn.reply)}</article>{:else}<p>Thinking…</p>{/if}
          {/each}
        </div>
        {#if !sheet?.open}{@render feedback()}{/if}
        <form class="compose" onsubmit={e=>{e.preventDefault();void send()}}>
          <textarea bind:this={prompt} rows="1" placeholder="Ask BopBop…" aria-label="Message" maxlength="3000" bind:value={draft}
            onkeydown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing&&(!matchMedia('(pointer:coarse)').matches||e.ctrlKey||e.metaKey)){e.preventDefault();void send()}}}></textarea>
          <button class="primary" disabled={thinking||working||!draft.trim()} aria-label="Send message" onpointerdown={e=>e.preventDefault()}>{@render icon('M12 20V4M5 11l7-7 7 7')}</button>
        </form>
        <small>Local chat · Messages clear when you reload</small>
      </section>
      <aside>
        <h2>My apps</h2>
        {#if profile}
          {#each services as item}

            {#if ['connected','unavailable'].includes(profile.services[item.key].state)}
              <a href={item.url} target="_blank" rel="noreferrer">
                <i class={item.key}>{@render icon(item.icon)}</i><div><b>{item.title}</b><p>{readable(profile.services[item.key].summary)||'Summary unavailable'}</p></div>↗
              </a>
            {/if}
          {/each}
          {#if tvOn}<button onclick={()=>panel('tv')}><i>{@render icon(tvIcon)}</i><div><b>Living room TV</b><p>{tv?tvText():'Power, apps and requests'}</p></div>›</button>{/if}
          <button class="link" onclick={()=>panel('settings')}>Manage connections</button>
        {:else}<button onclick={()=>run(restore)}>Reload connections</button>{/if}
      </aside>
    </main>
  {/if}
</div>

<dialog bind:this={sheet} aria-labelledby="sheet-title" style:max-height={frame.height?Math.max(frame.height-24,140)+'px':'94dvh'} onclose={()=>{notice=error=''}}>
  <div class="sheet-head"><h2 id="sheet-title">{tab==='tv'?'Living room TV':'Settings'}</h2><button aria-label="Close" onclick={()=>sheet?.close()}>{@render icon('M6 6l12 12M18 6 6 18')}</button></div>
  {@render feedback()}
  {#if profile && tab==='settings'}
    <div class="row"><b>{displayName}</b><button disabled={working} onclick={logout}>Sign out</button></div>
    <h3>Connected apps</h3>
    <p>Enabled summaries are included in local chat. Switching a connection or model starts a fresh chat.</p>
    {#each services as item}

      <div class="row"><i class={item.key}>{@render icon(item.icon)}</i><div><b>{item.title}</b><p>{profile.services[item.key].state==='unlinked'?'No linked account':profile.services[item.key].state==='off'?'Disconnected':readable(profile.services[item.key].summary)||'Summary unavailable'}</p>{#if profile.services[item.key].state==='off'}<small>{item.about}</small>{/if}</div>
      {#if profile.services[item.key].state!=='unlinked'}<button role="switch" aria-label={item.title} aria-checked={profile.services[item.key].state!=='off'} disabled={working||thinking} onclick={()=>change({service:item.key,enabled:profile?.services[item.key].state==='off'})}>{profile.services[item.key].state==='off'?'Off':'On'}</button>{/if}</div>
    {/each}
    {#if profile.asof}<small>Last sync {new Date(profile.asof*1000).toLocaleTimeString()}</small>{/if}
    <div class="row"><i>{@render icon(tvIcon)}</i><div><b>Sony TV</b><p>Shared remote and app requests</p></div><button role="switch" aria-label="TV connection" aria-checked={tvOn} disabled={working||thinking} onclick={()=>change({service:'tv',enabled:!tvOn})}>{tvOn?'On':'Off'}</button></div>
    <label>Local chat model<select value={profile.model} disabled={working||thinking} onchange={e=>change({service:'model',model:e.currentTarget.value})}>
      <option value="qwen3:4b">Qwen 3 · 4B</option><option value="gemma3:12b">Gemma 3 · 12B</option></select></label>
    <p>Chat runs on the home computer. Desktop tools, private files and Signal are separate.</p>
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
