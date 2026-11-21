// Node unit tests for the cast Looks helpers used by the detail panel (src/looks.ts). No browser.
// Run: node --test test/looks.test.mjs   (from display/graph-navigator; Node >= 22.13 strips the types)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { castLooksHtml, hiddenProp } from '../src/looks.ts';

const tp = new Map([['tp_a', 1], ['tp_b', 4], ['tp_c', 2]]);
const tpNumber = id => tp.get(id) ?? null;
const media = [
  { media_id: 'm_sheet', thumbnail_url: 'https://cdn.example/sheet.webp', role: 'sheet', label: 'Sheet' },
  { media_id: 'm_icon', thumbnail_url: 'https://cdn.example/icon.webp', role: 'icon', label: 'Icon' },
];
const identities = [
  { name: 'Mara', age: 34, is_base: true, sheet_media_id: 'm_sheet', icon_media_id: 'm_icon', states: [
    { differences: 'Rain coat', time_points: ['tp_b', 'tp_a'], confirmed: true },
    { differences: null, time_points: [], confirmed: false },
  ] },
  { name: 'Mara (older)', age: '61', is_base: false, sheet_media_id: 'm_missing', icon_media_id: null, states: [] },
];

test('castLooksHtml returns nothing for missing or empty identities', () => {
  assert.equal(castLooksHtml(undefined, media, tpNumber), '');
  assert.equal(castLooksHtml(null, media, tpNumber), '');
  assert.equal(castLooksHtml('Mara', media, tpNumber), '');
  assert.equal(castLooksHtml([], media, tpNumber), '');
});

test('castLooksHtml shows names, base marker, age, count and states in time point order', () => {
  const html = castLooksHtml(identities, media, tpNumber);
  assert.match(html, /aria-label="Looks"/);
  assert.match(html, />Looks · 2</);
  assert.match(html, /font-medium">Mara </);
  assert.match(html, />base</);
  assert.match(html, /age 34/);
  assert.match(html, /age 61/);
  assert.match(html, /Rain coat/);
  assert.match(html, /time point 1, 4/);
  assert.match(html, />confirmed</);
  assert.match(html, /No looks yet/);
  assert.match(html, /no time point/);
  assert.match(html, />suggested</);
  assert.match(html, />Look</, 'a state without differences reads as Look');
});

test('castLooksHtml shows sheet and icon thumbnails only when the media is linked to the node', () => {
  const html = castLooksHtml(identities, media, tpNumber);
  assert.match(html, /src="https:\/\/cdn\.example\/sheet\.webp"/);
  assert.match(html, /src="https:\/\/cdn\.example\/icon\.webp"/);
  assert.equal((html.match(/<img /g) ?? []).length, 2, 'the missing sheet for the older identity adds no image');
});

test('castLooksHtml prints no ids and no raw media ids', () => {
  const html = castLooksHtml(identities, media, tpNumber);
  assert.doesNotMatch(html, /m_sheet|m_icon|m_missing|tp_a|tp_b/);
  assert.doesNotMatch(html, /media_id|sheet_media_id|icon_media_id/);
});

test('castLooksHtml escapes names and differences', () => {
  const html = castLooksHtml([{ name: '<b>x</b>', age: '"5"', states: [{ differences: '<i>&', time_points: [], confirmed: true }] }], [], tpNumber);
  assert.doesNotMatch(html, /<b>x<\/b>/);
  assert.match(html, /&lt;b&gt;x&lt;\/b&gt;/);
  assert.match(html, /&lt;i&gt;&amp;/);
  assert.match(html, /&quot;5&quot;/);
});

test('castLooksHtml ignores time points it cannot number', () => {
  const html = castLooksHtml([{ name: 'A', states: [{ differences: 'D', time_points: ['tp_zzz'], confirmed: false }] }], [], tpNumber);
  assert.match(html, /no time point/);
});

test('hiddenProp hides identities, media and id keys and any value carrying a media_id', () => {
  assert.equal(hiddenProp('identities', []), true);
  assert.equal(hiddenProp('media', []), true);
  assert.equal(hiddenProp('media_ids', ['x']), true);
  assert.equal(hiddenProp('node_id', 'x'), true);
  assert.equal(hiddenProp('id', 'x'), true);
  assert.equal(hiddenProp('sheet_media_id', 'x'), true);
  assert.equal(hiddenProp('reference', { media_id: 'm1' }), true);
});

test('hiddenProp keeps plain props visible', () => {
  assert.equal(hiddenProp('also_known_as', 'Mara Vale'), false);
  assert.equal(hiddenProp('description', 'A courier'), false);
  assert.equal(hiddenProp('idle_time', '10 min'), false, 'id only counts as a whole word part');
});
