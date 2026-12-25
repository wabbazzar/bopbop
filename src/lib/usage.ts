import catalog from './controls.json';
import './usage.css';
import { mainViews, scene } from './heatmap';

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
      // Intersection alone also sees buttons behind an open dialog.
      const modal = document.querySelector('dialog:modal');
      for (const entry of entries) {
        const node = entry.target as HTMLElement;
        if (
          entry.intersectionRatio >= 0.5 &&
          entry.isIntersecting &&
          node.isConnected &&
          !document.hidden &&
          (!modal || node.closest('dialog:modal')) &&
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
    let uncovered = false;
    for (const r of records) {
      if (r.target instanceof Element && r.target.closest('#terminal,.art-preview pre,.art-md'))
        continue;
      for (const n of r.removedNodes) if (n instanceof Element) {
        observe(n, false);
        if (n instanceof HTMLDialogElement) uncovered = true;
      }
      for (const n of r.addedNodes) if (n instanceof Element) observe(n, true);
      if (r.type === 'attributes' && r.target instanceof Element &&
          (r.attributeName === 'open' || r.attributeName === 'inert') &&
          !r.target.hasAttribute(r.attributeName)) uncovered = true;
      if (
        r.type === 'attributes' &&
        r.target instanceof Element &&
        r.target.matches('[data-use]')
      ) {
        observer.unobserve(r.target);
        observer.observe(r.target);
      }
    }
    if (uncovered) {
      observer.disconnect();
      observe(document.body, true);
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
    attributeFilter: ['disabled', 'data-use', 'open', 'inert'],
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
        render(body, periods, unread, url === '/usage');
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

function render(body: HTMLElement, periods: Period[], unread: boolean, terminal: boolean) {
  body.innerHTML = `
    <div class="usage-filters">
      <select data-use="usage.screen" aria-label="Map screen"></select>
      <select data-use="usage.layout" aria-label="Screen layout"><option value="phone">Phone</option><option value="wide">Wide</option></select>
      <select data-use="usage.period" aria-label="Usage period"></select>
    </div>
    <div class="usage-note"></div>
    <div class="usage-stage">
      <div class="hm-window"><div class="hm-canvas"></div></div>
      <div class="hm-info">
        <div class="hm-scale"><span>Low</span><div></div><span></span></div>
        <div class="hm-legend">0 · Seen, unused <span>– · No data</span></div>
        <div class="hm-inspector" aria-live="polite"></div>
        <div class="hm-ranking"></div>
      </div>
    </div>
    <section class="usage-advice"></section>
    <div class="hm-extras"></div>
    <details class="hm-breakdown"><summary data-use="usage.breakdown">All controls</summary><div></div></details>
    <p class="usage-foot">Counts combine your devices by screen width. Reviews update Mondays and cover up to 35 days. The map uses representative layouts. Messages, files, command arguments and terminal output stay out of this report.${terminal ? ' Only text inserted or sent from Draft counts toward slash commands. Direct typing stays private.' : ''}</p>`;
  const [view, device, period] = body.querySelectorAll('select');
  const get = (s: string) => body.querySelector<HTMLElement>(s)!;
  const canvas = get('.hm-canvas'),
    detail = get('.hm-inspector'),
    ranking = get('.hm-ranking');
  const labels: Record<string, string> = Object.assign({}, ...Object.values(groups));
  for (const option of mainViews(terminal)) view.add(new Option(option, option));
  for (const [i, p] of periods.entries())
    period.add(
      new Option(i ? p.start.slice(5) + ' – ' + p.end.slice(5) : 'Last 7 days', String(i)),
    );
  if (unread && periods.length > 1) period.value = '1';
  const initial = periods[Number(period.value)],
    other = layout() === 'phone' ? 'wide' : 'phone';
  device.value =
    Object.keys(initial[layout()].counts).length || !Object.keys(initial[other].counts).length
      ? layout()
      : other;
  const text = (parent: HTMLElement, tag: string, value: string, cls = '') => {
    const el = document.createElement(tag);
    el.textContent = value;
    el.className = cls;
    parent.append(el);
    return el;
  };
  const number = (n: number) => n.toLocaleString('en-US');
  const short = (n: number) =>
    n < 1000
      ? String(n)
      : Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 1 }).format(n);
  function draw() {
    const index = Number(period.value),
      p = periods[index];
    const { counts, tips } = p[device.value as Layout];
    const ids = Object.keys(counts)
      .filter((id) => labels[id])
      .sort((a, b) => counts[b][0] - counts[a][0]);
    const total = (list: string[]) => list.reduce((n, id) => n + counts[id][0], 0);
    const commands = ids.filter((id) => id.startsWith('/')),
      pairs = ids.filter((id) => id.startsWith('pair.'));
    const buttons = ids.filter((id) => !id.startsWith('/') && !id.startsWith('pair.'));
    const presses = total(buttons);
    const max = Math.max(
      1,
      ...buttons.filter((id) => !id.startsWith('usage.')).map((id) => counts[id][0]),
    );
    const tone = (id: string) =>
      !counts[id] ? 'absent' : String(Math.min(6, Math.ceil(6 * Math.sqrt(counts[id][0] / max))));
    get('.usage-note').textContent =
      number(presses) +
      ' presses · ' +
      number(total(commands)) +
      ' slash commands · ' +
      p.start +
      ' – ' +
      p.end +
      ' CT';
    const wide = device.value === 'wide';
    const windowBox = get('.hm-window');
    windowBox.scrollTo(0, 0);
    body.dataset.layout = device.value;
    canvas.dataset.view = view.value;
    canvas.innerHTML = scene(view.value, wide, terminal, (id) => !!counts[id]);
    const targets = Array.from(canvas.querySelectorAll<HTMLButtonElement>('[data-heat]'));
    const mapped = Array.from(new Set(targets.map((el) => el.dataset.heat!)));
    get('.hm-scale span:last-child').textContent = 'Peak · ' + number(max);
    get('.hm-scale').hidden = !buttons.some((id) => !id.startsWith('usage.') && counts[id][0]);
    let current = '';
    const pick = (id: string) => {
      if (current === id) return;
      current = id;
      const [n, days, top] = counts[id] || [0, 0, 0];
      for (const el of body.querySelectorAll<HTMLElement>('[data-heat]'))
        el.setAttribute('aria-pressed', String(el.dataset.heat === id));
      detail.replaceChildren();
      const h = text(detail, 'div', '', 'hm-picked');
      text(h, 'b', labels[id]);
      const badge = text(h, 'strong', counts[id] ? number(n) : '–');
      badge.dataset.tone = tone(id);
      if (!days) {
        text(detail, 'p', 'No data for this control in the selected layout and period.');
        return;
      }
      const percent = presses ? Math.round((100 * n) / presses) : 0;
      text(
        detail,
        'p',
        (percent === 0 && n ? '<1' : percent) +
          '% of presses · Seen on ' +
          days +
          (days === 1 ? ' day' : ' days'),
      );
      text(detail, 'p', number(top) + ' in the top third of the screen');
    };
    const bind = (el: HTMLButtonElement) => {
      const id = el.dataset.heat!;
      const n = counts[id]?.[0];
      el.dataset.tone = tone(id);
      el.setAttribute(
        'aria-label',
        labels[id] + ' · ' + (n == null ? 'No data' : number(n) + ' presses'),
      );
      el.querySelector('strong')!.textContent = n == null ? '–' : short(n);
      el.onclick = el.onfocus = () => pick(id);
      el.onpointerenter = (e) => {
        if (e.pointerType === 'mouse') pick(id);
      };
    };
    targets.forEach(bind);
    const sorted = mapped
      .filter((id) => counts[id]?.[0])
      .sort((a, b) => counts[b][0] - counts[a][0]);
    ranking.replaceChildren();
    if (sorted.length) {
      text(ranking, 'h3', 'Most used here');
      for (const id of sorted.slice(0, 4)) {
        const el = document.createElement('button');
        el.type = 'button';
        el.dataset.heat = id;
        text(el, 'span', labels[id]);
        text(el, 'strong', '');
        bind(el);
        el.onclick = () => {
          pick(id);
          targets
            .find((button) => button.dataset.heat === id)
            ?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
        };
        ranking.append(el);
      }
    } else
      text(
        ranking,
        'p',
        ids.length ? 'No presses on this screen.' : 'No activity recorded for this layout yet.',
      );
    pick(sorted[0] || mapped.find((id) => !!counts[id]) || mapped[0]);
    const advice = get('.usage-advice');
    advice.replaceChildren();
    text(advice, 'h3', index ? 'Weekly layout review' : 'Layout suggestions so far');
    for (const tip of tips) text(advice, 'p', tip);
    const extras = get('.hm-extras'),
      list = get('.hm-breakdown div');
    extras.replaceChildren();
    list.replaceChildren();
    function rows(parent: HTMLElement, title: string, actions: string[]) {
      if (!actions.length) return;
      const section = text(parent, 'section', '');
      text(section, 'h4', title);
      for (const id of actions) {
        const locate = parent === list && !id.startsWith('usage.');
        const row = text(section, locate ? 'button' : 'div', '', 'hm-stat');
        if (locate) {
          row.title = 'Show on map';
          row.onclick = () => {
            const screen = mainViews(terminal).find((name) =>
              scene(name, wide, terminal, (id) => !!counts[id]).includes('data-heat="' + id + '"'),
            );
            if (!screen) return;
            view.value = screen;
            draw();
            const target = canvas.querySelector<HTMLButtonElement>('[data-heat="' + id + '"]')!;
            target.focus({ preventScroll: true });
            target.scrollIntoView({ block: 'center', inline: 'nearest' });
          };
        }
        text(row, 'span', labels[id]);
        if (parent === list) {
          row.dataset.tone = tone(id);
          text(row, 'small', counts[id][1] + 'd seen');
        } else {
          const bar = document.createElement('meter');
          bar.max = counts[actions[0]][0] || 1;
          bar.value = counts[id][0];
          bar.setAttribute('aria-hidden', 'true');
          row.append(bar);
        }
        text(row, 'strong', number(counts[id][0]));
      }
    }
    rows(extras, 'Slash commands', commands);
    rows(extras, 'Two-step actions', pairs);
    for (const [name, group] of Object.entries(groups))
      rows(
        list,
        name,
        buttons.filter((id) => id in group),
      );
    if (!buttons.length) text(list, 'p', 'No controls recorded.');
  }
  device.onchange = period.onchange = view.onchange = draw;
  draw();
}
