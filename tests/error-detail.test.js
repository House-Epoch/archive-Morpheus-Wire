import test from 'node:test';
import assert from 'node:assert/strict';
import { errorDetail } from '../src/core/app.js';
import { detailsOf } from '../src/core/surfaces.js';

const refusal = (message, details, extra = {}) => Object.assign(new Error(message), { details, ...extra });

test('review refusals keep their details and carry the plain sentence as the message', () => {
  const d = errorDetail(refusal('not_keepable', { item: 'job_c', checks: 'failed' }));
  assert.deepEqual(d.details, { item: 'job_c', checks: 'failed' });
  assert.equal(d.code, 'not_keepable');
  assert.equal(d.message, 'job_c did not pass its checks (failed), so it can only be redone.');
  const m = errorDetail(refusal('review_incomplete', { missing: ['job_a', 'job_b'] }));
  assert.deepEqual(m.details, { missing: ['job_a', 'job_b'] });
  assert.equal(m.message, 'Every row needs keep or redo. Missing: job_a, job_b.');
});

test('input refusals pass node, role and input', () => {
  const d = errorDetail(refusal('input_node_not_linked', { node: 'character_ada', role: 'reference', input: 'media_x' }));
  assert.deepEqual(d.details, { node: 'character_ada', role: 'reference', input: 'media_x' });
});

test('input refusals name the fix an agent can act on', () => {
  assert.match(errorDetail(refusal('input_node_not_linked', { node: 'character_ada', role: 'reference', input: 'media_x' })).message, /link_node_media/);
  assert.match(errorDetail(refusal('input_node_not_linked', { node: 'character_ada', role: 'reference', input: 'media_x' })).message, /character_ada/);
  assert.match(errorDetail(refusal('input_node_required', { role: 'image_references', input: 'media_x' })).message, /name the node/);
});

test('a code with no written sentence shows the code; problems still win', () => {
  assert.equal(errorDetail(refusal('some_unwritten_code', { node: 'n' })).message, 'Operation failed; retry or reconnect.');
  const p = errorDetail(Object.assign(new Error('story_atom_rejected'), { problems: ['bad'] }));
  assert.equal(p.message, 'story_atom_rejected: bad');
});

test('details are plain, bounded and carry no raw provider text', () => {
  class Odd { constructor() { this.x = 1; } }
  assert.equal(detailsOf(refusal('x', new Odd())), undefined);
  assert.equal(detailsOf(refusal('x', [1, 2])), undefined);
  assert.equal(detailsOf(refusal('x', {})), undefined);
  const d = detailsOf(refusal('x', { item: 'a\u0000b' + 'z'.repeat(500), provider_error: 'upstream said no', raw: 'x', body: 'y', token: 't', 'Bad-Key': 1, fn: () => 1, n: 3, ok: true,
    list: Array.from({ length: 50 }, (_, i) => i), deep: { a: { b: { c: 1 } } } }));
  assert.equal(d.item.length, 200);
  assert.ok(!d.item.includes('\u0000'));
  for (const k of ['provider_error', 'raw', 'body', 'token', 'Bad-Key', 'fn']) assert.ok(!(k in d), k);
  assert.equal(d.list.length, 20);
  assert.deepEqual(d.deep, { a: {} }, 'three levels at most');
  assert.equal(detailsOf(refusal('x', Object.fromEntries(Array.from({ length: 20 }, (_, i) => ['k' + i, 'v'.repeat(200)])))), undefined, 'over the size cap');
});
