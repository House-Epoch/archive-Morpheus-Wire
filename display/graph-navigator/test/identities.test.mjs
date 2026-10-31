// Node unit tests for the merge and identity helpers used by the detail panel (src/identities.ts). No browser.
// Run: node --test test/identities.test.mjs   (from display/graph-navigator; Node >= 22.13 strips the types)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { isCast, canMerge, otherNames, mergeConfirmHtml, identitiesHtml } from '../src/identities.ts';

const mei = { id: 'c_mei', type: 'L4.CAST', label: 'Mei' };
const lin = { id: 'c_lin', type: 'CHARACTER', label: 'Lin' };
const cafe = { id: 'l_cafe', type: 'L4.LOCATION', label: 'Cafe' };
const identity = names => ({ names, areas: [], disguises: [] });
const name = (id, label) => ({ id, label, timepoints: [] });

test('isCast matches cast and character types, with or without a level prefix', () => {
  for (const t of ['CAST', 'L4.CAST', 'character', 'L4.Character']) assert.equal(isCast(t), true, t);
  for (const t of ['L4.LOCATION', 'PROP', 'castle', 'TIME_POINT']) assert.equal(isCast(t), false, t);
});

test('only a character merges, only into another character, never into itself', () => {
  assert.equal(canMerge(mei, lin), true);
  assert.equal(canMerge(mei, cafe), false);
  assert.equal(canMerge(cafe, mei), false);
  assert.equal(canMerge(mei, { ...mei }), false);
});

test('otherNames lists every member except the one shown, once each, and nothing for a lone name', () => {
  assert.deepEqual(otherNames(null, 'c_lin'), []);
  assert.deepEqual(otherNames(identity([name('c_lin', 'Lin')]), 'c_lin'), []);
  const group = identity([name('c_lin', 'Lin'), name('c_mei', 'Mei'), name('c_mei', 'Mei'), name('c_ghost', 'The Ghost')]);
  assert.deepEqual(otherNames(group, 'c_lin').map(n => n.label), ['Mei', 'The Ghost']);
  // The shown node need not be first: it is still left out.
  assert.deepEqual(otherNames(group, 'c_mei').map(n => n.id), ['c_lin', 'c_ghost']);
});

test('the merge confirm names both characters, escapes them, and disables both buttons while busy', () => {
  const idle = mergeConfirmHtml({ label: 'Mei <3' }, lin, false, '');
  assert.match(idle, /Merge <strong>Mei &lt;3<\/strong> into <strong>Lin<\/strong>\? They become one person\./);
  // Real buttons in the panel: the panel's own button classes, never the navigator's stripped plain buttons.
  assert.match(idle, /data-merge-act="confirm" class="mwp-btn is-primary">Merge</);
  assert.match(idle, /data-merge-act="cancel" class="mwp-btn">Cancel</);
  assert.match(idle, /data-merge-act="confirm" class="[^"]*">Merge</);
  assert.match(idle, /data-merge-act="cancel" class=/);
  assert.doesNotMatch(idle, /" disabled |role="alert"/);
  const busy = mergeConfirmHtml(mei, lin, true, '');
  assert.equal(busy.match(/" disabled /g)?.length, 2);
  assert.match(busy, />Merging…</);
  assert.match(mergeConfirmHtml(mei, lin, false, 'Not allowed & sorry'), /role="alert"[^>]*>Not allowed &amp; sorry</);
});

test('the identities list shows each name with an Unlink keyed by member id, busy and errors included', () => {
  assert.equal(identitiesHtml([], true, null, ''), '');
  const names = [name('c_mei', 'Mei'), name('c_"x', 'Dr. "X"')];
  const html = identitiesHtml(names, true, null, '');
  assert.match(html, /Identities<span class="mwp-n">2<\/span>/);
  assert.match(html, /aria-label="Unlink Mei" class="mwp-btn">Unlink</);
  assert.match(html, /data-unmerge-act="c_mei" aria-label="Unlink Mei"/);
  assert.match(html, /data-unmerge-act="c_&quot;x" aria-label="Unlink Dr\. &quot;X&quot;"/);
  assert.doesNotMatch(html, /" disabled /);
  const busy = identitiesHtml(names, true, 'c_mei', 'Could not unlink Mei.');
  assert.equal(busy.match(/" disabled /g)?.length, 2);
  assert.equal(busy.match(/Unlinking…/g)?.length, 1);
  assert.match(busy, /role="alert"[^>]*>Could not unlink Mei\.</);
  // Without onUnmerge the names still show, with no Unlink.
  const readOnly = identitiesHtml(names, false, null, '');
  assert.match(readOnly, />Mei</);
  assert.doesNotMatch(readOnly, /data-unmerge-act/);
});
