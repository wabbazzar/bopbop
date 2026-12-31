<script lang="ts">
  import { version } from '$app/env';
  import { onMount } from 'svelte';

  let { blocked, resume, saved }: {
    blocked: boolean;
    resume?: () => Promise<void>;
    saved?: () => boolean;
  } = $props();

  let available = $state(false);
  let generation = 0;
  let interactions = 0;
  const attempted = 'bopbop_auto_refresh';

  function safe() {
    return !blocked && !document.hidden && navigator.onLine &&
      !document.querySelector('dialog[open]') && (!saved || saved());
  }

  async function check(mode: 'offer' | 'return' | 'refresh' = 'offer') {
    if (document.hidden || !navigator.onLine) return;
    const id = ++generation;
    const activity = interactions;
    const canReload = mode !== 'offer' && safe();
    try {
      const response = await fetch('/_app/version.json', { cache: 'no-store', signal: AbortSignal.timeout(5000) });
      if (!response.ok) return;
      const data = await response.json();
      if (id !== generation || typeof data.version !== 'string') return;
      available = data.version !== version;
      if (!available) return;
      // A new worker takes over the cache only. Each tab decides when to reload.
      void navigator.serviceWorker?.getRegistration().then(reg => reg?.update()).catch(() => {});
      if (!canReload || activity !== interactions || !safe()) return;
      if (mode === 'return') {
        // A stale HTML response or an offline fallback must not cause a reload loop.
        if (sessionStorage.getItem(attempted) === data.version) return;
        sessionStorage.setItem(attempted, data.version);
      }
      location.reload();
    } catch {
      // A failed probe or unavailable storage is never a reason to navigate.
    }
  }

  onMount(() => {
    let hiddenAt = document.hidden ? Date.now() : 0;
    const interact = () => interactions++;
    const offer = () => void check();
    const visibility = async () => {
      const id = ++generation;
      if (document.hidden) { hiddenAt = Date.now(); return; }
      const auto = hiddenAt && Date.now() - hiddenAt > 30_000 && safe();
      hiddenAt = 0;
      const activity = interactions;
      await resume?.();
      if (id === generation) void check(auto && activity === interactions ? 'return' : 'offer');
    };
    document.addEventListener('visibilitychange', visibility);
    document.addEventListener('pointerdown', interact, true);
    document.addEventListener('keydown', interact, true);
    window.addEventListener('online', offer);
    const timer = setInterval(offer, 120_000);
    offer();
    return () => {
      generation++;
      clearInterval(timer);
      document.removeEventListener('visibilitychange', visibility);
      document.removeEventListener('pointerdown', interact, true);
      document.removeEventListener('keydown', interact, true);
      window.removeEventListener('online', offer);
    };
  });
</script>

{#if available && !blocked}
  <div class="app-update" role="status">
    Update available
    <button type="button" onclick={() => check('refresh')}>Refresh</button>
  </div>
{/if}

<style>
  .app-update { flex: none; display: flex; align-items: center; justify-content: center; gap: .75rem; padding: .25rem 0; font-size: .9rem; }
  .app-update button { min-height: 40px; padding: 0 1rem; border: none; border-radius: 2rem; background: #5140bc; color: white; font-weight: 600; cursor: pointer; }
</style>
