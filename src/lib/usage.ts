import catalog from './controls.json';
import './usage.css';

const groups: Record<string, Record<string, string>> = catalog;
const ids = new Set(Object.values(groups).flatMap((group) => Object.keys(group)));
const pairs: Record<string, string> = {
  'term.attach term.choose': 'pair.termFile',
  'term.attach term.recent': 'pair.termRecent',
  'term.menu term.new': 'pair.termNew',
  'term.menu term.pane': 'pair.termPane',
  'term.menu term.artifacts': 'pair.termLibrary',
  'chat.attach chat.choose': 'pair.chatFile',
  'chat.attach chat.recent': 'pair.chatRecent',
  'nav.settings settings.model': 'pair.chatModel',
  'file.open file.attach': 'pair.fileAttach',
  'file.open file.attachChat': 'pair.fileAttach',
  'file.open file.download': 'pair.fileDownload',
};
type Layout = 'phone' | 'wide';
type Row = [Layout, string, number, number];
type Stats = { counts: Record<string, [number, number, number]>; tips: string[] };
type Period = { start: string; end: string; phone: Stats; wide: Stats };
const layout = (): Layout => (matchMedia('(max-width:740px)').matches ? 'phone' : 'wide');

export function commandId(text: string) {
  const match = /^\s*(\/[a-z][a-z0-9_-]{0,48})(?=\s|$)/i.exec(text);
  if (!match) return;
  const name = match[1].toLowerCase();
  return ids.has(name) ? name : '/other';
}

