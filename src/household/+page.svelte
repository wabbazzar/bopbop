<script lang="ts">
  import AppUpdate from '../lib/components/AppUpdate.svelte';
  import { trackUsage } from '../lib/usage';
  import { setTabBusy } from '../lib/favicon';
  import { onMount, tick } from 'svelte';
  import { fade } from 'svelte/transition';
  import Character from '../lib/components/Character.svelte';
  import { EmoteStripper, type EmoteName } from '../lib/emote';
  import { renderMarkdown } from '../lib/markdown';
  import { watchViewport } from '../lib/viewport';
  import './home.css';
  import { localStore, showLibrary, serveChatFiles, chatFile, extractText, kind } from '../lib/artifacts';

  const services = [
    {key:'stirberry',title:'Stirberry',url:'',about:'Saved recipes, timing and kitchen notes',icon:'M5 8Q2 13 10 21Q12 23 14 21Q22 13 19 8Q15 5 12 8Q8 5 5 8ZM12 8L10 2M12 7L17 3M8 12h.1M15 12h.1M12 16h.1'},
    {key:'shredly',title:'Shredly',url:'https://shredly.me',about:'Training days and last workout',icon:'M3 9v6m3-9v12m12-12v12m3-9v6M6 12h12'},
    {key:'bopthere',title:'BopThere',url:'https://bopthere.com',about:'Trip count and next departure',icon:'M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 1 1 16 0M15 10a3 3 0 1 1-6 0a3 3 0 1 1 6 0'},
    {key:'quizly',title:'Quizly',url:'https://quizly.me',about:'Deck count and scheduled cards due',icon:'M6 7h15v14H6zM3 17V3h14m-7 11 2 2 5-5'}
    ,{key:'jellyfin',title:'Jellyfin',url:'',about:'Latest movie and library count',icon:'M12 3 2 20h20L12 3Zm0 8-3 5h6l-3-5Z'},
    {key:'immich',title:'Immich',url:'',about:'Photo and video counts · Tailscale',icon:'M3 5h18v14H3zM3 16l6-6 7 7 3-3 2 2M16 8a1 1 0 1 0 .1 0'},
    {key:'folio',title:'Folio',url:'',about:'Library and reading progress · Tailscale',icon:'M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14'},
    {key:'memos',title:'Memos',url:'',about:'Note counts and latest edit · Tailscale',icon:'M4 3h16v13l-5 5H4zM8 9h8M8 13h6M15 21v-5h5'},
    {key:'naughtybot',title:'NaughtyBot',url:'',about:'Checks for personal details, then searches Brave through Proton VPN in Canada. Local and OpenRouter models use it for web searches. Use /naughtybot with any model.',icon:'M10 3a7 7 0 1 0 0 14a7 7 0 1 0 0-14ZM15 15l6 6M3 10h14M10 3q-6 7 0 14q6-7 0-14'},
    {key:'signal',title:'Signal',url:'',about:'Bridge health and last activity date',icon:'M5 17a9 9 0 1 1 4 3l-6 1 2-4Z'}
  ];
  const tvIcon='M3 5h18v13H3zM8 21h8m-4-3v3';
  type Brief={until:string,showEvening?:boolean,evening?:string[],shared?:boolean,monday:boolean,date:string,day:string[],week:string[],night:string,google:{ready:boolean,linked:boolean,writable:boolean,filters:boolean,account:string,issue:string,mail:number|null}};
  type Profile = {agents:Record<string,{name:string,model:string,route:string,mode:string}>,toolApps?:string[],toolHelp?:Record<string,string>,autoCalendar?:boolean,usage:boolean,usageReady:boolean,terminal:boolean,brief:Brief,services:Record<string,{state:string;summary:string;url?:string}>,model:string,models:Record<string,string>,cloud:Record<string,string>,vision:string,webSearch:string,asof:number,disabled:string[],pins:string[]};
  type TV = {app:string,power:boolean|null,apps:string[],requests:{name:string,title:string}[]};
  type CalendarDraft={kind?:'event',id:string,title:string,start:string,minutes:number,created?:boolean};
  type NoteDraft={kind:'note',id:string,title:string,recipe:string,text:string,created?:boolean};
  type FilterDraft={kind:'filter',id:string,sender:string,subject:string,label:string,archive:boolean,submitted?:boolean,created?:boolean};
  type Turn={edited?:boolean,via?:string,draft?:CalendarDraft|NoteDraft|FilterDraft,appRefs?:Record<string,string>,user:string,reply:string,artifact?:string,plain?:boolean,thread:number,stamp:number};
  type HistoryState={revision:number,thread:number,turns:Turn[]};
  let revision=$state(-1),thread=$state(0),expanded=$state(false);
  const clock=new Intl.DateTimeFormat(undefined,{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'});
  let photo=$state(''),decoding=$state(false),picker=$state<HTMLInputElement>();
  let blockedPaste=$state(false),attachment=$state<File>(), textFile=$state(''), pasteNote=$state(''), menu=$state<HTMLDialogElement>();
  // Only the current tab can recover an unconfirmed submission. The
  // editable prompt and any new attachment always belong to the next turn.
  let unconfirmed=$state<{draft:string,photo:string,attachment?:File,textFile:string}>();
  let library:HTMLDialogElement|undefined;
  let textSize=$state(100),privateView=$state<'terminal'|'artifacts'|'usage'>('terminal');
  const sizes=[90,100,110,120,135,150];
  function resizeText(value:number){
    textSize=sizes.includes(value)?value:100;
    if(session)localStorage.setItem('bop-text-'+session.name,String(textSize));
  }
  $effect(()=>{
    const name=session?.name;
    resizeText(name?Number(localStorage.getItem('bop-text-'+name)):100);
  });
  $effect(()=>{
    document.documentElement.style.fontSize=textSize+'%';
    return ()=>{document.documentElement.style.fontSize=''};
  });
  const files=localStore('/api/artifacts',()=>({'X-BopBop':'1','X-Session':session?.csrf||''}),clear);
  function discard(){photo=textFile='';attachment=undefined}
  function artifacts(initial?:string){
    menu?.close();
    if(!session||library?.open)return;
    library=showLibrary({
      store:files,initial,attach:thinking?undefined:file=>void attach(file),
      unlock:profile?.terminal&&!profile.disabled.includes('terminal')&&!thinking?
        ()=>{library?.close();terminal('artifacts')}:undefined
    });
  }
  async function saveNote(){
    const file=new File([pasteNote],'Pasted text.txt',{type:'text/plain'});
    try{await files.upload(file);pasteNote='';notice='Pasted text saved in Recent.'}catch(e){failure(e)}
  }
  function pasted(e:ClipboardEvent){
    const file=e.clipboardData?.files[0];
    if(file){e.preventDefault();void attach(file);return}
    const text=e.clipboardData?.getData('text/plain')||'';
    blockedPaste=false;pasteNote=text.length>=800?text:'';
    if(text.length+draft.length>3000){
      e.preventDefault();blockedPaste=true;pasteNote=text;
      error='This paste exceeds the message limit. Save it in Artifacts or attach it as a file.';
    }
  }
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
  let terminalWait=$state(false),terminalBusy=$state(false);
  let openingTerminal=$state<AbortController>();
  let showConsole=$derived(!!openingTerminal || !!terminalUrl);
  // Svelte keeps outgoing controls mounted and inert while the iframe fades in.
  function dismissLoader(node:HTMLElement){
    const animate=privateView==='terminal' && matchMedia('(prefers-reduced-motion: no-preference)').matches;
    return fade(node,{duration:animate?300:0});
  }
  $effect(()=>setTabBusy(thinking || terminalBusy));
  $effect(()=>{
    if(!terminalUrl)return;
    const origin=new URL(terminalUrl).origin;
    let channel:MessageChannel|undefined;
    const token=session?.csrf;
    function ready(e:MessageEvent){
      if(e.source!==terminalFrame?.contentWindow || e.origin!==origin)return;
      if(e.data==='terminal-ready'){
        terminalReady=true;
        terminalBusy=false;
        terminalFrame?.contentWindow?.postMessage('watch-activity',origin);
        if(privateView==='usage')return;
        channel?.port1.close();
        channel=new MessageChannel();
        serveChatFiles(channel.port1,files);
        terminalFrame?.contentWindow?.postMessage('chat-files',origin,[channel.port2]);
      }
      if(token!==session?.csrf)return;
      if(e.data?.action==='chat-attachment'&&e.data.file instanceof File){
        closeTerminal();void attach(e.data.file);
      }else if(e.data==='close-library'||e.data==='close-terminal'){
        closeTerminal();
      }
      if(e.data==='terminal-working'||e.data==='terminal-idle')terminalBusy=e.data==='terminal-working';
    }
    window.addEventListener('message',ready);
    const timer=setTimeout(()=>terminalWait=true,7000);
    return ()=>{channel?.port1.close();clearTimeout(timer);window.removeEventListener('message',ready)};
  });
  function closeTerminal(restoreSettings=true){
    const backToSettings=privateView==='usage' && !!terminalUrl;
    openingTerminal?.abort();openingTerminal=undefined;
    terminalUrl='';terminalBusy=terminalReady=terminalWait=false;
    if(restoreSettings && backToSettings && session && profile)panel('settings');
  }
  let sheet = $state<HTMLDialogElement>(), transcript = $state<HTMLDivElement>(), prompt = $state<HTMLTextAreaElement>();
  let exampleText=$state('');
  let nightTitle=$state(''),nightDay=$state('');
  let signingOut=$state(false),weekly=$state(false);
  let tab=$state<'settings'|'tv'|'brief'>('settings'), frame=$state({height:0,top:0,keyboard:false});
  let tvOn=$derived(!profile?.disabled.includes('tv'));
  let displayName=$derived(session?.name ? session.name[0].toUpperCase()+session.name.slice(1) : '');
  let usage:ReturnType<typeof trackUsage>|undefined;
  function clear(){
    usage?.stop(); usage=undefined;unconfirmed=undefined;
    closeTerminal(false);library?.close();menu?.close();discard();pasteNote='';revision=-1;thread=0;expanded=false;session=null;profile=null;tv=null;turns=[];draft=title=password=username=next=nightTitle=nightDay=exampleText='';setup=false;
    working=thinking=false;sheet?.close();pose='happy';notice=error='';
  }
  class ResponseError extends Error {
    readonly status:number;
    constructor(status:number,message:string){super(message);this.status=status}
  }
  async function api(path:string,body?:object,turn?:string,cancel?:AbortSignal){
    const token=session?.csrf;
    const timeout=AbortSignal.timeout(turn?5000:150000);
    const r=await fetch('/api/'+path,{method:body?'POST':'GET',cache:'no-store',
      keepalive:!!body && path==='history',
      headers:{'Content-Type':'application/json','X-BopBop':'1','X-Session':token??'',...(turn?{'X-Turn':turn}:{})},
      body:body?JSON.stringify(body):undefined, signal:cancel?AbortSignal.any([timeout,cancel]):timeout});
    const data=await r.json();
    if(token!==session?.csrf) throw new Error('Session changed.');
    if(!r.ok||data.error){
      if(r.status===401 && session)clear();
      if(r.status===409 && path==='history')await Promise.all([syncHistory(true),load()]);
      throw new ResponseError(r.status,data.error||'Could not connect.');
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
  async function load(){
    profile=await api('profile');
    if(profile?.usage && session){
      usage ??= trackUsage('/api/usage',{'X-BopBop':'1','X-Session':session.csrf});
    }else{usage?.stop();usage=undefined}
  }
  async function syncHistory(force=false,saved?:HistoryState){
    const data:HistoryState=saved??await api('history');
    if(data.revision<revision)return;
    if(!force && data.revision===revision && data.turns.length===turns.length)return;
    if(data.thread!==thread)unconfirmed=undefined;
    if(data.thread!==thread||!data.turns.length)expanded=false;
    revision=data.revision;thread=data.thread;turns=data.turns;
    pose=visibleTurns.length?'smiling':'happy';
    await tick();if(transcript)transcript.scrollTop=transcript.scrollHeight;
  }
  async function loadHome(){await Promise.all([syncHistory(),load()])}
  function resetChat(action:'new'|'delete'){
    if(thinking||working)return;
    if(action==='delete'&&!confirm('Permanently delete all saved chats and briefs for your account on every device?'))return;
    void run(async()=>{
      await syncHistory(true,await api('history',{action,revision}));
      discard();draft=pasteNote='';expanded=false;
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
    let upgraded=false;
    try{
      if(!params.has('code'))throw new Error('Google connection cancelled.');
      const result=await api('google',{action:'finish',code:params.get('code'),state:params.get('state')});
      upgraded=result.upgrade;
      notice='Google connected.';
    }finally{
      await loadHome();
      const last=visibleTurns.at(-1)?.draft;
      if(upgraded && profile?.brief.google.filters && last?.kind==='filter' && !last.submitted && !last.created){
        notice='';
      }else{tab='settings';sheet?.showModal();panelOpen=true}
    }
  }
  const eventClock=new Intl.DateTimeFormat('en-US',{timeZone:'America/Chicago',month:'short',day:'numeric',year:'numeric',hour:'numeric',minute:'2-digit',timeZoneName:'short'});
  function calendarUrl(event:CalendarDraft){
    const start=Date.parse(event.start);
    const stamp=(time:number)=>new Date(time).toISOString().replace(/[-:]/g,'').replace('.000','');
    return 'https://calendar.google.com/calendar/render?'+new URLSearchParams({
      action:'TEMPLATE',text:event.title,dates:stamp(start)+'/'+stamp(start+event.minutes*60000)
    });
  }
  function addEvent(event:CalendarDraft){
    if(!confirm('Create “'+event.title+'” on your primary Google Calendar for '+eventClock.format(new Date(event.start))+' ('+event.minutes+' min)?'))return;
    void run(async()=>{
      await api('calendar',{id:event.id,confirmed:true});
      await loadHome();notice='Added to your primary Google Calendar.';
    });
  }
  function saveRecipeNote(note:NoteDraft){
    if(!note.text.trim()||note.created)return;
    void run(async()=>{
      await api('recipe-note',{id:note.id,text:note.text.trim(),confirmed:true});
      note.created=true;
      await syncHistory(true);
    });
  }
  function appLink(key:string,ref:string){
    const service=profile?.services[key];
    if(service?.state!=='connected')return '';
    const base=service.url||services.find(item=>item.key===key)?.url;
    if(!base)return '';
    if(!ref)return base;
    const id=encodeURIComponent(ref);
    if(key==='stirberry')return new URL('/field/?recipe='+id,base).href;
    if(key==='shredly')return new URL('/schedule?schedule='+id,base).href;
    if(key==='quizly')return new URL('/deck/'+id,base).href;
    if(key==='immich')return new URL('/photos/'+id,base).href;
    return base;
  }
  const filterAccess='Google asks for permission to manage basic mail settings and labels. BopBop checks for existing filters and labels, then creates only what you confirm. It can’t read messages or attachments.';
  function createFilter(filter:FilterDraft,stamp:number){
    if(working||thinking||filter.submitted||filter.created||!profile?.brief.google.filters)return;
    if(Date.now()/1000-stamp>=86400){error='This draft expired. Ask for a new Gmail filter.';return}
    const sender=filter.sender.trim(),subject=filter.subject.trim(),label=filter.label.trim();
    if((!sender&&!subject)||!label)return;
    const match=[sender && 'from '+sender,subject && 'with “'+subject+'” in the subject'].filter(Boolean).join(' and ');
    const action=filter.archive?'Skip the Inbox.':'Leave the Inbox unchanged.';
    if(!confirm('Create a Gmail filter for '+profile.brief.google.account+'?\n\nApply “'+label+'” to new mail '+match+'. '+action+' Create the label if needed. Existing mail stays unchanged.'))return;
    void run(async()=>{
      try{
        await api('gmail-filter',{id:filter.id,confirmed:true,sender,subject,label,archive:filter.archive});
      }catch(e){
        // A lost response can hide a successful write. Never replay the request.
        if(!session || (e instanceof Error && e.message==='Session changed.'))throw e;
        if(e instanceof ResponseError && e.status===400){
          throw new Error('Check the sender address and use a simple label name. Choose a custom label such as Reports.');
        }
        if(!(e instanceof ResponseError && e.status<500))filter.submitted=true;
        await syncHistory().catch(()=>{});
        if(!filter.submitted)throw e;
        return;
      }
      filter.created=true;
      await loadHome();
    });
  }
  function google(action:'start'|'enable'|'enable_filters'|'disconnect'){
    void run(async()=>{
      const data=await api('google',{action});
      if(action!=='disconnect'){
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
    const timer=setInterval(()=>{if(!document.hidden&&session&&!thinking&&!working&&!sheet?.open) void run(restore)},120000);
    channel=new BroadcastChannel('bop-session');
    channel.onmessage=()=>clear();
    return ()=>{usage?.stop();stop();clearInterval(timer);channel.close()};
  });
  function broadcast(){channel.postMessage('changed')}
  async function login(){
    await run(async()=>{
      const data=await api('login',{name:username,password,new:next});
      if(data.setup){setup=true;return}
      password=next='';setup=false;session=data;broadcast();pose='winking';await loadHome();pose=active?'smiling':'happy';
    });
  }
  function terminal(view:'terminal'|'artifacts'|'usage'='terminal'){
    void run(async()=>{
      // Start the entrance on click. Back can cancel while the grant is still in flight.
      const grant=view==='terminal'?new AbortController():undefined;
      if(grant){privateView=view;openingTerminal=grant}
      try{
        const result=await api('terminal',{},undefined,grant?.signal);
        if(grant?.signal.aborted)return;
        const url=new URL(result.url);
        if(url.protocol!=='https:'||url.username||url.password)throw new Error('Check the private terminal address.');
        url.pathname='/inside';privateView=view;
        if(view!=='terminal')url.searchParams.set(view,'1');
        if(view==='usage')sheet?.close();
        terminalBusy=terminalReady=terminalWait=false;
        terminalUrl=url.href;
      }catch(e){
        if(!grant?.signal.aborted || e instanceof ResponseError)throw e;
      }finally{
        if(openingTerminal===grant)openingTerminal=undefined;
      }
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
    await api('settings',body);await loadHome();tv=null;notice='service' in body&&body.service==='terminal'?'Shortcut updated.':'Saved. Your chat stays here.';pose='happy';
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
  async function attach(file?:File){
    if(!file||!session||!profile||decoding||thinking)return;
    if(!chatFile(file)||file.size>32*1024**2){
      error='Use Artifacts to upload this file. Chat accepts images, text and text-based PDFs.';return;
    }
    if(!file.type.startsWith('image/')&&kind(file.name)!=='Image'){
      const token=session.csrf;
      decoding=true;
      try{
        const limit=profile.cloud[profile.model]?3000:10000;
        const text=await extractText(file,limit);
        if(session?.csrf!==token)return;
        if(!text.trim()||text.includes('\0')||text.length+file.name.length+70>limit)
          throw Error('Choose a shorter text file, or upload this file in Artifacts.');
        discard();attachment=file;textFile=text;error=pasteNote='';
      }catch(e){if(session?.csrf===token)failure(e)}
      finally{decoding=false}
      return;
    }
    if(!profile.vision){error='Image analysis is unavailable.';return}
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
      const jpeg=encoded.length<1650000?encoded:canvas.toDataURL('image/jpeg',.66);
      if(jpeg.length>1650000)throw new Error();
      discard();attachment=file;photo=jpeg;pasteNote='';
    }catch{if(session?.csrf===token)error='Choose a smaller image in a supported format.'}
    finally{decoding=false;URL.revokeObjectURL(src)}
  }
  // A mobile connection can drop after the server accepts a message.
  // Check the exact turn, including while the original response is stalled.
  // Only the first call sends a prompt or an attachment.
  async function deliver(path:'chat'|'vision',body:object,current:string){
    const requestId=crypto.randomUUID().replaceAll('-','');
    const started=Date.now();
    let finished=false,lost=false;
    let rejection:ResponseError|undefined;
    const answer=api(path,{...body,requestId}).then(data=>({data})).catch(e=>{
      // A proxy error can hide a committed turn. A conflict can also
      // mean the server already accepted this exact request ID.
      if(e instanceof ResponseError && (e.status===408||e.status===409||e.status>=500)){
        rejection=e;
      }else if(!(e instanceof TypeError||e instanceof SyntaxError||e?.name==='TimeoutError')){
        throw e;
      }
      lost=true;
      return null;
    });
    const recover=async(immediate:boolean)=>{
      let misses=0;
      while(!finished && session?.csrf===current){
        if(!immediate)await new Promise(resolve=>setTimeout(resolve,2500));
        immediate=false;
        if(finished||session?.csrf!==current)break;
        let state;
        try{state=await api('history',undefined,requestId)}
        catch(e){if(session?.csrf!==current)throw e}
        if(state?.turns)return {saved:state as HistoryState};
        if(state?.pending===false&&rejection){
          if(rejection.status===409)await Promise.all([syncHistory(true),load()]);
          throw rejection;
        }
        if(state?.pending)misses=0;
        else misses++;
        if((lost&&misses>=3)||Date.now()-started>155000){
          throw new Error('Couldn’t confirm delivery. Check the latest messages before sending again.');
        }
      }
      throw new Error('Session changed.');
    };
    try{
      const stalled=new Promise<'stalled'>(resolve=>setTimeout(()=>resolve('stalled'),10000));
      const first=await Promise.race([answer,stalled]);
      if(first!=='stalled')return first??await recover(true);
      const checking=recover(false);
      const result=await Promise.race([answer,checking]);
      return result??await checking;
    }finally{finished=true}
  }
  const canRestore=$derived(!draft&&!attachment&&!pasteNote&&!decoding&&!working&&!thinking);
  function restoreDraft(){
    if(!canRestore||!unconfirmed)return;
    ({draft,photo,attachment,textFile}=unconfirmed);
    unconfirmed=undefined;error='';
    prompt?.focus();
  }
  async function send(){
    if((!draft.trim()&&!attachment)||decoding||thinking||working||!session)return;
    const current=session.csrf;
    const image=photo,file=attachment,text=textFile;
    const message=draft.trim()||(image?'Describe this image.':'Summarize this file.');
    if(file&&!image&&text.length+file.name.length+message.length+32>(profile?.cloud[profile.model]?3000:10000)){
      error='Shorten the message or attach a smaller file.';return;
    }
    if(!file)usage?.command(message);
    const version=revision,model=profile?.model,imageModel=profile?.vision;
    const submitted={draft,photo,attachment,textFile},submittedThread=thread;
    unconfirmed=undefined;
    discard();pasteNote='';
    const previous=turns;
    draft='';error=notice='';thinking=true;pose='thinking';
    expanded=false;turns=[...turns.slice(-29),{user:(image?'📷 ':file?'📎 '+file.name+' · ':'')+message,reply:'',thread,stamp:Date.now()/1000}];
    await tick();if(transcript)transcript.scrollTop=transcript.scrollHeight;
    try{
      const artifact=file?await files.upload(file,'',version):undefined;
      if(session?.csrf!==current)return;
      const result=await deliver(image?'vision':'chat',{message,revision:version,model,artifact,
        extracted:file&&kind(file.name)==='PDF'?text:undefined,
        image:image?image.split(',')[1]:undefined,imageModel:image?imageModel:undefined},current);
      if(session?.csrf!==current)return;
      if('saved' in result){
        await syncHistory(true,result.saved);
        if(result.saved.revision!==version+1)await load().catch(failure);
        return;
      }
      const {data}=result;
      revision=data.revision;turns[turns.length-1].stamp=data.stamp;turns[turns.length-1].artifact=data.artifact;turns[turns.length-1].via=data.via;
      pose='smiling';
      turns[turns.length-1].appRefs=data.appRefs;
      if(data.plain){turns[turns.length-1].draft=data.draft;turns[turns.length-1].plain=true;turns[turns.length-1].reply=data.reply;return}
      const strip=new EmoteStripper(name=>{
        if(['winking','laughing','lovesick','puzzled','sleepy'].includes(name))pose=name;
      });
      turns[turns.length-1].reply=strip.feed(data.reply)+strip.flush();
    }catch(e){
      if(session?.csrf===current){
        if(turns.at(-1)?.reply==='')turns=previous;
        failure(e);
        if(file)await loadHome().catch(()=>{});
        if(session?.csrf===current&&thread===submittedThread)unconfirmed=submitted;
      }
    }finally{
      if(session?.csrf===current){
        thinking=false;await tick();if(transcript)transcript.scrollTop=transcript.scrollHeight;
      }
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
<div inert={showConsole} class={['home',{typing:frame.keyboard,chatting:visibleTurns.length}]} style:height={frame.height?frame.height+'px':'100dvh'} style:top={frame.top+'px'}>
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
      <button data-use="nav.artifacts" aria-label="Artifacts" title="Artifacts" onclick={()=>artifacts()}>{@render icon('M3 6h7l2 2h9v12H3zM3 10h18')}<span>Artifacts</span></button>
      {#if active}<button data-use="nav.new" aria-label="New chat" disabled={thinking||working} onclick={()=>resetChat('new')}>{@render icon('M12 5v14M5 12h14')}<span class="new-label">New chat</span></button>{/if}
      {#if profile?.terminal && !profile.disabled.includes('terminal')}<button data-use="nav.terminal" aria-label="Terminal" title="Terminal · Tailscale" disabled={working||thinking} onclick={()=>terminal()}>{@render icon('M3 4h18v16H3zM6 8l4 4-4 4m7 0h5')}<span>Terminal</span></button>{/if}
      {#if tvOn}<button data-use="nav.tv" aria-label="Living room TV" onclick={()=>panel('tv')}>{@render icon(tvIcon)}<span>TV</span></button>{/if}
      <button data-use="nav.settings" class={{'review-ready':profile?.usageReady}} aria-label="Settings"  onclick={()=>panel('settings')}>{@render icon('M3 7h5m5 0h8M3 17h9m5 0h4M8 4h5v6H8zM12 14h5v6h-5z')}<span>Settings</span></button>
    </nav></header>
    <AppUpdate resume={async()=>{if(session&&!thinking)await run(restore)}}
      blocked={!!(working || thinking || showConsole || panelOpen || decoding || draft || photo ||
        textFile || attachment || unconfirmed || title || exampleText || nightDay || nightTitle ||
        turns.some(turn => turn.edited && !turn.draft?.created))} />
    <main class="workspace">
      <section class="conversation" aria-label="Chat">
        <div class="portrait"><Character emote={pose}/></div>
        <div class="log" bind:this={transcript} aria-live="polite">
          {#if earlier}
            <button data-use="chat.previous" class="link previous" aria-expanded={expanded} onclick={()=>expanded=!expanded}>{expanded?'Hide earlier chats':'Show earlier chats'}</button>
          {/if}
          {#if !visibleTurns.length}
            <div class="intro"><h1>Hi, {displayName}.</h1><p>What’s on your mind?</p>
              {#if profile?.brief}
                <button data-use="chat.brief" class="brief-button" onclick={()=>panel('brief')}>
                  <strong>{profile.brief.showEvening?'Evening brief':profile.brief.monday?'Monday brief':'Today’s brief'} <span>↗</span></strong>
                  <span>{profile.brief.showEvening?profile.brief.evening?.[0]:profile.brief.day[0]}</span>
                  <span>{profile.brief.night}</span>
                </button>
              {/if}
            </div>
          {/if}
          {#each visibleTurns as turn,i}
            {#if i===0||turn.thread!==visibleTurns[i-1].thread||new Date(turn.stamp*1000).toDateString()!==new Date(visibleTurns[i-1].stamp*1000).toDateString()}
              <div class="chat-date">{turn.thread===thread?'Current chat':'Earlier chat'} · {clock.format(turn.stamp*1000)}</div>
            {/if}
            <div class="question">{turn.user}{#if turn.artifact}<button data-use="chat.view" class="view-file" onclick={()=>artifacts(turn.artifact)}>View attachment ↗</button>{/if}</div>
            {#if turn.via}<small>{turn.via}</small>{/if}
            {#if turn.reply}<article>{#if turn.plain}
              {#if turn.draft?.kind!=='filter'}<div class="literal">{turn.reply}</div>{/if}
              {#if turn.draft?.kind==='note'}
                {const note=$derived(turn.draft)}
                <section class="calendar-draft" aria-label="Stirberry note">
                  <small>{note.created?'Saved in Stirberry':'Stirberry · Note draft'}</small>
                  <b>{note.title}</b>
                  {#if note.created}<div class="literal">{note.text}</div>
                  {:else if Date.now()/1000-turn.stamp>=86400}<small>Draft expired. Ask for a fresh note.</small>
                  {:else}
                    <textarea rows="3" aria-label="Recipe note" oninput={()=>turn.edited=true} maxlength="1000" placeholder="What should you remember next time?" bind:value={note.text} disabled={working}></textarea>
                    <button class="primary" data-use="chat.note" disabled={thinking||working||!note.text.trim()} onclick={()=>saveRecipeNote(note)}>Save note to Stirberry</button>
                  {/if}
                </section>
              {:else if turn.draft?.kind==='filter'}
                {const filter=$derived(turn.draft)}
                <section class="calendar-draft gmail-filter" aria-label="Gmail filter">
                  <b>Gmail filter{filter.created?' created':filter.submitted?' · Unconfirmed':' · Draft'}</b>
                  {#if filter.created || filter.submitted}
                    {#if !filter.created}<strong>Check your filters in Gmail. BopBop won’t submit this again.</strong>{/if}
                    {#if filter.sender}<span>From {filter.sender}</span>{/if}
                    {#if filter.subject}<span>Subject contains “{filter.subject}”</span>{/if}
                    <span>Apply “{filter.label}”{filter.archive?' and skip the Inbox':''} to new mail.</span>
                  {:else if turn.thread!==thread || Date.now()/1000-turn.stamp>=86400}
                    <small>Draft expired. Ask for a new Gmail filter.</small>
                  {:else if !profile?.brief.google.linked}
                    <small>Connect Google in Settings to use Gmail filters.</small>
                    <button data-use="chat.filterAccess" onclick={()=>panel('settings')}>Open Settings</button>
                  {:else if !profile.brief.google.filters}
                    <small>Enable filters for {profile.brief.google.account}, then review this draft.</small>
                    <small>{filterAccess}</small>
                    <button data-use="chat.filterAccess" disabled={working||thinking} onclick={()=>google('enable_filters')}>Enable Gmail filters</button>
                  {:else}
                    <small>{profile.brief.google.account} · New mail only. Existing mail stays unchanged.</small>
                    <form autocomplete="off" oninput={()=>turn.edited=true} onsubmit={e=>{e.preventDefault();createFilter(filter,turn.stamp)}}>
                      <small>Enter a sender or a subject phrase. If you enter both, both must match.</small>
                      <div class="criteria">
                        <label>Sender email<input type="email" maxlength="254" inputmode="email" autocapitalize="none" spellcheck="false" bind:value={filter.sender} disabled={working}/></label>
                        <label>Subject contains<input maxlength="120" bind:value={filter.subject} disabled={working}/></label>
                      </div>
                      <div class="criteria">
                        <div>
                          <label>Apply label<input required maxlength="64" bind:value={filter.label} disabled={working}/></label>
                          <small>Gmail creates the label if needed.</small>
                        </div>
                        <label class="archive"><input type="checkbox" bind:checked={filter.archive} disabled={working}/>Skip the Inbox (archive)</label>
                      </div>
                      <button type="submit" class="primary" data-use="chat.filter" disabled={working||thinking||!filter.label.trim()||(!filter.sender.trim()&&!filter.subject.trim())}>Review filter</button>
                    </form>
                  {/if}
                </section>
              {:else if turn.draft}
                {const event=$derived(turn.draft)}
                <section class="calendar-draft" aria-label="Calendar event">
                  <small>Google Calendar · {turn.draft.created?'Added to primary calendar':'Draft'}</small>
                  <b>{turn.draft.title}</b>
                  <span>{eventClock.format(new Date(turn.draft.start))} · {turn.draft.minutes} min</span>
                  {#if !turn.draft.created}
                    {#if Date.parse(turn.draft.start)<=Date.now() || Date.now()/1000-turn.stamp>=86400}
                      <small>Draft expired. Ask for a fresh event.</small>
                    {:else if profile?.brief.google.writable}
                      <button data-use="chat.confirm" class="primary" disabled={working||thinking} onclick={()=>addEvent(event)}>Review &amp; add event</button>
                    {:else}
                      <a data-use="chat.calendar" href={calendarUrl(turn.draft)} target="_blank" rel="noreferrer" data-sveltekit-reload>Review in Google Calendar ↗</a>
                      <small>Save there, or <button data-use="chat.enable" class="link" onclick={()=>panel('settings')}>enable event creation</button> to add it here.</small>
                    {/if}
                  {/if}
                </section>
              {/if}
            {:else}{@html renderMarkdown(turn.reply)}{/if}
              {#each Object.entries(turn.appRefs??{}) as [key,ref]}
                {const url=$derived(appLink(key,ref))}
                {#if url}
                  <a class="app-source" data-use={'app.'+key} href={url} target="_blank" rel="noreferrer">Open {ref?({stirberry:'recipe in ',shredly:'workout in ',quizly:'deck in ',immich:'asset in '} as Record<string,string>)[key]??'':''}{services.find(item=>item.key===key)?.title} ↗</a>
                {:else if key==='tv' && tvOn}
                  <button data-use="apps.tv" class="link" onclick={()=>panel('tv')}>Open TV controls</button>
                {/if}
              {/each}
            </article>{:else}<p>Thinking…</p>{/if}
          {/each}
        </div>
        {#if !panelOpen}{@render feedback()}{/if}
        {#if unconfirmed}
          <div class="recovery" role="group" aria-label="Unconfirmed draft">
            <button data-use="chat.restore" class="link" disabled={!canRestore} onclick={restoreDraft}>Restore draft</button>
            {#if unconfirmed.attachment}<small>Includes file</small>{/if}
            <button data-use="chat.discard" class="link" aria-label="Discard draft" onclick={()=>{unconfirmed=undefined;error=''}}>×</button>
          </div>
        {/if}
        {#if attachment}
          <div class="photo">
            {#if photo}<img src={photo} alt="Attachment preview">{/if}
            <small>{photo&&profile?(profile.cloud[profile.vision]?'Photo to '+profile.cloud[profile.vision]+' · Location metadata removed':profile.models[profile.vision]+' · Local image analysis'):attachment.name+' · Text to '+(profile?.cloud[profile.model]||'local model')}<br/>Send saves the file in Recent for 30 days.</small>
            <button data-use="chat.remove" aria-label="Remove attachment" onclick={discard}>×</button>
          </div>
        {:else if pasteNote}
          <div class="photo"><button data-use="chat.save" class="link" onclick={saveNote}>Save paste to Artifacts</button>
            {#if blockedPaste}<button data-use="chat.paste" class="link" onclick={()=>void attach(new File([pasteNote],'Paste.txt',{type:'text/plain'}))}>Attach text</button>{/if}
            <button data-use="chat.dismiss" aria-label="Dismiss paste options" onclick={()=>pasteNote=''}>×</button></div>
        {/if}
        <input hidden type="file" bind:this={picker} onchange={e=>{void attach(e.currentTarget.files?.[0]);e.currentTarget.value=''}}/>
        {#if profile?.cloud[profile.model]&&!photo}
          <button data-use="chat.model" class="link destination" onclick={()=>panel('settings')}>{profile.cloud[profile.model]} · Change</button>
        {/if}
        <form class="compose" ondragover={e=>e.preventDefault()} ondrop={e=>{e.preventDefault();void attach(e.dataTransfer?.files[0])}} onsubmit={e=>{e.preventDefault();void send()}}>
          <button data-use="chat.attach" type="button" class="link" aria-label="Attach file" disabled={thinking||decoding} onclick={()=>menu?.showModal()}>{@render icon('M12 5v14M5 12h14')}</button>
          <textarea onpaste={pasted} bind:this={prompt} rows="1" placeholder="Ask BopBop…" aria-label="Message" maxlength="3000" bind:value={draft}
            onkeydown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing&&(!matchMedia('(pointer:coarse)').matches||e.ctrlKey||e.metaKey)){e.preventDefault();void send()}}}></textarea>
          <button data-use="chat.send" class="primary" disabled={decoding||thinking||working||(!draft.trim()&&!attachment)} aria-label="Send message" onpointerdown={e=>e.preventDefault()}>{@render icon('M12 20V4M5 11l7-7 7 7')}</button>
        </form>
        <small>{#if visibleTurns.length && profile?.brief}<button data-use="chat.briefLink" class="link brief-link" onclick={()=>panel('brief')}>{profile.brief.showEvening?'Evening':'Morning'} brief ↗</button>{/if}Up to 30 exchanges · 35 days{#if profile?.webSearch} · {draft.trim().toLowerCase().startsWith('/naughtybot')?'NaughtyBot '+(profile.services.naughtybot.state==='connected'?'· Brave':'· Off'):'/search via '+profile.webSearch}{/if}</small>
      </section>
      <aside>
        <h2>My apps</h2>
        {#if profile}
          {#each services as item}

            {#if ['connected','unavailable'].includes(profile.services[item.key].state)}
              {#snippet itemDetails(detail:string)}
                <i class={item.key}>{@render icon(item.icon)}</i><div><b>{item.title}</b><p>{readable(detail)||'Summary unavailable'}</p></div>
              {/snippet}
              {#if item.url||profile.services[item.key].url}<a data-use={'app.'+item.key} href={item.url||profile.services[item.key].url} target="_blank" rel="noreferrer">{@render itemDetails(profile.services[item.key].summary)}↗</a>
              {:else}<button data-use={'setup.'+item.key} onclick={()=>panel('settings')}>{@render itemDetails(profile.services[item.key].summary)}›</button>{/if}
            {/if}
          {/each}
          {#if tvOn}<button data-use="apps.tv" onclick={()=>panel('tv')}><i>{@render icon(tvIcon)}</i><div><b>Living room TV</b><p>{tv?tvText():'Power, apps and requests'}</p></div>›</button>{/if}
          <button data-use="apps.manage" class="link" onclick={()=>panel('settings')}>Manage connections</button>
        {:else}<button data-use="apps.reload" onclick={()=>run(restore)}>Reload connections</button>{/if}
      </aside>
    </main>
  {/if}
</div>

<dialog bind:this={menu} aria-label="Add attachment">
  <div class="sheet-head"><h2>Add attachment</h2><button data-use="chat.close" class="dismiss" aria-label="Close" onclick={()=>menu?.close()}>×</button></div>
  <div class="controls">
    <button data-use="chat.choose" onclick={()=>{menu?.close();picker?.click()}}>Choose file or photo</button>
    <button data-use="chat.recent" onclick={()=>artifacts()}>Recent &amp; saved artifacts</button>
  </div>
  <p>Attach an image, short text file or text-based PDF. Check the image destination before sending. Sending a file adds it to Recent.</p>
</dialog>
<dialog class={{settings:tab==='settings'}} bind:this={sheet} aria-labelledby="sheet-title" style:max-height={frame.height?Math.max(frame.height-24,140)+'px':'94dvh'} onclose={()=>{panelOpen=false;notice=error=''}}>
  <div class="sheet-head"><h2 id="sheet-title">{tab==='tv'?'Living room TV':tab==='brief'?(profile?.brief.showEvening?'Evening brief':'Morning brief'):'Settings'}</h2>
    <button data-use="settings.close" class="dismiss" aria-label="Close" onclick={()=>sheet?.close()}>{@render icon('M6 6l12 12M18 6 6 18')}</button>
    {#if tab==='settings' && session}
      <div class="account">
        <span class="avatar" aria-hidden="true">{displayName.slice(0,1)}</span>
        <b>{displayName}</b>
        <button data-use="settings.logout" class="link" disabled={signingOut} onclick={logout}>{signingOut?'Signing out…':'Sign out'}</button>
      </div>
    {/if}
  </div>
  {@render feedback()}
  {#if profile && tab==='brief'}
    <div class="controls">
      <button data-use="brief.today" class={{primary:!weekly}} aria-pressed={!weekly} onclick={()=>weekly=false}>Today</button>
      <button data-use="brief.week" class={{primary:weekly}} aria-pressed={weekly} onclick={()=>weekly=true}>This week</button>
    </div>
    <h3>{readable(profile.brief.date)} · Central time</h3>
    {#if weekly}
      <h3>Week ahead</h3>
      {#each profile.brief.week as line}<p class="entry">{line}</p>{/each}
    {/if}
    {#if profile.brief.showEvening}
      <h3>Tomorrow &amp; follow-ups</h3>
      {#each profile.brief.evening??[] as line}<p class="entry">{line}</p>{/each}
    {/if}
    <h3>Today</h3>
    {#each profile.brief.day as line}<p class="entry">{line}</p>{/each}
    {#if !profile.brief.showEvening && profile.brief.evening?.length}
      <h3>Evening brief</h3>
      {#each profile.brief.evening as line}<p class="entry">{line}</p>{/each}
    {/if}
    <h3>Date night</h3><p class="entry">{profile.brief.night}</p>
    {#if profile.brief.shared===undefined}
      <details><summary data-use="brief.plan">Plan an evening together</summary>
        <form onsubmit={e=>{e.preventDefault();night('share')}}>
          <label>Evening this week<input type="date" min={profile.brief.date} max={profile.brief.until} required bind:value={nightDay}/></label>
          <label>Plan to share<input bind:value={nightTitle} maxlength="90" placeholder="Dinner and a walk" required/></label>
          <p>Both accounts will see this through Sunday. No calendar edits or reservations.</p>
          <button data-use="brief.share" class="primary" disabled={working||!nightDay||!nightTitle.trim()}>Share in both briefs</button>
        </form>
      </details>
    {:else if profile.brief.shared}<button data-use="brief.remove" class="link" disabled={working} onclick={()=>night('remove')}>Remove shared plan</button>{/if}
    {#if profile.services.bopthere.state==='connected'}<a data-use="brief.trip" class="more" href="https://bopthere.com" target="_blank" rel="noreferrer">Open BopThere ↗</a>{/if}
    <button data-use="brief.manage" class="link" onclick={()=>panel('settings')}>Manage connections</button>
  {:else if profile && tab==='settings'}
    {#if profile.usage}
      <section class="heat-links" aria-label="Heat maps">
        <h3>Heat maps</h3>
        <button data-use="settings.usage" aria-label="Chat heat map" onclick={()=>{if(profile)profile.usageReady=false;void usage?.report()}}>
          {@render icon('M4 4h16v12H9l-5 4zM8 9h8M8 12h4')} Chat{profile.usageReady?' •':''}
        </button>
        {#if profile.terminal && !profile.disabled.includes('terminal')}
          <button data-use="settings.terminalUsage" aria-label="Terminal heat map" disabled={working||thinking} onclick={()=>terminal('usage')}>
            {@render icon('M4 6l6 6-6 6M12 18h8')} Terminal
          </button>
        {/if}
        <small>Button presses, slash commands and weekly recommendations.{profile.usageReady?' New chat review available.':''}</small>
      </section>
    {/if}
    <div class="settings-grid">
      <section aria-label="Google account">
        <h3>Gmail &amp; Google Calendar</h3>
        <p>Your morning brief includes unread mail counts and events. BopBop checks the past 90 days for date-night ideas.</p>
        <div class="controls google-controls">
          {#if profile.brief.google.linked}<b>{profile.brief.google.account}</b><button data-use="settings.disconnect" onclick={()=>google('disconnect')} disabled={working||thinking}>Disconnect</button>{/if}
          {#if !profile.brief.google.linked || profile.brief.google.issue}<button data-use="settings.connect" class="primary" disabled={working||thinking||!profile.brief.google.ready} onclick={()=>google('start')}>{profile.brief.google.linked?'Reconnect Google':'Connect Google'}</button>{/if}
        </div>
        {#if profile.brief.google.issue}<p class="entry">{profile.brief.google.issue}</p>{/if}
        {#if profile.brief.google.linked}
          {#if profile.brief.google.writable}
            <p>Calendar creation enabled. {profile.autoCalendar?'Explicit requests with an exact title, date, time and duration can save directly. Ask for a draft to review first.':'Confirm each event before adding it.'}</p>
          {:else}
            <p>Calendar is read-only. To add events here, approve Google’s permission to manage events on calendars you own. BopBop creates only personal events on your primary calendar.</p>
            <button data-use="settings.allow" disabled={working||thinking} onclick={()=>google('enable')}>Enable event creation</button>
          {/if}
          <h3>Gmail filters{profile.brief.google.filters?' enabled':''}</h3>
          <p>{filterAccess}</p>
          {#if !profile.brief.google.filters}
            <button data-use="settings.filters" disabled={working||thinking} onclick={()=>google('enable_filters')}>Enable Gmail filters</button>
          {/if}
        {/if}
        <small>Email bodies stay in Gmail. {#if !profile.brief.google.linked || profile.brief.google.issue}Linking clears earlier model context. {/if} <a data-use="settings.privacy" href="/privacy" target="_blank" rel="noreferrer">Privacy policy</a></small>
      </section>
      <section class="connections" aria-label="Connections">
        <h3>Connected apps</h3>
        <p>Manage app access and advice.</p>
        {#each services as item}
          {#if profile.services[item.key].state!=='unlinked'||item.key==='quizly'}
          <div class="row"><i class={item.key}>{@render icon(item.icon)}</i><div><b>{item.title}</b><p>{profile.services[item.key].state==='unlinked'?'No linked account':profile.services[item.key].state==='unavailable'?'Summary unavailable':profile.toolHelp?.[item.key]||item.about}</p></div>
          {#if profile.services[item.key].state!=='unlinked'}<button data-use={'service.'+item.key} role="switch" aria-label={item.title} aria-checked={profile.services[item.key].state!=='off'} disabled={working||thinking} onclick={()=>change({service:item.key,enabled:profile?.services[item.key].state==='off'})}></button>{/if}</div>
          {/if}
        {/each}
        {#if profile.terminal}
          <div class="row"><i>{@render icon('M3 4h18v16H3zM6 8l4 4-4 4m7 0h5')}</i>
            <div><b>Terminal</b><p>Tailscale · Unlock for up to 12 hours</p></div>
            <button data-use="settings.terminal" role="switch" aria-label="Terminal shortcut" aria-checked={!profile.disabled.includes('terminal')} disabled={working||thinking} onclick={()=>change({service:'terminal',enabled:profile?.disabled.includes('terminal')})}></button>
          </div>
        {/if}
        <div class="row"><i>{@render icon(tvIcon)}</i><div><b>Sony TV</b><p>Shared remote and app requests</p></div><button data-use="settings.tv" role="switch" aria-label="TV connection" aria-checked={tvOn} disabled={working||thinking} onclick={()=>change({service:'tv',enabled:!tvOn})}></button></div>
        {#each services as item}
          {const agent=$derived(profile.agents?.[item.key])}
          {#if agent}
            <div class="specialist">
              <label>{agent.name} · {agent.model}
                <select aria-label={item.title+' advice'} data-use="settings.specialist" value={agent.mode} disabled={thinking||working} onchange={e=>change({service:'specialist',app:item.key,mode:e.currentTarget.value})}>
                  <option value="auto">Automatic for advice</option>
                  <option value="ask">Only when I ask</option>
                  <option value="off">Off</option>
                </select>
              </label>
              <small>{agent.route==='app-zdr'?'Uses the app’s zero-retention route, even with local Chat.':'Uses the app’s local model.'} Advice only. Your Chat model stays selected.</small>
            </div>
          {/if}
        {/each}
        {#if profile.asof}<small class="sync">Last sync {new Date(profile.asof*1000).toLocaleTimeString()}</small>{/if}
      </section>
      <section aria-label="Chat and privacy">
        <label class="model">Text size
          <select data-use="settings.size" value={textSize} onchange={e=>resizeText(Number(e.currentTarget.value))}>
            {#each sizes as n}<option value={n}>{n}%{n===100?' · Default':''}</option>{/each}
          </select>
        </label>
        <small>For this account on this device. Terminal has separate controls.</small>
        <label class="model">Chat model
          <select data-use="settings.model" value={profile.model} disabled={working||thinking||decoding||!!attachment} onchange={e=>change({service:'model',model:e.currentTarget.value})}>
            <optgroup label="Local">
              {#each Object.entries(profile.models) as [id,label]}<option value={id}>{label}</option>{/each}
            </optgroup>
            {#if Object.keys(profile.cloud).length}
              <optgroup label="Cloud">
                {#each Object.entries(profile.cloud) as [id,label]}<option value={id}>{label}</option>{/each}
              </optgroup>
            {/if}
          </select>
        </label>
        {#if attachment}<small>Send or remove your file to change models.</small>{/if}
        <small>Your chat stays visible. Local models share recent messages. Changing connections clears model context.</small>
        {#if Object.keys(profile.cloud).length}
          <p>Switching to or from a cloud model starts with your next message. Claude and Codex receive photos when selected. Other models use local vision. Cloud models see the date and enabled app names.{#if profile.toolApps?.length} Connected tools can share relevant records with your selected model. Those requests have web search disabled.{:else} Private app summaries stay local.{/if}</p>
          <small>Claude and Codex use the household owner’s plans and their data policies. OpenRouter uses the owner’s credits and only zero-retention routes.</small>
        {/if}
        {#if profile.webSearch==='NaughtyBot'}
          <p>Use /search with public keywords. NaughtyBot sends the terms to Brave. Your chat model sees the results. Links open on this device’s connection.</p>
        {:else if profile.webSearch}
          <p>{profile.webSearch} can search the web directly, including when you send a photo. Use /search to request a live search.{#if profile.services.naughtybot.state==='connected'} Use /naughtybot to send public keywords through Brave and Proton VPN instead.{/if}</p>
        {/if}
        {#if profile.toolApps?.length}
          <p>Ask “What apps can you use?” for available tools or “Show my app activity” for recent changes. Explicit requests can change connected apps. Ask for a preview first if you want to review the change.</p>
        {/if}
        <h3>Chat &amp; privacy</h3>
        <p>Attachments stay in Artifacts separately. Delete them there. Ice saves your last 30 exchanges and daily briefs for up to 35 days. Ask for yesterday’s brief or a date. Deleting history clears both. New chat keeps earlier messages out of context. The model can see up to four recent exchanges, excluding direct lookups.</p>
        <p>Monthly reviews include activity totals and examples you share. Linking or disconnecting Google removes saved brief lookups.</p>
        {#if profile}<button data-use="settings.delete" class="link delete-history" disabled={thinking||working} onclick={()=>resetChat('delete')}>Delete chat history</button>{/if}
        <details><summary data-use="settings.review">Share an example for review</summary>
          <form onsubmit={e=>{e.preventDefault();submitExample()}}>
            <p>Optional. Only the text you type below is saved for the owner to review on Ice for up to 35 days. Leave out personal details and passwords.</p>
            <label>Question and expected result<textarea class="sample" rows="3" bind:value={exampleText} required minlength="5" maxlength="500"></textarea></label>
            <button data-use="settings.example" class="primary" disabled={working||exampleText.trim().length<5}>Save example for review</button>
          </form>
        </details>
      </section>
    </div>
  {:else if tab==='tv'}
    <p role="status">{working?'Contacting the Sony…':tv?tvText():'Check the TV connection.'}</p>
    <div class="controls">
      <button data-use="tv.refresh" onclick={()=>command('status')} disabled={working}>Refresh</button>
      {#if tv?.power!=null}
      <button data-use="tv.home" disabled={working||!tv.power} onclick={()=>command('home')}>Home</button>
      <button data-use="tv.power" class="primary" disabled={working} onclick={()=>command(tv?.power?'off':'on')}>Turn {tv.power?'off':'on'}</button>
      {/if}
    </div>
    <h3>Household requests</h3><p>Request an app for both of you. Finish installing it on the TV.</p>
    <form class="controls" onsubmit={e=>{e.preventDefault();command('request',title.trim())}}>
      <input aria-label="App name" placeholder="App name" maxlength="48" required bind:value={title}/>
      <button data-use="tv.request" disabled={working||!title.trim()}>Request</button>
    </form>
    {#each tv?.requests??[] as req}
      <div class="row"><div><b>{req.title}</b><p>{req.name}</p></div>
      <button data-use="tv.find" disabled={!tv?.power||working} onclick={()=>command('store',req.title)}>Find on TV</button>
      {#if req.name===session?.name}<button data-use="tv.remove" disabled={working} onclick={()=>command('cancel',req.title)}>Remove</button>{/if}</div>
    {/each}
    <h3>Quick launch</h3>
    <p>Open an app on the TV. Pin favorites to the top of your remote.</p>
    {#each [...(profile?.pins??[]),...(tv?.apps??[]).filter(a=>!profile?.pins.includes(a))] as app}

      <div class="app-line"><button data-use="tv.launch" disabled={working||!tv?.power} onclick={()=>command('launch',app)}>{app} ↗</button><button data-use="tv.pin" class="link" disabled={working} aria-label={(profile?.pins.includes(app)?'Unpin ':'Pin ')+app} onclick={()=>command('pin',app)}>{profile?.pins.includes(app)?'★ Pinned':'☆ Pin'}</button></div>
    {/each}
  {/if}
</dialog>

{#if showConsole}
  <section class={['private-console',{'terminal-entry':privateView==='terminal'}]} aria-label="Private terminal" style:height={frame.height?frame.height+'px':'100dvh'} style:top={frame.top+'px'}>
    {#if privateView!=='terminal' || !terminalReady}
    <div class="console-nav" out:dismissLoader>
      <button data-use="nav.back" onclick={()=>closeTerminal()}>{@render icon('M15 5l-7 7 7 7')} {privateView==='usage'?'Settings':'BopBop'}</button>
      <span>{privateView==='usage'?'Terminal heat map':privateView==='artifacts'?'Private artifacts':'Private terminal'}</span>
      {#if privateView==='artifacts'}<button data-use="nav.files" onclick={()=>{closeTerminal();artifacts()}}>Chat files</button>{/if}
    </div>
    {/if}
    {#if !terminalReady}
      <div class="console-message" role="status" out:dismissLoader>
        {#if terminalWait}
          <p>Check Tailscale and allow local network access if your browser asks.</p>
          <button data-use="nav.retry" disabled={working} onclick={()=>terminal(privateView)}>Retry</button>
          <a data-use="nav.separate" href={terminalUrl.replace('/inside','/')} rel="noreferrer" target="_blank">Open separately</a>
        {:else}<p>Opening Terminal…</p>{/if}
      </div>
    {/if}
    {#if terminalUrl}
    <iframe bind:this={terminalFrame} class={{ready:terminalReady}} inert={!terminalReady} title="BopBop Terminal" src={terminalUrl}
      allow="publickey-credentials-get; publickey-credentials-create; clipboard-read; clipboard-write; local-network; local-network-access"
      referrerpolicy="no-referrer"></iframe>
    {/if}
  </section>
{/if}
