import './artifacts.css';
import { renderMarkdown } from './markdown';
import hljs from 'highlight.js/lib/common';

type Item = {
  id: string;
  name: string;
  title: string;
  size: number;
  stamp: number;
  saved: number;
  batch: string;
  uses: { source: string; project: string }[];
};
type Request = {
  action: string;
  id?: string;
  ids?: string[];
  saved?: boolean;
  title?: string;
  destination?: string;
  confirmed?: boolean;
};
type Listing = { items: Item[]; destinations?: string[] };
export type Store = {
  list: () => Promise<Listing>;
  thumbnails: (ids: string[]) => Promise<Record<string, Sample | null>>;
  get: (id: string) => Promise<Blob>;
  change: (body: Request) => Promise<unknown>;
  upload: (file: File, batch?: string, revision?: number) => Promise<string>;
};
type Entry = Item & { store: Store; kind: string };
type Options = {
  store: Store;
  extra?: Store;
  initial?: string;
  unlock?: () => void;
  private?: boolean;
  attach?: (file: File, ref?: string) => void;
  chat?: (file: File) => void;
  closed?: () => void;
  seen?: (stamp: number) => void;
};
const formats: Record<string, string> = {
  png: 'image/png',
  jpg: 'image/jpeg',
  jpeg: 'image/jpeg',
  gif: 'image/gif',
  webp: 'image/webp',
  avif: 'image/avif',
  mp4: 'video/mp4',
  m4v: 'video/mp4',
  mov: 'video/quicktime',
  webm: 'video/webm',
  mp3: 'audio/mpeg',
  wav: 'audio/wav',
  m4a: 'audio/mp4',
  pdf: 'application/pdf',
  html: 'text/html',
  htm: 'text/html',
  md: 'text/markdown',
  markdown: 'text/markdown',
  csv: 'text/csv',
  txt: 'text/plain',
};
const ext = (name: string) => name.split('.').pop()?.toLowerCase() || '';
export function kind(name: string) {
  const suffix = ext(name),
    mime = formats[suffix];
  if (mime?.startsWith('image/')) return 'Image';
  if (mime?.startsWith('video/')) return 'Video';
  if (mime?.startsWith('audio/')) return 'Audio';
  if (mime === 'text/html') return 'HTML';
  if (mime === 'text/markdown') return 'Markdown';
  if (['pdf', 'csv'].includes(suffix)) return suffix.toUpperCase();
  if (['txt', 'log', 'tsv', 'rst'].includes(suffix)) return 'Text';
  return hljs.getLanguage(suffix) ? 'Code' : 'File';
}
export function chatFile(file: File) {
  return (
    file.type.startsWith('image/') ||
    ['Text', 'Markdown', 'CSV', 'Code', 'HTML', 'Image', 'PDF'].includes(kind(file.name))
  );
}

export function localStore(
  path: string,
  auth: () => Record<string, string>,
  expired: () => void,
): Store {
  async function call(body: Request | File, batch = '', revision?: number) {
    const upload = body instanceof File;
    const headers = auth();
    const res = await fetch(upload ? path + '/upload' : path, {
      method: 'POST',
      cache: 'no-store',
      signal: AbortSignal.timeout(100000),
      headers: {
        ...headers,
        'Content-Type': upload ? 'application/octet-stream' : 'application/json',
        ...(upload ? { 'X-Filename': encodeURIComponent(body.name), 'X-Batch': batch } : {}),
        ...(revision === undefined ? {} : { 'X-Revision': String(revision) }),
      },
      body: upload ? body : JSON.stringify(body),
    });
    const data =
      !upload && body.action === 'get' && res.ok
        ? await res.blob()
        : await res.json().catch(() => null);
    if (JSON.stringify(headers) !== JSON.stringify(auth())) throw Error('Session changed.');
    if (res.status === 401) expired();
    if (!res.ok || !data)
      throw Error(data?.error || 'Could not access this file. Refresh and try again.');
    return data;
  }
  return {
    list: () => call({ action: 'list' }),
    thumbnails: (ids) => call({ action: 'thumbnails', ids }),
    get: (id) => call({ action: 'get', id }),
    change: (body) => call(body),
    upload: async (file, batch, revision) => (await call(file, batch, revision)).id,
  };
}

