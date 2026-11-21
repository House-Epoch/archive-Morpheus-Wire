import test from 'node:test';
import assert from 'node:assert/strict';
import { applyOrder } from './comic.mjs';

const pages = ['a', 'b', 'c', 'd'].map(media_id => ({ media_id }));
const ids = list => list.map(p => p.media_id);

test('applyOrder: full order', () => assert.deepEqual(ids(applyOrder(pages, ['d', 'c', 'b', 'a'])), ['d', 'c', 'b', 'a']));
test('applyOrder: partial order keeps the rest in original order', () => assert.deepEqual(ids(applyOrder(pages, ['c', 'a'])), ['c', 'a', 'b', 'd']));
test('applyOrder: unknown ids are ignored', () => assert.deepEqual(ids(applyOrder(pages, ['zzz', 'b'])), ['b', 'a', 'c', 'd']));
test('applyOrder: empty or missing order is the original order, input untouched', () => {
  assert.deepEqual(ids(applyOrder(pages, [])), ['a', 'b', 'c', 'd']);
  assert.deepEqual(ids(applyOrder(pages, null)), ['a', 'b', 'c', 'd']);
  assert.deepEqual(ids(pages), ['a', 'b', 'c', 'd']);
});