// Only explicit, catalogued actions. Never send DOM labels, input, button
// values, coordinates, account names or a sequence of terminal keystrokes.
export function trackUsage(url: string, headers: Record<string, string>) {
  const pending = new Map<string, Row>();
  const seen = new Set<string>();
  const options = { capture: true };
  let timer: ReturnType<typeof setTimeout> | undefined;
  let dialog: HTMLDialogElement | undefined;
  let stopped = false,
    missed = false;
  const inFlight = new Set<Promise<void>>();
  const post = (body: object) =>
    fetch(url, {
      method: 'POST',
      headers: { ...headers, 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      keepalive: true,
      cache: 'no-store',
      signal: AbortSignal.timeout(8000),
    });
  function flush() {
    clearTimeout(timer);
    timer = undefined;
    if (!pending.size) return;
    const batch = Array.from(pending.values());
    pending.clear();
    const job = post({ batch }).then(
      (res) => {
        if (!res.ok) missed = true;
      },
      () => {
        missed = true;
      },
    );
    inFlight.add(job);
    void job.finally(() => inFlight.delete(job));
  }
  function count(id: string | undefined, n: number, top = false) {
    if (stopped || !id || !ids.has(id)) return;
    const device = layout(),
      key = device + id;
    if (!n && seen.has(key)) return;
    seen.add(key);
    const row: Row = pending.get(key) || [device, id, 0, 0];
    row[2] += n;
    if (top) row[3] += n;
    pending.set(key, row);
    if (pending.size >= 120 || row[2] >= 100) flush();
    else timer ??= setTimeout(flush, 750);
  }
  let previous = '',
    previousAt = 0;
  function hit(event: Event) {
    if (!event.isTrusted || !(event.target instanceof Element)) return;
    const node = event.target.closest<HTMLElement>('[data-use]');
    if (!node) return;
    const isSelect = node instanceof HTMLSelectElement;
    if ((event.type === 'change') !== isSelect) return;
    const id = node.dataset.use;
    if (!id || !ids.has(id)) return;
    if (event.timeStamp - previousAt < 6000) count(pairs[previous + ' ' + id], 1);
    previous = id;
    previousAt = event.timeStamp;
    const bounds = node.getBoundingClientRect();
    count(id, 1, bounds.top + bounds.height / 2 < innerHeight / 3);
    if (node.matches('#lock,.back-chat,[data-use="settings.logout"]')) flush();
  }
  const observer = new IntersectionObserver(
    (entries) => {
      for (const entry of entries) {
        const node = entry.target as HTMLElement;
        if (
          entry.intersectionRatio >= 0.5 &&
          entry.isIntersecting &&
          node.isConnected &&
          !document.hidden &&
          !node.closest('[inert]') &&
          !node.matches(':disabled')
        )
          count(node.dataset.use, 0);
      }
    },
    { threshold: 0.5 },
  );
  function observe(node: Element, add: boolean) {
    const watch = (el: Element) => (add ? observer.observe(el) : observer.unobserve(el));
    if (node.matches('[data-use]')) watch(node);
    node.querySelectorAll('[data-use]').forEach(watch);
  }
  const changes = new MutationObserver((records) => {
    for (const r of records) {
      if (r.target instanceof Element && r.target.closest('#terminal,.art-preview pre,.art-md'))
        continue;
      for (const n of r.removedNodes) if (n instanceof Element) observe(n, false);
      for (const n of r.addedNodes) if (n instanceof Element) observe(n, true);
      if (
        r.type === 'attributes' &&
        r.target instanceof Element &&
        r.target.matches('[data-use]')
      ) {
        observer.unobserve(r.target);
        observer.observe(r.target);
      }
    }
  });
  const dateFormatter = new Intl.DateTimeFormat('en-US', { timeZone: 'America/Chicago' });
  let date = dateFormatter.format(),
    lastLayout = layout();
  let wasHidden = document.hidden;
  function rescan() {
    if (document.hidden) {
      wasHidden = true;
      return flush();
    }
    const next = dateFormatter.format();
    if (next !== date || layout() !== lastLayout || wasHidden) {
      wasHidden = false;
      previous = '';
      if (next !== date) seen.clear();
      date = next;
      lastLayout = layout();
      observer.disconnect();
      observe(document.body, true);
    }
  }
  observe(document.body, true);
  changes.observe(document.body, {
    childList: true,
    subtree: true,
    attributes: true,
    attributeFilter: ['disabled', 'data-use'],
  });
  document.addEventListener('click', hit, options);
  document.addEventListener('change', hit, options);
  document.addEventListener('visibilitychange', rescan);
  window.addEventListener('pagehide', flush);
  window.addEventListener('resize', rescan);
  const check = setInterval(rescan, 60000);
  return {
    command(text: string) {
      count(commandId(text), 1);
    },
    async report(onClose?: () => void) {
      if (stopped || dialog?.open) return;
      flush();
      const box = document.createElement('dialog');
      dialog = box;
      box.className = 'usage-report';
      const title = url === '/usage' ? 'Terminal heat map' : 'Chat heat map';
      box.setAttribute('aria-label', title);
      box.innerHTML =
        '<header><h2></h2><button data-use="usage.close" aria-label="Close usage">×</button></header><div class="usage-body">Loading…</div>';
      box.querySelector('h2')!.textContent = title;
      const body = box.querySelector<HTMLElement>('.usage-body')!;
      box.querySelector('button')!.onclick = () => box.close();
      box.onclose = () => {
        box.remove();
        if (!stopped) onClose?.();
      };
      document.body.append(box);
      box.showModal();
      try {
        await Promise.all(inFlight);
        if (stopped || !box.open) return;
        const res = await post({ report: true });
        if (!res.ok) throw Error();
        const { periods, unread } = await res.json();
        if (stopped || !box.open) return;
        render(body, periods, unread);
        if (missed) body.prepend('Some counts could not be saved during this session.');
      } catch {
        body.textContent = 'Could not load usage. Close and try again.';
      }
    },
    stop() {
      stopped = true;
      dialog?.close();
      changes.disconnect();
      observer.disconnect();
      clearInterval(check);
      document.removeEventListener('click', hit, options);
      document.removeEventListener('change', hit, options);
      document.removeEventListener('visibilitychange', rescan);
      window.removeEventListener('pagehide', flush);
      window.removeEventListener('resize', rescan);
      flush();
    },
  };
}

function render(body: HTMLElement, periods: Period[], unread: boolean) {
  body.innerHTML =
    '<div class="usage-filters"><select data-use="usage.period" aria-label="Usage period"></select><select data-use="usage.layout" aria-label="Screen layout"><option value="phone">Phone</option><option value="wide">Wide</option></select></div><div class="usage-content"></div>';
  const [period, device] = body.querySelectorAll('select');
  const content = body.querySelector<HTMLElement>('.usage-content')!;
  for (const [i, p] of periods.entries())
    period.add(new Option(i ? p.start + ' – ' + p.end : 'Last 7 days', String(i)));
  if (unread && periods.length > 1) period.value = '1';
  device.value = layout();
  const initial = periods[Number(period.value)];
  if (!Object.keys(initial[layout()].counts).length)
    device.value = layout() === 'phone' ? 'wide' : 'phone';
  function draw() {
    const index = Number(period.value);
    const p = periods[index];
    const { counts, tips } = p[device.value as Layout];
    const entries = Object.entries(counts);
    const max = Math.max(1, ...entries.map(([, row]) => row[0]));
    let presses = 0,
      commands = 0;
    for (const [k, [n]] of entries)
      if (k.startsWith('/')) commands += n;
      else if (!k.startsWith('pair.')) presses += n;
    content.replaceChildren();
    const add = (tag: string, text: string, cls = '') => {
      const node = document.createElement(tag);
      node.textContent = text;
      node.className = cls;
      content.append(node);
      return node;
    };
    add('p', p.start + ' – ' + p.end + ' · Central time', 'usage-note');
    add('h3', presses + ' presses · ' + commands + ' slash commands', 'usage-total');
    const card = add('section', '', 'usage-advice');
    const head = document.createElement('b');
    head.textContent = index ? 'Weekly layout review' : 'Layout suggestions so far';
    card.append(head);
    for (const tip of tips) {
      const node = document.createElement('p');
      node.textContent = tip;
      card.append(node);
    }
    add('h3', 'Activity by control');
    add(
      'p',
      'Darker purple means more uses. Zero means a control was on screen without a press.',
      'usage-note',
    );
    if (!entries.length) add('p', 'No activity recorded for this layout yet.');
    for (const [name, group] of Object.entries(groups)) {
      const items = Object.entries(group).filter(([id]) => counts[id]);
      if (!items.length) continue;
      if (name === 'Slash commands') items.sort(([a], [b]) => counts[b][0] - counts[a][0]);
      add('h4', name);
      const grid = add('div', '', 'usage-grid');
      for (const [id, label] of items) {
        const [n, days] = counts[id];
        const cell = document.createElement('div');
        cell.className = 'usage-tier-' + (n ? Math.ceil(Math.sqrt(n / max) * 4) : 0);
        cell.title = label + ' · ' + days + ' days';
        const value = document.createElement('strong');
        value.textContent = String(n);
        cell.append(value, label);
        grid.append(cell);
      }
    }
    add(
      'p',
      'New reviews every Monday. Daily counts stay here for 35 days. Command arguments, drafts and terminal output are excluded.',
      'usage-note',
    );
  }
  device.onchange = period.onchange = draw;
  draw();
}
