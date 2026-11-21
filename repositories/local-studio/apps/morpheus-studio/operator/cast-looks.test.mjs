import test from 'node:test';
import assert from 'node:assert/strict';
import { GraphNavigator, castLooksHtml, hiddenProp } from '../src/cloud-studio/vendor/graph-navigator/graph-navigator.js';

const ID = 'identity_evan_base_0001';
const MEDIA_SHEET = 'media_' + 'b'.repeat(32);
const MEDIA_BOARD = 'media_' + 'c'.repeat(32);
const TP1 = 'time_point_0001';
const TP2 = 'time_point_0002';
const TP5 = 'time_point_0005';

const identities = [
  {
    id: ID, name: 'Evan Mercer', age: null, is_base: true,
    sheet_media_id: MEDIA_SHEET, icon_media_id: null,
    states: [
      { id: 'state_a', differences: 'Torn coat, bandaged hand', time_points: [TP5, TP2], confirmed: true, media_ids: [MEDIA_BOARD] },
      { id: 'state_b', differences: 'Wet hair', time_points: [], confirmed: false, media_ids: [] },
    ],
  },
  { id: 'identity_evan_age_0002', name: 'Evan Mercer (young)', age: 12, is_base: false, sheet_media_id: null, icon_media_id: null, states: [] },
];

const media = [
  { media_id: MEDIA_SHEET, role: 'sheet', label: 'Evan sheet', thumbnail_url: 'https://cdn.example/sheet.png' },
  { media_id: MEDIA_BOARD, role: 'frame', label: 'Frame 1', thumbnail_url: 'https://cdn.example/board.png' },
];
const tpNumber = id => ({ [TP1]: 1, [TP2]: 2, [TP5]: 5 })[id] ?? null;

test('castLooksHtml prints nothing without identities', () => {
  assert.equal(castLooksHtml(undefined), '');
  assert.equal(castLooksHtml([]), '');
  assert.equal(castLooksHtml('not a list'), '');
});

test('castLooksHtml shows names, base and age, states in plain words with sorted time point numbers', () => {
  const html = castLooksHtml(identities, media, tpNumber);
  assert.match(html, /aria-label="Looks"/);
  assert.match(html, /Looks · 2/);
  assert.match(html, /<div class="font-medium">Evan Mercer <span/);
  assert.match(html, />base</);
  assert.match(html, /· age 12/);
  assert.match(html, /Torn coat, bandaged hand/);
  assert.match(html, /time point 2, 5/);
  assert.match(html, />confirmed</);
  assert.match(html, /Wet hair/);
  assert.match(html, /no time point/);
  assert.match(html, />suggested</);
  assert.match(html, /No looks yet/);
});

test('castLooksHtml shows the sheet thumbnail from linked media and never prints ids', () => {
  const html = castLooksHtml(identities, media, tpNumber);
  assert.match(html, /src="https:\/\/cdn\.example\/sheet\.png"/);
  assert.match(html, />Sheet</);
  assert.doesNotMatch(html, /cdn\.example\/board\.png/);
  assert.doesNotMatch(html, /identity_|media_|time_point_|state_/);
});

test('castLooksHtml escapes names and differences', () => {
  const html = castLooksHtml([{ id: 'x', name: '<img src=x onerror=1>', age: null, is_base: false, states: [{ differences: '<b>x</b>', time_points: [], confirmed: false }] }]);
  assert.doesNotMatch(html, /<img src=x/);
  assert.match(html, /&lt;img src=x onerror=1&gt;/);
  assert.match(html, /&lt;b&gt;x&lt;\/b&gt;/);
});

test('hiddenProp hides identities, media and id props and keeps plain props', () => {
  assert.equal(hiddenProp('identities', identities), true);
  assert.equal(hiddenProp('sheet_media_id', 'media_x'), true);
  assert.equal(hiddenProp('media_ids', []), true);
  assert.equal(hiddenProp('board', { media_id: MEDIA_BOARD }), true);
  assert.equal(hiddenProp('node_id', 'n1'), true);
  assert.equal(hiddenProp('Also known as', 'Evan'), false);
  assert.equal(hiddenProp('Role', 'lead'), false);
});

