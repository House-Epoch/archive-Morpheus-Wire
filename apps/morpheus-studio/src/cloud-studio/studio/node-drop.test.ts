import test from 'node:test';
import assert from 'node:assert/strict';
import { dropFailure, dropTargetOf, mergeFailure, nodeAt, pickPicture, renameFailure, unmergeFailure } from './node-drop.ts';

test('mergeFailure / unmergeFailure: plain words for each refusal the merge routes give', () => {
  const err = (message: string, detail?: string) => Object.assign(Error(message), detail ? { detail } : {});
  assert.equal(mergeFailure('Madi', 'Madame', err('story_building')), 'The story is still being built. Try this once the build finishes.');
  assert.equal(mergeFailure('Madi', 'Madame', err('merge_refused', 'Madame already comes from Madi, so Madi can’t also come from Madame.')), 'Madame already comes from Madi, so Madi can’t also come from Madame.');
  assert.equal(mergeFailure('Madi', 'Madame', err('same_node')), 'Madi is already that person.');
  assert.equal(mergeFailure('Madi', 'Madame', err('node_not_found')), 'Madi or Madame isn’t in the story any more.');
  assert.equal(mergeFailure('Madi', 'Madame', err('fetch failed')), 'Madi and Madame couldn’t be marked as one person. Try again in a moment.');
  assert.equal(unmergeFailure('Madi', err('story_building')), 'The story is still being built. Try this once the build finishes.');
  assert.equal(unmergeFailure('Madi', err('unmerge_refused', 'Madi is still one person with the others.')), 'Madi is still one person with the others.');
  assert.equal(unmergeFailure('Madi', err('node_not_found')), 'Madi isn’t in the story any more.');
  assert.equal(unmergeFailure('Madi', err('fetch failed')), 'Madi couldn’t be unlinked. Try again in a moment.');
});

test('renameFailure: plain words for each refusal the rename route gives', () => {
  const err = (message: string, detail?: string) => Object.assign(Error(message), detail ? { detail } : {});
  assert.equal(renameFailure('Mei', err('story_building')), 'The story is still being built. Rename it once the build finishes.');
  assert.equal(renameFailure('Mei', err('rename_refused', 'The name did not change: the story changed while I was working.')), 'The name did not change: the story changed while I was working.');
  assert.equal(renameFailure('Mei', err('invalid_name')), 'Give it a name of up to 120 characters.');
  assert.equal(renameFailure('Mei', err('node_not_found')), 'Mei isn’t in the story any more.');
  assert.equal(renameFailure('Mei', err('fetch failed')), 'Mei couldn’t be renamed. Try again in a moment.');
});

test('dropTargetOf: characters, places and props take a picture; other nodes do not', () => {
  assert.deepEqual(dropTargetOf({ id: 'character_mei', type: 'L4.CAST', label: 'Mei' }), { id: 'character_mei', name: 'Mei', kind: 'cast' });
  assert.deepEqual(dropTargetOf({ id: 'location_bakery', type: 'L4.LOCATION', label: 'The Bakery' }), { id: 'location_bakery', name: 'The Bakery', kind: 'location' });
  assert.deepEqual(dropTargetOf({ id: 'prop_locket', type: 'L4.PROP', label: 'Silver Locket' }), { id: 'prop_locket', name: 'Silver Locket', kind: 'prop' });
  for (const type of ['TIME_POINT', 'L6.DIALOGUE', 'L6.WARDROBE', 'L6.MEDIA_STYLE', 'L5.BEAT']) assert.equal(dropTargetOf({ id: 'x', type, label: 'x' }), null, type);
  assert.equal(dropTargetOf(null), null);
});

test('nodeAt: the navigator\'s own hit-test at the screen point', () => {
  const mei = { id: 'character_mei', type: 'L4.CAST', label: 'Mei' };
  const nav = { toWorld: (e: { clientX: number; clientY: number }) => ({ x: e.clientX - 10, y: e.clientY - 20 }), hit: (p: { x: number; y: number }) => (p.x === 90 && p.y === 80 ? mei : null) };
  assert.equal(nodeAt(nav, 100, 100), mei);
  assert.equal(nodeAt(nav, 0, 0), null);
  // A navigator build without the hit-test drops nothing rather than throwing.
  assert.equal(nodeAt({}, 100, 100), null);
});

test('pickPicture: the first PNG, JPEG or WebP; a GIF, a document or an oversized file is explained', () => {
  const file = (name: string, type: string, size = 10) => ({ name, type, size }) as File;
  const png = file('a.png', 'image/png');
  assert.deepEqual(pickPicture([file('notes.pdf', 'application/pdf'), png]), { file: png });
  assert.match((pickPicture([file('a.gif', 'image/gif')]) as { error: string }).error, /PNG, JPEG or WebP/);
  assert.match((pickPicture([file('notes.pdf', 'application/pdf')]) as { error: string }).error, /Drop a picture/);
  assert.match((pickPicture([file('big.jpg', 'image/jpeg', 26 * 1024 * 1024)]) as { error: string }).error, /too large/);
});

test('dropFailure: a refusal shows its own words; other codes read plainly', () => {
  const refusal = Object.assign(new Error('picture_refused'), { detail: 'That picture cannot be Lily\'s reference: Lily is under eighteen.' });
  assert.equal(dropFailure('Lily', refusal), refusal.detail);
  assert.match(dropFailure('The Bakery', new Error('picture_link_failed')), /couldn’t be saved on The Bakery/);
  assert.match(dropFailure('Scene 3', new Error('node_kind')), /character, place or prop/);
});
