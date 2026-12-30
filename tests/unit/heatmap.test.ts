import { test } from 'node:test';
import assert from 'node:assert/strict';
import catalog from '../../src/lib/controls.json';
import { mainViews, scene } from '../../src/lib/heatmap';

function controls(html: string) {
  return Array.from(html.matchAll(/data-heat="([^"]+)"/g), (m) => m[1]);
}

test('maps cover app buttons and never invoke the real controls', () => {
  const mapped = new Set<string>();
  for (const terminal of [false, true]) {
    for (const name of mainViews(terminal)) {
      for (const wide of [false, true]) {
        const markup = scene(name, wide, terminal, () => true);
        assert.doesNotMatch(markup, /data-use|<form|<input|<iframe|<a |undefined/);
        const ids = controls(markup);
        assert.ok(ids.length);
        assert.equal(new Set(ids).size, ids.length, name);
        for (const id of ids) {
          assert.equal(terminal || !/^(term|key)\./.test(id), true, id);
          assert.equal(!terminal || /^(term|key|file)\./.test(id), true, id);
          mapped.add(id);
        }
      }
    }
  }
  const expected = Object.values(catalog)
    .flatMap((group) => Object.keys(group))
    .filter((id) => !id.startsWith('/') && !id.startsWith('pair.') && !id.startsWith('usage.'));
  assert.deepEqual(mapped, new Set(expected));
});

test('terminal preserves shortcut order and the phone menu position', () => {
  for (const wide of [true, false]) {
    const ids = controls(scene('Terminal', wide, true, () => false));
    assert.deepEqual(
      ids.filter((id) => id in catalog['Shortcut keys']),
      Object.keys(catalog['Shortcut keys']),
    );
    assert.equal(ids.includes('term.pane'), wide);
    assert.deepEqual(ids.slice(-7 - Number(!wide)), [
      'term.attach', 'key.slash', 'key.dollar', 'key.up', 'key.down', 'term.compose', 'term.swap',
      ...(!wide ? ['term.menu'] : []),
    ]);
    const draft = controls(scene('Draft', wide, true, () => false));
    assert.ok(draft.includes('term.insert') && draft.includes('term.send'));
    assert.ok(!draft.includes('term.direct'));
  }
});
