// These are inert, catalog-only views. Never clone an app DOM or render a
// session, draft, transcript, file, or screen capture inside a report.
import catalog from './controls.json';

const icons: Record<string, string> = {
  'nav.artifacts': 'M3 6h7l2 2h9v12H3zM3 10h18',
  'nav.new': 'M12 5v14M5 12h14',
  'nav.terminal': 'M3 4h18v16H3zM6 8l4 4-4 4m7 0h5',
  'nav.tv': 'M3 5h18v13H3zM8 21h8m-4-3v3',
  'nav.settings': 'M3 7h5m5 0h8M3 17h9m5 0h4M8 4h5v6H8zM12 14h5v6h-5z',
  'chat.send': 'M12 20V4M5 11l7-7 7 7',
  'chat.attach': 'M12 5v14M5 12h14',
  'term.attach': 'M12 5v14M5 12h14',
  'term.back': 'M15 4l-8 8 8 8',
  'term.menu': 'M4 6h16M4 12h16M4 18h16',
  'term.swap': 'M3 7h18l-4-4M21 17H3l4 4',
  'term.links':
    'M10 13a5 5 0 0 0 7 .5l4-4a5 5 0 0 0-7-7l-2.3 2.3M14 11a5 5 0 0 0-7-.5l-4 4a5 5 0 0 0 7 7l2.3-2.3',
};
const glyphs: Record<string, string> = {
  'term.smaller': 'A−',
  'term.larger': 'A+',
  'term.manage': '•••',
  'term.detach': '×',
  'key.slash': '/',
  'key.dollar': '$',
  'term.fold': '⌄',
  'key.stop': '^C',
  'key.shiftLeft': '⇧←',
  'key.history': 'Hist',
  'file.close': '×',
  'file.refresh': '↻',
  'file.upload': '↑',
  'term.cancel': '×',
  'term.closeManage': '×',
  'settings.close': '×',
  'term.pin': '☆',
  'term.unpin': '★',
  'file.star': '☆',
  'file.unstar': '★',
  'term.cancelFile': '×',
  'chat.close': '×',
  'chat.remove': '×',
  'term.remove': '×',
};
const labels: Record<string, string> = Object.assign({}, ...Object.values(catalog));
export const mainViews = (term: boolean) =>
  term
    ? [
        'Terminal',
        'Draft',
        'Sessions',
        'New session',
        'Manage',
        'Output',
        'Attach',
        'Artifacts',
        'File viewer',
      ]
    : [
        'Chat',
        'My apps',
        'Settings',
        'Morning brief',
        'TV',
        'Attach',
        'Chat actions',
        'Artifacts',
        'File viewer',
        'Private view',
      ];

