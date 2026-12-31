/// <reference types="@sveltejs/kit" />
/// <reference no-default-lib="true" />
/// <reference lib="esnext" />
/// <reference lib="webworker" />

import { assets, immutable } from '$app/manifest';
import { version } from '$app/env';

// Declare the global scope for type safety
declare const self: ServiceWorkerGlobalScope;
const sw = self;

const PREFIX = 'bopbop-shell-';
const CACHE_NAME = `${PREFIX}v${version}`;
const ASSETS = new Set([...immutable, ...assets]
  .map(file => '/' + file.path)
  .filter(path => !path.startsWith('/character/')));

async function handleInstall(event: ExtendableEvent) {
  const cache = await caches.open(CACHE_NAME);
  await cache.addAll([...ASSETS, '/index.html']);
  await sw.skipWaiting();
}

sw.addEventListener('install', event => {
  event.waitUntil(handleInstall(event));
});

async function handleActivate(event: ExtendableEvent) {
  // Keep the previous shell for lazy imports in tabs that deferred a refresh.
  const old = (await caches.keys()).filter(key => key.startsWith(PREFIX) && key !== CACHE_NAME);
  for (const key of old.slice(0, -1)) await caches.delete(key);
  await sw.clients.claim();
}

sw.addEventListener('activate', event => {
  event.waitUntil(handleActivate(event));
});

async function handleNavigation(request: Request): Promise<Response> {
  try {
    return await fetch(request);
  } catch {
    const cache = await caches.open(CACHE_NAME);
    const cached = await cache.match('/index.html');
    if (cached) return cached;
    return new Response('Offline', { status: 503 });
  }
}

async function handleAsset(request: Request, url: URL): Promise<Response> {
  const cache = await caches.open(CACHE_NAME);
  const path = url.pathname.split('?')[0].split('#')[0];
  if (ASSETS.has(path)) {
    const cached = await cache.match(path);
    if (cached) return cached;
    const fresh = await fetch(request);
    if (fresh.ok) await cache.put(path, fresh.clone());
    return fresh;
  }
  if (path.startsWith('/_app/immutable/')) {
    for (const key of await caches.keys()) {
      if (!key.startsWith(PREFIX) || key === CACHE_NAME) continue;
      const old = await caches.match(path, { cacheName: key });
      if (old) return old;
    }
  }
  return fetch(request);
}

sw.addEventListener('fetch', event => {
  const request = event.request;
  const url = new URL(request.url);
  if (request.method !== 'GET' || url.origin !== sw.location.origin ||
      url.pathname.startsWith('/api/') || url.pathname === '/_app/version.json') return;
  if (request.mode === 'navigate') {
    event.respondWith(handleNavigation(request));
  } else {
    event.respondWith(handleAsset(request, url));
  }
});