// Hand a dedicated channel to the known private frame. It can request household
// files, never the other way around. Neither session credential crosses origins.
export function serveChatFiles(port: MessagePort, store: Store) {
  port.onmessage = async ({ data, ports }) => {
    const reply = ports[0];
    if (!reply) return;
    try {
      if (!['list', 'thumbnails', 'get', 'save', 'rename', 'delete'].includes(data?.action))
        throw Error();
      const result =
        data.action === 'list'
          ? await store.list()
          : data.action === 'get'
            ? await store.get(data.id)
            : data.action === 'thumbnails'
              ? await store.thumbnails(data.ids)
              : await store.change(data);
      reply.postMessage({ result });
    } catch {
      reply.postMessage({ error: true });
    } finally {
      reply.close();
    }
  };
}
export function chatStore(port: MessagePort): Store {
  function call(data: Request): Promise<any> {
    return new Promise((resolve, reject) => {
      const { port1, port2 } = new MessageChannel();
      const timer = setTimeout(() => {
        port1.close();
        reject(Error('Chat files unavailable.'));
      }, 20000);
      port1.onmessage = (e) => {
        clearTimeout(timer);
        port1.close();
        if (e.data.error) reject(Error('Could not open chat files.'));
        else resolve(e.data.result);
      };
      port.postMessage(data, [port2]);
    });
  }
  return {
    list: () => call({ action: 'list' }),
    thumbnails: (ids) => call({ action: 'thumbnails', ids }),
    get: (id) => call({ action: 'get', id }),
    change: call,
    upload: async () => {
      throw Error();
    },
  };
}

function el<K extends keyof HTMLElementTagNameMap>(tag: K, text = '', cls = '') {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}
const size = (n: number) =>
  n > 1048576 ? (n / 1048576).toFixed(1) + ' MB' : Math.ceil(n / 1024) + ' KB';
function button(action: string, label: string, click: () => unknown, cls = '') {
  const node = el('button', label, cls);
  node.type = 'button';
  node.dataset.use = 'file.' + action;
  node.onclick = click;
  return node;
}
function input(label: string) {
  const node = el('input');
  node.placeholder = label;
  node.setAttribute('aria-label', label);
  return node;
}
function table(text: string) {
  const wrap = el('div'),
    search = input('Find a row'),
    content = el('table');
  let row: string[] = [],
    part = '',
    quoted = false,
    count = 0;
  for (let i = 0; i <= text.length && count < 1000; i++) {
    const c = text[i] ?? '\n';
    if (c === '"') {
      if (quoted && text[i + 1] === '"') {
        part += '"';
        i++;
      } else quoted = !quoted;
    } else if (!quoted && (c === ',' || c === '\n')) {
      if (row.length < 80) row.push(part.trimEnd());
      part = '';
      if (c === '\n') {
        if (row.some(Boolean)) {
          const tr = el('tr');
          for (const cell of row) tr.append(el(count ? 'td' : 'th', cell));
          content.append(tr);
          count++;
        }
        row = [];
      }
    } else part += c;
  }
  search.oninput = () => {
    for (const r of Array.from(content.rows).slice(1))
      r.hidden = !r.textContent?.toLowerCase().includes(search.value.toLowerCase());
  };
  wrap.append(search, el('small', 'Preview · up to 1,000 rows and 80 columns'), content);
  return wrap;
}

async function pdfModule() {
  const path = '/pdf.min.mjs';
  const pdf = await import(/* @vite-ignore */ path);
  pdf.GlobalWorkerOptions.workerSrc = '/pdf.worker.min.mjs';
  return pdf;
}

