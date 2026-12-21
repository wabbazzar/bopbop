<script lang="ts">
  import { onMount } from 'svelte';
  import type { EmoteName } from '../emote';
  import art from '../../../assets/pearl/art/pearl.svg?raw';
  import tracks from '../../../assets/pearl/motion.json';

  type Pose = EmoteName | 'smiling';
  let { emote = 'happy' }: { emote?: Pose } = $props();
  let stage: HTMLDivElement;
  let wink = $state(false);
  let reduced = $state(false);
  let pose = $derived(wink ? 'winking' : emote);
  let timer: ReturnType<typeof setTimeout>;
  const mouths: Partial<Record<Pose, string>> = {
    smiling:'M-15 16 Q0 34 15 16',
    laughing:'M-22 15 Q0 21 22 15 C18 49 -18 49 -22 15Z', angry:'M-15 30 Q0 10 15 30',
    scared:'M-10 24 A10 14 0 1 0 10 24 A10 14 0 1 0 -10 24', sleepy:'M-10 23 Q0 26 10 23',
    pouting:'M-9 20 Q10 21 0 26 Q12 32 -8 32', thinking:'M-13 22 q8 5 19 0',
    concentrating:'M-10 23 H10', searching:'M-10 23 Q0 16 10 23', calculating:'M-8 24 H8',
    puzzled:'M-15 26 q6 -10 14 -4 t15 -4', alert:'M-7 23 a7 9 0 1 0 14 0 a7 9 0 1 0 -14 0',
    inspired:'M-15 18 Q0 21 15 18 Q0 50 -15 18Z', idling:'M-13 20 Q0 31 13 20'
  };
  function eye(side: number, name: Pose) {
    const shape = (d:string) => '<path stroke="#402043" fill="none" stroke-width="6" stroke-linecap="round" d="'+d+'"/>';
    if (name === 'lovesick') return '<path fill="#df3979" d="M0 16 C-39 -8 -12 -25 0 -12 C12 -25 39 -8 0 16"/>';
    const lid = (d:string) => '<g transform="translate('+side*47+' 0)">'+shape(d)+'</g>';
    if (name === 'smiling') return lid('M-14 4 C-10 -10 10 -10 14 4');
    if (name === 'laughing' || (name==='winking' && side===1)) return lid('M-14 4 Q0 -16 14 4');
    if (name === 'sleepy') return lid('M-14 0 Q0 14 14 0');
    const brow = name==='angry'||name==='motivated'||name==='concentrating' ? shape('M-15 -14 L14 -24')
      : name==='pouting'||name==='scared' ? shape('M-14 -24 Q2 -23 13 -13')
      : (name==='puzzled'||name==='thinking') && side===1 ? shape('M-12 -25 Q-1 -34 11 -28') : '';
    const dy = name==='thinking' ? -7 : 0;
    const dx = name==='searching' ? 7*side : name==='thinking' ? -5*side : 0;
    const ry = ['alert','scared','inspired'].includes(name)?18:name==='concentrating'?8:14;
    const ring = name==='calculating'||name==='searching' ? '<circle r="23" fill="none" stroke="#59438b" stroke-width="4"/>' : '';
    return '<g transform="translate('+side*47+' 0) scale('+side+' 1)">'+brow+ring+
      '<g transform="translate('+dx+' '+dy+')"><ellipse rx="12" ry="'+ry+'" fill="#402043"/><circle cx="'+(-4*side)+'" cy="-4" r="4" fill="#fff"/>'+
      (name==='inspired'?'<circle cx="4" cy="5" r="3" fill="white"/>':'')+'</g></g>';
  }
  function react() {
    if (reduced) return;
    wink=true; clearTimeout(timer); timer=setTimeout(()=>wink=false,700);
  }
  onMount(()=>{
    const media=matchMedia('(prefers-reduced-motion: reduce)');
    let active:Animation[]=[];
    function start(){
      active.forEach(a=>a.cancel()); active=[]; reduced=media.matches;
      if (reduced) return;
      for(const t of tracks) active.push(stage.querySelector('#'+t.name)!.animate(t.keys,{
        duration:t.duration,iterations:Infinity,direction:t.alternate?'alternate':'normal'
      }));
    }
    start(); media.addEventListener('change',start);
    function look(e:PointerEvent) {
      if(reduced||e.pointerType==='touch')return;
      const r=stage.getBoundingClientRect();
      const offset=(v:number)=>Math.max(-1,Math.min(1,v/Math.max(r.width,80)));
      stage.querySelector('#pearl-face')?.setAttribute('transform','translate('+
        offset(e.clientX-r.x-r.width/2)*10+' '+offset(e.clientY-r.y-r.height/2)*6+')');
    }
    window.addEventListener('pointermove',look,{passive:true});
    return ()=>{active.forEach(a=>a.cancel()); clearTimeout(timer); media.removeEventListener('change',start);window.removeEventListener('pointermove',look)};
  });
  $effect(()=>{
    const face=stage.querySelector('#pearl-face')!;
    face.setAttribute('data-expression',pose);
    // All shapes are authored here. Model output only selects a known expression.
    face.querySelector('#pearl-open')!.innerHTML = [-1,1].map(s=>pose==='lovesick'?'<g transform="translate('+s*47+' 0)">'+eye(s,pose)+'</g>':eye(s,pose)).join('');
    const mouth=face.querySelector('#pearl-mouth')!;
    mouth.setAttribute('d',mouths[pose]??'M-18 18 Q0 36 18 18');
    mouth.setAttribute('fill', ['laughing','scared','alert','inspired'].includes(pose)?'#54214d':'none');
    if(!reduced) stage.querySelector('svg')!.animate([{transform:'none'},{transform:'translateY(-3%) scale(.97,1.04)',offset:.23},{transform:'none'}],{duration:520,easing:'ease-out'});
  });
</script>
<div class="stage-blob" role="img" aria-label={'BopBop '+pose} bind:this={stage} onpointerdown={react}>
  {@html art}
</div>
<style>
  .stage-blob { height:100%;width:100%;user-select:none; }
  .stage-blob :global(svg) {width:100%;height:100%;display:block;overflow:visible}
  @media(prefers-reduced-motion:no-preference){.stage-blob :global(#pearl-face){transition:transform .17s ease-out}}
</style>