// Keys and labels come from the fixed catalog. Counts are applied separately.
export function scene(name: string, wide: boolean, term: boolean, seen: (id: string) => boolean) {
  const key = (id: string, label?: string) => {
    const path = icons[id];
    const icon = path
      ? '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="' + path + '"/></svg>'
      : '';
    return (
      '<button type="button" data-heat="' +
      id +
      '"><span>' +
      icon +
      (label ?? glyphs[id] ?? (icon ? '' : labels[id])) +
      '</span><strong></strong></button>'
    );
  };
  const row = (...items: string[]) => '<div class="hm-row">' + items.join('') + '</div>';
  const keys = (ids: string[]) => ids.map((id) => key(id)).join('');
  const lines =
    '<div class="hm-lines" aria-hidden="true"><span></span><span></span><span></span></div>';
  const spacer = '<div class="hm-space"></div>';
  const heading = (text: string, ...actions: string[]) =>
    row('<b>' + text + '</b>', spacer, ...actions);
  const panel = (title: string, body: string, close?: string) =>
    '<div class="hm-sheet">' + heading(title, close ? key(close) : '') + body + '</div>';
  const brand = '<b class="hm-brand">BopBop<span>.</span></b>';
  const appList = () => {
    const ids = Object.keys(catalog['Connection switches']).map((id) => id.split('.')[1]);
    const rows = ids
      .map((app) => {
        const choices = ['app.' + app, 'setup.' + app].filter(seen);
        return choices
          .map((id) => key(id, labels[id] + (id.startsWith('app.') ? ' ↗' : ' ›')))
          .join('');
      })
      .join('');
    return (
      '<div class="hm-apps"><b>My apps</b>' +
      rows +
      key('apps.tv', 'Living room TV') +
      key('apps.manage', 'Manage connections') +
      (seen('apps.reload') ? key('apps.reload') : '') +
      '</div>'
    );
  };
  const sessions = () =>
    '<div class="hm-sessions">' +
    row('<b>❯_</b>', spacer, key('term.artifacts'), key('term.lock')) +
    heading('Sessions', key('term.new', '＋ New')) +
    row(key('term.pane', 'Open pane'), key('term.pin'), key('term.unpin')) +
    lines +
    lines +
    spacer +
    row(key('term.usage', 'Heat map'), key('term.refresh')) +
    '</div>';
  const chatHeader = row(
    brand,
    spacer,
    ...['nav.artifacts', 'nav.new', 'nav.terminal', 'nav.tv', 'nav.settings'].map((id) =>
      key(id, wide ? labels[id] : ''),
    ),
  );
  const viewer = '<div class="hm-wall">' + lines + lines + '</div>';
  switch (name) {
    case 'Chat':
      return (
        '<div class="hm-chat">' +
        chatHeader +
        '<div class="hm-work"><div class="hm-talk"><img alt="" src="/bopbop.svg">' +
        key('chat.previous', 'Show earlier chats') +
        '<div class="hm-bubbles">' +
        lines +
        lines +
        lines +
        '</div>' +
        key('chat.model', 'Change model') +
        '<div class="hm-prompt">' +
        key('chat.attach') +
        '<span>Ask BopBop…</span>' +
        key('chat.send') +
        '</div>' +
        key('chat.briefLink', 'Morning brief ↗') +
        '</div>' +
        (wide ? appList() : '') +
        '</div></div>'
      );
    case 'My apps':
      return (
        '<div class="hm-chat">' +
        chatHeader +
        '<div class="hm-work"><div class="hm-talk"><img alt="" src="/bopbop.svg">' +
        key('chat.brief', 'Morning brief ↗') +
        '<div class="hm-prompt">' +
        key('chat.attach') +
        '<span>Ask BopBop…</span>' +
        key('chat.send') +
        '</div></div>' +
        appList() +
        '</div></div>'
      );
    case 'Terminal':
      return (
        '<div class="hm-terminal">' +
        (wide ? sessions() : '') +
        '<div class="hm-desk">' +
        row(
          key('term.back'),
          wide ? key('term.menu') : '',
          '<b>Terminal</b>',
          spacer,
          ...['term.smaller', 'term.larger', 'term.links', 'term.manage', 'term.detach'].map((id) =>
            key(id),
          ),
        ) +
        '<div class="hm-output" aria-hidden="true">' +
        lines +
        lines +
        '<span>❯ ▋</span></div>' +
        '<div class="hm-mux" aria-hidden="true"><span></span><span></span></div>' +
        '<div class="hm-keys">' +
        keys(Object.keys(catalog['Shortcut keys'])) +
        '</div>' +
        '<div class="hm-fixed">' +
        keys(['term.attach', 'key.slash', 'key.dollar', 'key.up', 'key.down', 'term.compose', 'term.swap']) +
        (wide ? '' : key('term.menu')) +
        '</div>' +
        '</div></div>'
      );
    case 'Draft':
      return (
        row(
          key('term.attach'),
          '<div class="hm-draft">Draft</div>',
          key('term.insert'),
          key('term.send'),
          key('term.fold'),
          wide ? '' : key('term.menu'),
        ) + (seen('term.direct') ? row(key('term.direct')) : '')
      );
    case 'Sessions':
      return sessions();
    case 'New session':
      return panel(
        name,
        keys(['term.agent', 'term.model', 'term.project']) +
          '<div class="hm-draft">Session name</div>' +
          key('term.create'),
        'term.cancel',
      );
    case 'Manage':
      return panel(
        'Manage session',
        row(key('term.rename'), key('term.end')) + lines + row(key('term.no'), key('term.yes')),
        'term.closeManage',
      );
    case 'Output':
      return (
        panel('Terminal links', key('term.link'), 'term.closeLinks') +
        panel(
          'Copy selected text',
          lines + row(key('term.copySelection'), key('term.cancelSelection')),
          'term.closeCopy',
        ) +
        row(key('term.start'), key('term.jump'))
      );
    case 'Attach':
      return (
        panel(
          'Add attachment',
          term ? keys(['term.choose', 'term.recent']) : keys(['chat.choose', 'chat.recent']),
          term ? 'term.cancelFile' : 'chat.close',
        ) + row('<div class="hm-draft">Attachment</div>', key(term ? 'term.remove' : 'chat.remove'))
      );
    case 'Chat actions':
      return (
        panel(
          'Attachment',
          key('chat.view') + row(key('chat.save'), key('chat.paste'), key('chat.dismiss', '×')),
        ) +
        panel(
          'Calendar event',
          lines + key('chat.confirm') + row(key('chat.calendar'), key('chat.enable')),
        ) + panel('Stirberry note', lines + key('chat.note')) +
        panel('Gmail filter', lines + row(key('chat.filter'), key('chat.filterAccess'))) +
        panel('Unconfirmed message', row(key('chat.restore'), key('chat.discard')))
      );
    case 'Private view':
      return (
        row(key('nav.back'), spacer, key('nav.files')) +
        viewer +
        row(key('nav.retry'), key('nav.separate'))
      );
    case 'Settings':
      return (
        heading('Settings', key('settings.logout'), key('settings.close')) +
        row(key('settings.usage'), key('settings.terminalUsage')) +
        '<div class="hm-settings"><div>' +
        panel(
          'Google',
          row(key('settings.connect'), key('settings.disconnect')) +
            row(key('settings.allow'), key('settings.filters')) + key('settings.privacy'),
        ) +
        panel(
          'Chat & privacy',
          keys([
            'settings.size',
            'settings.model',
            'settings.delete',
            'settings.review',
            'settings.example',
          ]),
        ) +
        '</div>' +
        panel(
          'Connected apps',
          keys([
            ...Object.keys(catalog['Connection switches']),
            'settings.terminal',
            'settings.tv',
            'settings.specialist',
          ]),
        ) +
        '</div>'
      );
    case 'Morning brief':
      return panel(
        name,
        row(key('brief.today'), key('brief.week')) +
          lines +
          lines +
          key('brief.plan') +
          row(key('brief.share'), key('brief.remove')) +
          key('brief.trip') +
          key('brief.manage'),
        'settings.close',
      );
    case 'TV':
      return panel(
        'Living room TV',
        row(key('tv.refresh'), key('tv.home'), key('tv.power')) +
          row('<div class="hm-draft">App name</div>', key('tv.request')) +
          row(key('tv.find'), key('tv.remove')) +
          lines +
          row(key('tv.launch'), key('tv.pin')),
        'settings.close',
      );
    case 'Artifacts':
      return (
        heading('Artifacts', key('file.refresh'), key('file.upload'), key('file.close')) +
        row(key('file.recent'), key('file.saved')) +
        (term ? '' : key('file.unlock')) +
        '<div class="hm-draft">Search artifacts</div>' +
        row(key('file.project'), key('file.type')) +
        row(key('file.open'), key('file.star'), key('file.unstar')) +
        lines +
        lines
      );
    case 'File viewer':
      return (
        row(key('file.all'), key('file.tab'), key('file.close')) +
        viewer +
        row(key('file.previous'), key('file.next')) +
        row(key('file.pdfBack'), key('file.pdfNext')) +
        key('file.html') +
        row(key('file.download'), term ? key('file.attach') : '', key('file.attachChat')) +
        row(key('file.share'), key('file.signal'), key('file.memos')) +
        row(key('file.details'), key('file.rename'), key('file.delete'))
      );
    default:
      return '';
  }
}