async function openPdf(file: File) {
  const pdf = await pdfModule();
  const task = pdf.getDocument({
    data: new Uint8Array(await file.arrayBuffer()),
    isEvalSupported: false,
    enableXfa: false,
  });
  try {
    return await task.promise;
  } catch (e) {
    await task.destroy();
    throw e;
  }
}
export async function extractText(file: File, limit: number) {
  if (kind(file.name) !== 'PDF') {
    if (file.size > limit * 4)
      throw Error('This file is too long for chat. Use Artifacts or Terminal.');
    return file.text();
  }
  const doc = await openPdf(file);
  try {
    let text = '';
    for (let n = 1; n <= doc.numPages && text.length <= limit; n++) {
      const page = await doc.getPage(n);
      text +=
        (await page.getTextContent()).items.map((x: { str?: string }) => x.str || '').join(' ') +
        '\n';
    }
    if (!text.trim()) throw Error('No readable text found in this PDF.');
    return text;
  } finally {
    await doc.loadingTask.destroy();
  }
}

type Thumb = Blob | string;
type Sample = { image: string } | { text: string };

function excerpt(sample: Sample, type: string): Thumb | undefined {
  if ('image' in sample) {
    const bytes = Uint8Array.from(atob(sample.image), (c) => c.charCodeAt(0));
    return new Blob([bytes], { type: 'image/webp' });
  }
  // Never insert markup or instantiate a document when browsing reports.
  let text = sample.text;
  if (type === 'HTML') {
    text = text
      .replace(/<!--.*?(?:-->|$)|<(script|style)\b[^>]*>[\s\S]*?(?:<\/\1\s*>|$)/gi, ' ')
      .replace(/<[^>]*(?:>|$)/g, ' ')
      .replace(/&nbsp;/gi, ' ')
      .replace(/&amp;/gi, '&');
  }
  if (type === 'Markdown') text = text.replace(/^#+\s*/gm, '');
  return text.trim().replace(/\s+/g, ' ').slice(0, 140) || undefined;
}

async function mediaThumb(row: Entry): Promise<Blob | undefined> {
  const blob = await row.store.get(row.id);
  const file = new File([blob], row.name, { type: formats[ext(row.name)] });
  const canvas = el('canvas');
  if (row.kind === 'PDF') {
    const doc = await openPdf(file);
    try {
      const page = await doc.getPage(1);
      const box = page.getViewport({ scale: 1 });
      const viewport = page.getViewport({ scale: 220 / Math.max(box.width, box.height) });
      canvas.width = viewport.width;
      canvas.height = viewport.height;
      await page.render({ canvas, viewport }).promise;
    } finally {
      await doc.loadingTask.destroy();
    }
  } else if (row.kind === 'Video') {
    // WebKit can report a successful seek but draw an empty canvas if the
    // video is detached. Keep it mounted only while extracting the still.
    const video = el('video', '', 'art-frame-source');
    const src = URL.createObjectURL(file);
    video.muted = video.playsInline = true;
    video.preload = 'auto';
    video.setAttribute('aria-hidden', 'true');
    document.body.append(video);
    let timer: ReturnType<typeof setTimeout> | undefined;
    try {
      await new Promise<void>((resolve, reject) => {
        timer = setTimeout(reject, 6000);
        video.onerror = reject;
        video.onloadedmetadata = () => {
          if (video.duration > 0) video.currentTime = Math.min(1, video.duration / 5);
        };
        video.onloadeddata = () => {
          if (!video.seeking) resolve();
        };
        video.onseeked = () => resolve();
        video.src = src;
      });
      const scale = 220 / Math.max(video.videoWidth, video.videoHeight);
      canvas.width = video.videoWidth * scale;
      canvas.height = video.videoHeight * scale;
      canvas.getContext('2d')!.drawImage(video, 0, 0, canvas.width, canvas.height);
    } finally {
      clearTimeout(timer);
      video.removeAttribute('src');
      video.load();
      video.remove();
      URL.revokeObjectURL(src);
    }
  } else {
    const audio = await new OfflineAudioContext(1, 1, 8000).decodeAudioData(
      await file.arrayBuffer(),
    );
    const samples = audio.getChannelData(0);
    canvas.width = 200;
    canvas.height = 140;
    const ctx = canvas.getContext('2d')!;
    ctx.fillStyle = '#5142a3';
    for (let i = 0; i < 40; i++) {
      let peak = 0;
      for (let j = Math.floor((i * samples.length) / 40); j < ((i + 1) * samples.length) / 40; j++)
        peak = Math.max(peak, Math.abs(samples[j]));
      const half = Math.max(2, Math.min(64, peak * 90));
      ctx.fillRect(i * 5, 70 - half, 3, half * 2);
    }
  }
  return new Promise((resolve) => canvas.toBlob((blob) => resolve(blob || undefined)));
}

// Only fetch rows near the viewport. Keep a small in-memory cache for this
// dialog so filtering and returning from a file do not re-fetch originals.
function thumbnails(dialog: HTMLDialogElement) {
  const isMedia = (row: Entry) => ['PDF', 'Video', 'Audio'].includes(row.kind);
  const entries = new WeakMap<Element, Entry>();
  const waiting = new Map<HTMLElement, Entry>();
  const cache = new Map<Entry, Thumb>();
  const urls = new Map<HTMLElement, string>();
  let busy = false;

  function show(tile: HTMLElement, thumb: Thumb) {
    if (typeof thumb === 'string') {
      tile.replaceChildren(el('span', thumb, 'art-excerpt'));
    } else {
      const img = el('img');
      img.alt = '';
      img.src = URL.createObjectURL(thumb);
      urls.set(tile, img.src);
      tile.replaceChildren(img);
    }
    tile.classList.add('art-loaded');
  }

  async function load() {
    if (busy) return;
    busy = true;
    while (waiting.size) {
      const first = waiting.values().next().value!;
      const media = isMedia(first);
      const batch: Entry[] = [];
      for (const row of waiting.values()) {
        if (row.store !== first.store || isMedia(row) !== media) continue;
        batch.push(row);
        if (media || batch.length === 8) break;
      }
      try {
        const samples = media ? {} : await first.store.thumbnails(batch.map((row) => row.id));
        const still = media ? await mediaThumb(first) : undefined;
        for (const row of batch) {
          const sample = samples[row.id];
          const thumb = still || (sample && excerpt(sample, row.kind));
          if (!thumb || !dialog.open) continue;
          if (cache.size >= 64) cache.delete(cache.keys().next().value!);
          cache.set(row, thumb);
        }
      } catch {
        // Keep the file type as a fallback. Full preview and download still work.
      }
      for (const [tile, row] of waiting) {
        if (!batch.includes(row)) continue;
        waiting.delete(tile);
        const thumb = cache.get(row);
        if (thumb && tile.isConnected) show(tile, thumb);
      }
    }
    busy = false;
  }

  const observer = new IntersectionObserver(
    (changes) => {
      for (const change of changes) {
        const tile = change.target as HTMLElement;
        const row = entries.get(tile);
        if (!row || !tile.isConnected) continue;
        if (change.isIntersecting) {
          const thumb = cache.get(row);
          if (thumb) show(tile, thumb);
          else waiting.set(tile, row);
        } else {
          waiting.delete(tile);
          const url = urls.get(tile);
          if (url) {
            URL.revokeObjectURL(url);
            urls.delete(tile);
            tile.replaceChildren();
            tile.classList.remove('art-loaded');
          }
        }
      }
      void load();
    },
    { root: dialog, rootMargin: '100px 0px' },
  );

  return {
    watch(tile: HTMLElement, row: Entry) {
      if (
        row.kind === 'File' ||
        (['PDF', 'Video'].includes(row.kind) && row.size > 12 * 1024 ** 2) ||
        (row.kind === 'Audio' && row.size > 4 * 1024 ** 2)
      )
        return;
      entries.set(tile, row);
      observer.observe(tile);
    },
    reset() {
      observer.disconnect();
      waiting.clear();
      for (const url of urls.values()) URL.revokeObjectURL(url);
      urls.clear();
    },
  };
}

export function showLibrary(options: Options) {
  const dialog = el('dialog', '', 'artifact-library');
  dialog.setAttribute('aria-label', 'Artifacts');
  const head = el('div', '', 'art-head'),
    body = el('div', '', 'art-body'),
    status = el('p', '', 'art-status');
  status.setAttribute('role', 'status');
  const close = button('close', '×', () => dialog.close(), 'art-close');
  close.setAttribute('aria-label', 'Close artifacts');
  dialog.append(head, status, body);
  document.body.append(dialog);
  const thumbs = thumbnails(dialog);
  let initial = options.initial;
  let rows: Entry[] = [],
    destinations: string[] = [],
    saved = false,
    query = '',
    project = '',
    type = '',
    epoch = 0;
  let url = '',
    release = () => {},
    selected: Entry | undefined;
  function clear() {
    epoch++;
    thumbs.reset();
    release();
    release = () => {};
    if (url) URL.revokeObjectURL(url);
    url = '';
    status.textContent = '';
    body.replaceChildren();
    head.replaceChildren();
    dialog.classList.remove('art-viewing');
    dialog.scrollTop = 0;
  }
  dialog.onclose = () => {
    clear();
    dialog.remove();
    options.closed?.();
  };
  function report(e: unknown) {
    status.textContent = e instanceof Error ? e.message : 'Unable to load Artifacts.';
  }
  async function refresh() {
    const generation = ++epoch;
    status.textContent = 'Loading…';
    try {
      const { items, destinations: targets } = await options.store.list();
      let additional: Item[] = [],
        warning = '';
      if (options.extra) {
        try {
          additional = (await options.extra.list()).items;
        } catch {
          warning = 'Chat files unavailable. Showing private files.';
        }
      }
      if (epoch !== generation || !dialog.open) return;
      destinations = targets || [];
      const entries = (store: Store, batch: Item[]) =>
        batch.map((item) => ({ ...item, store, kind: kind(item.name) }));
      rows = [...entries(options.store, items), ...entries(options.extra!, additional)].sort(
        (a, b) => b.stamp - a.stamp,
      );
      options.seen?.(rows[0]?.stamp || 0);
      list();
      status.textContent = warning;
      if (initial) {
        const first = rows.find((row) => row.id === initial);
        initial = undefined;
        if (first) void view(first, [first]);
        else status.textContent = 'That attachment expired or was deleted.';
      }
    } catch (e) {
      report(e);
    }
  }
  function filter(label: string, values: string[], value: string, change: (s: string) => void) {
    const select = el('select');
    select.dataset.use = label === 'All types' ? 'file.type' : 'file.project';
    select.setAttribute('aria-label', label);
    select.add(new Option(label, ''));
    for (const v of [...new Set(values.filter(Boolean))].sort()) select.add(new Option(v, v));
    select.value = value;
    select.onchange = () => change(select.value);
    return select;
  }
  function list() {
    clear();
    selected = undefined;
    const files = el('input');
    files.type = 'file';
    files.multiple = true;
    files.hidden = true;
    files.onchange = () => upload(Array.from(files.files || []));
    const reload = button('refresh', '↻', refresh);
    reload.setAttribute('aria-label', 'Refresh artifacts');
    head.append(
      el('h2', 'Artifacts'),
      reload,
      button('upload', '＋ Upload', () => files.click(), 'art-main'),
      close,
    );
    const actions = el('div', '', 'art-tools'),
      search = input('Search artifacts'),
      feed = el('div', '', 'art-feed');
    search.type = 'search';
    search.value = query;
    const recent = button('recent', 'Recent', () => {
        saved = false;
        list();
      }),
      stars = button('saved', '★ Saved', () => {
        saved = true;
        list();
      });
    recent.setAttribute('aria-pressed', String(!saved));
    stars.setAttribute('aria-pressed', String(saved));
    actions.append(recent, stars);
    if (options.unlock)
      actions.append(button('unlock', 'Include private ↗', options.unlock, 'art-unlock'));
    const fields = el('div', '', 'art-fields');
    fields.append(
      search,
      filter(
        'All projects',
        rows.flatMap((r) => r.uses.map((u) => u.project)),
        project,
        (v) => {
          project = v;
          draw();
        },
      ),
      filter(
        'All types',
        rows.map((r) => r.kind),
        type,
        (v) => {
          type = v;
          draw();
        },
      ),
    );
    body.append(
      files,
      actions,
      fields,
      el(
        'small',
        options.private
          ? 'Private · 30 days unless saved. Chat files are marked separately.'
          : '30 days from last use · Star a file to keep it.',
      ),
      feed,
    );
    function draw() {
      thumbs.reset();
      feed.replaceChildren();
      const groups = new Map<string, Entry[]>();
      for (const row of rows) {
        if (
          (saved && !row.saved) ||
          (type && row.kind !== type) ||
          (project && !row.uses.some((u) => u.project === project))
        )
          continue;
        if (
          ![row.title, row.name, row.kind, ...row.uses.flatMap((u) => [u.project, u.source])]
            .join(' ')
            .toLowerCase()
            .includes(query.trim().toLowerCase())
        )
          continue;
        const group = (row.store === options.store ? 'a' : 'b') + (row.batch || row.id);
        if (!groups.has(group)) groups.set(group, []);
        groups.get(group)!.push(row);
      }
      if (!groups.size)
        feed.append(
          el(
            'p',
            query || type || project
              ? 'No matches. Try a different filter.'
              : saved
                ? 'Star a file to keep it here.'
                : 'Your uploads and sent attachments will appear here.',
            'art-empty',
          ),
        );
      let day = '';
      for (const group of groups.values()) {
        const row = group[0],
          date = new Date(row.stamp * 1000);
        const next = date.toLocaleDateString(undefined, {
          weekday: 'short',
          month: 'short',
          day: 'numeric',
        });
        if (day !== next) {
          day = next;
          feed.append(el('h3', day));
        }
        const card = el('div', '', 'art-row'),
          open = button('open', '', () => view(row, group), 'art-open');
        const tile = el('span', '', 'art-kind');
        const cover = group.find((file) => file.kind === 'Image') || row;
        tile.dataset.kind = cover.kind;
        tile.dataset.label = cover.kind === 'Markdown' ? 'MD' : cover.kind;
        tile.setAttribute('aria-hidden', 'true');
        if (group.length > 1) tile.dataset.count = String(group.length);
        thumbs.watch(tile, cover);
        const meta = el('span', '', 'art-meta'),
          use = row.uses[0];
        const info = [
          row.store === options.extra ? 'Chat library' : '',
          use.project,
          use.source,
          group.length === 1 ? row.kind : '',
          group.length > 1 ? group.length + ' files' : size(row.size),
          date
            .toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })
            .replace(/\s/g, '\u00a0'),
        ].filter(Boolean);
        meta.append(el('b', row.title), el('small', info.join(' · ')));
        open.append(tile, meta);
        card.append(open, star(row));
        feed.append(card);
      }
    }
    search.oninput = () => {
      query = search.value;
      draw();
    };
    draw();
  }
  function star(row: Entry) {
    const b = button(
      'star',
      row.saved ? '★' : '☆',
      async () => {
        b.disabled = true;
        try {
          await row.store.change({ action: 'save', id: row.id, saved: !row.saved });
          row.saved = +!row.saved;
          if (selected) update();
          else list();
        } catch (e) {
          report(e);
        } finally {
          b.disabled = false;
        }
      },
      'art-star',
    );
    function update() {
      b.dataset.use = row.saved ? 'file.unstar' : 'file.star';
      b.textContent = row.saved ? '★' : '☆';
      b.setAttribute('aria-label', (row.saved ? 'Unstar ' : 'Star ') + row.title);
    }
    update();
    return b;
  }
  let uploading = false;
  async function upload(files: File[]) {
    if (uploading || !files.length) return;
    uploading = true;
    try {
      const batch = files.length > 1 ? crypto.randomUUID() : '';
      for (const file of files) {
        status.textContent = 'Uploading ' + file.name + '…';
        await options.store.upload(file, batch);
      }
      query = type = project = '';
      saved = false;
      await refresh();
    } catch (e) {
      report(e);
    } finally {
      uploading = false;
    }
  }
  dialog.ondragover = (e) => e.preventDefault();
  dialog.ondrop = (e) => {
    e.preventDefault();
    void upload(Array.from(e.dataTransfer?.files || []));
  };
  dialog.onpaste = (e) => {
    if (e.clipboardData?.files.length) {
      e.preventDefault();
      void upload(Array.from(e.clipboardData.files));
    }
  };
  async function view(row: Entry, group: Entry[]) {
    clear();
    selected = row;
    const current = epoch;
    dialog.classList.add('art-viewing');
    const title = el('h2', row.title);
    head.append(button('all', '‹ All', list), title, star(row), close);
    const tools = el('div', '', 'art-tools'),
      preview = el('div', '', 'art-preview');
    const details = el('details'),
      summary = el('summary', 'Details & actions');
    summary.dataset.use = 'file.details';
    const rename = input('File title');
    rename.value = row.title;
    rename.maxLength = 150;
    const edit = el('div', '', 'art-fields');
    edit.append(
      rename,
      button('rename', 'Rename', async () => {
        try {
          await row.store.change({ action: 'rename', id: row.id, title: rename.value });
          await refresh();
        } catch (e) {
          report(e);
        }
      }),
    );
    const remove = button('delete', 'Delete', async () => {
      if (remove.textContent !== 'Confirm delete') {
        remove.textContent = 'Confirm delete';
        return;
      }
      try {
        await row.store.change({ action: 'delete', id: row.id });
        await refresh();
      } catch (e) {
        report(e);
      }
    });
    const actions = el('div', '', 'art-tools');
    actions.append(remove);
    details.append(
      summary,
      el(
        'small',
        row.name +
          ' · ' +
          size(row.size) +
          ' · ' +
          row.uses.map((x) => [x.project, x.source].filter(Boolean).join(' / ')).join(', '),
      ),
      edit,
      actions,
    );
    body.append(tools, preview, details);
    if (group.length > 1) {
      const tabs = el('div', '', 'art-tabs');
      for (const file of group) {
        const tab = button('tab', file.name, () => view(file, group));
        tab.setAttribute('aria-pressed', String(file === row));
        tabs.append(tab);
      }
      body.prepend(tabs);
    }
    status.textContent = 'Opening…';
    try {
      const blob = await row.store.get(row.id);
      if (current !== epoch || !dialog.open) return;
      const file = new File([blob], row.name, {
        type: formats[ext(row.name)] || 'application/octet-stream',
      });
      url = URL.createObjectURL(file);
      status.textContent = '';
      const download = el('a', 'Download');
      download.dataset.use = 'file.download';
      download.href = url;
      download.download = file.name;
      if (options.attach && (options.private || chatFile(file)))
        tools.append(
          button(
            options.private ? 'attach' : 'attachChat',
            options.private ? 'Attach to terminal' : 'Attach to chat',
            () => {
              options.attach!(file, row.store === options.store ? row.id : undefined);
              dialog.close();
            },
            'art-main',
          ),
        );
      if (options.chat && chatFile(file))
        tools.append(
          button('attachChat', 'Attach to chat', () => {
            options.chat!(file);
            dialog.close();
          }),
        );
      tools.append(download);
      if (navigator.canShare?.({ files: [file] }))
        tools.append(
          button('share', 'Share', () => navigator.share({ files: [file] }).catch(report)),
        );
      for (const destination of destinations) {
        const send = button(
          destination === 'Signal' ? 'signal' : 'memos',
          'Send to ' + destination,
          async () => {
            if (!send.textContent?.startsWith('Confirm')) {
              send.textContent = 'Confirm ' + destination;
              return;
            }
            send.disabled = true;
            status.textContent = 'Sending…';
            try {
              const id = row.store === options.store ? row.id : await options.store.upload(file);
              await options.store.change({ action: 'share', id, confirmed: true, destination });
              status.textContent = 'Sent to ' + destination + '.';
            } catch (e) {
              report(e);
            } finally {
              send.textContent = 'Send to ' + destination;
              send.disabled = false;
            }
          },
        );
        actions.prepend(send);
      }
      if (row.kind === 'Image') {
        const img = el('img');
        img.alt = row.title;
        img.src = url;
        img.onclick = () => img.classList.toggle('zoom');
        preview.append(img);
        const images =
          group.length > 1
            ? group
            : rows.filter(
                (x) =>
                  x.kind === 'Image' &&
                  (!saved || x.saved) &&
                  (!project || x.uses.some((use) => use.project === project)),
              );
        const move = (step: number) => {
          const index = images.indexOf(row) + step;
          if (images[index]) void view(images[index], group.length > 1 ? group : [images[index]]);
        };
        if (images.length > 1) {
          let start = 0;
          img.ontouchstart = (e) => (start = e.touches[0].clientX);
          img.ontouchend = (e) => {
            const delta = e.changedTouches[0].clientX - start;
            if (!img.classList.contains('zoom') && Math.abs(delta) > 70) move(delta < 0 ? 1 : -1);
          };
          const prev = button('previous', 'Previous', () => move(-1)),
            next = button('next', 'Next', () => move(1));
          prev.disabled = images[0] === row;
          next.disabled = images.at(-1) === row;
          tools.append(prev, next);
        }
      } else if (row.kind === 'Video' || row.kind === 'Audio') {
        const media = el(row.kind === 'Video' ? 'video' : 'audio');
        media.src = url;
        media.controls = true;
        preview.append(media);
      } else if (row.kind === 'PDF') {
        const doc = await openPdf(file);
        if (current !== epoch) {
          void doc.loadingTask.destroy();
          return;
        }
        const sheet = el('div', '', 'art-pdf'),
          layer = el('div', '', 'art-pdf-text');
        const fitText = () => {
          layer.style.setProperty(
            '--total-scale-factor',
            String(canvas.clientWidth / naturalWidth),
          );
        };
        let naturalWidth = 1;
        const resize = new ResizeObserver(fitText);
        release = () => {
          resize.disconnect();
          void doc.loadingTask.destroy();
        };
        let page = 1;
        const canvas = el('canvas'),
          label = el('span');
        const prev = button('pdfBack', '‹', () => paint(--page)),
          next = button('pdfNext', '›', () => paint(++page));
        const controls = el('div', '', 'art-tools');
        controls.append(prev, label, next);
        sheet.append(canvas, layer);
        preview.append(controls, sheet);
        resize.observe(canvas);
        async function paint(n: number) {
          prev.disabled = next.disabled = true;
          try {
            const p = await doc.getPage(n),
              box = p.getViewport({ scale: 1 });
            const viewport = p.getViewport({ scale: 1600 / Math.max(box.width, box.height) });
            canvas.width = viewport.width;
            canvas.height = viewport.height;
            label.textContent = n + ' / ' + doc.numPages;
            layer.replaceChildren();
            naturalWidth = box.width;
            fitText();
            await p.render({ canvas, viewport }).promise;
            if (current !== epoch) return;
            const { TextLayer } = await pdfModule();
            // Align selectable text with the same page, including after a rotation.
            const text = new TextLayer({
              container: layer,
              viewport,
              textContentSource: p.streamTextContent(),
            });
            await text.render().catch(() => layer.replaceChildren());
          } catch {
            status.textContent = 'Could not display this page.';
          }
          prev.disabled = n === 1;
          next.disabled = n === doc.numPages;
        }
        await paint(1);
      } else if (row.kind === 'HTML') {
        preview.append(
          el('p', 'Only run reports you trust. External resources are blocked.'),
          button('html', 'Open interactive report', async () => {
            const html = await file.text(),
              frame = el('iframe');
            frame.title = 'Interactive report';
            frame.sandbox.add('allow-scripts');
            frame.referrerPolicy = 'no-referrer';
            frame.onload = () => {
              frame.onload = null;
              frame.contentWindow?.postMessage(html, '*');
            };
            frame.src = '/report-frame';
            preview.replaceChildren(frame);
          }),
        );
      } else if (row.kind !== 'File' && file.size <= 2 * 1024 ** 2) {
        const text = await file.text(),
          pre = el('pre');
        if (row.kind === 'CSV') preview.append(table(text));
        else if (row.kind === 'Markdown') {
          const md = el('div', '', 'art-md');
          md.innerHTML = renderMarkdown(text);
          for (const a of md.querySelectorAll('a')) {
            a.target = '_blank';
            a.rel = 'noopener noreferrer';
          }
          preview.append(md);
        } else {
          if (row.kind === 'Code' && text.length < 100000)
            pre.innerHTML = hljs.highlight(text, { language: ext(row.name) }).value;
          else pre.textContent = text;
          preview.append(pre);
        }
      } else preview.append(el('p', 'Download to open this file.'));
    } catch {
      if (epoch === current)
        status.textContent = 'Preview unavailable. Check your connection or download the file.';
    }
  }
  dialog.showModal();
  list();
  void refresh();
  return dialog;
}