// Runs the real renderDetail against a stub navigator and returns the HTML it hands to the panel.
function detailHtml(node, extra = {}) {
  let out = null;
  const timeNodes = [[TP1, 0], [TP2, 1], [TP5, 4]].map(([id, i]) => [id, { id, type: 'TP', label: 'tp', timeIndex: i }]);
  const fake = {
    selected: node,
    pendingDetailScroll: undefined,
    detailNode: undefined,
    nodes: new Map([...timeNodes, [node.id, node]]),
    el: { detail: {} },
    clearDetailScrollRestore() {},
    updatePanelMode() {},
    scopedNeighbours: () => new Set(),
    inWindow: () => false,
    replacePanel(el, html) { out = html; return false; },
    opts: {},
    titleHtml(n) { return GraphNavigator.prototype.titleHtml.call(this, n); },
    ...extra,
  };
  GraphNavigator.prototype.renderDetail.call(fake);
  return out;
}

test('renderDetail shows Looks for a cast node and keeps identities JSON and board media out of the props list', () => {
  const node = {
    id: 'node_evan', label: 'Evan Mercer', type: 'CHARACTER', level: 'L4',
    props: { 'Also known as': 'Ev', identities, linked_media_id: MEDIA_BOARD },
    media: [{ media_id: MEDIA_SHEET, role: 'sheet', label: 'Evan sheet', thumbnail_url: 'https://cdn.example/sheet.png' }],
  };
  const html = detailHtml(node);
  assert.match(html, /aria-label="Looks"/);
  assert.match(html, /Torn coat, bandaged hand/);
  assert.match(html, /time point 2, 5/);
  assert.match(html, /Also known as/);
  assert.doesNotMatch(html, new RegExp(`"identities"|identity_evan|linked_media_id|${MEDIA_BOARD}`));
  assert.doesNotMatch(html, />identities</);
});

test('renderDetail: a pencil beside the name only when the host can rename; while renaming, the name field with Save and Cancel', () => {
  const node = { id: 'character_mei', label: 'Mei "Lin"', type: 'CHARACTER', level: 'L4', props: {} };
  assert.doesNotMatch(detailHtml(node), /data-rename-act/);
  const onRename = async () => {};
  const shown = detailHtml(node, { opts: { onRename } });
  assert.match(shown, /data-rename-act="edit" aria-label="Rename Mei &quot;Lin&quot;"/);
  assert.doesNotMatch(shown, /data-rename-input/);
  const tp = { id: TP1, label: 'tp', type: 'TIME_POINT', level: 'L0', timeIndex: 0, props: {} };
  assert.doesNotMatch(detailHtml(tp, { opts: { onRename } }), /data-rename-act/);
  const el = { detail: { querySelector: () => null } };
  const open = detailHtml(node, { opts: { onRename }, el, renaming: 'character_mei', renameError: 'The story is still being built.' });
  assert.match(open, /data-rename-input aria-label="New name" maxlength="120" value="Mei &quot;Lin&quot;"/);
  assert.match(open, /data-rename-act="save"/);
  assert.match(open, /data-rename-act="cancel"/);
  assert.match(open, /role="alert"[^>]*>The story is still being built\.</);
  const busy = detailHtml(node, { opts: { onRename }, el, renaming: 'character_mei', renameBusy: true });
  assert.match(busy, /Saving…/);
  // The field stays focusable while saving (read-only, not disabled), so Escape lands on it and never closes the panel.
  assert.match(busy, /data-rename-input[^>]* readonly/);
});

test('renderDetail prints no Looks section for a node without identities', () => {
  const html = detailHtml({ id: 'node_loc', label: 'Harbour', type: 'LOCATION', level: 'L4', props: { Mood: 'grey' } });
  assert.doesNotMatch(html, /aria-label="Looks"/);
  assert.match(html, /Mood/);
});
