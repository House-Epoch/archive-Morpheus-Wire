import test from 'node:test';
import assert from 'node:assert/strict';
import { prepareProviderJob } from '../src/core/execution/jobs.js';
import { safeError } from '../src/core/app.js';

// The storyboard gate runs first in prepare: a clip for a board the person has not approved is refused before anything is
// stored, submitted or priced. A context with only the wave read is enough: nothing past the gate is reached for a refusal.

const PROJECT = 'project_' + 'p'.repeat(24), WS = 'workspace_' + 'w'.repeat(24), BOARD = 'time_block_' + 'b'.repeat(24);
const clipRequest = { project_id: PROJECT, workspace_id: WS, route: 'clip', node: BOARD, provider: 'higgsfield', tool: 'generate_video', prompt: 'A scene.' };

function ctxWith(approved) {
  const reads = [];
  const repo = { wave: async (owner, action, p) => { reads.push([action, p]); return { approved }; } };
  return { ctx: { owner: 'user_nik', repo, storyAtom: {} }, reads };
}

test('a clip for a board that is not approved is refused with storyboard_not_approved before anything else', async () => {
  const { ctx, reads } = ctxWith(false);
  await assert.rejects(prepareProviderJob(ctx, clipRequest), err => err.message === 'storyboard_not_approved' && err.status === 409);
  assert.deepEqual(reads, [['storyboard_read', { project_id: PROJECT, workspace_id: WS, board: BOARD }]], 'the approval of that board is read');
});

test('a clip without a workspace or board is refused too (fails closed)', async () => {
  const { ctx } = ctxWith(true);
  await assert.rejects(prepareProviderJob(ctx, { ...clipRequest, workspace_id: undefined }), err => err.message === 'storyboard_not_approved');
  await assert.rejects(prepareProviderJob(ctx, { ...clipRequest, node: undefined }), err => err.message === 'storyboard_not_approved');
});

test('an approved board passes the gate; the refusal is not raised again', async () => {
  const { ctx } = ctxWith(true);
  await assert.rejects(prepareProviderJob(ctx, clipRequest), err => err.message !== 'storyboard_not_approved');
});

test('a route that is not gated never reads the storyboard approval', async () => {
  const { ctx, reads } = ctxWith(false);
  await assert.rejects(prepareProviderJob(ctx, { ...clipRequest, route: 'cast_turnaround', node: BOARD }), err => err.message !== 'storyboard_not_approved');
  assert.equal(reads.length, 0);
});

test('the refusal reaches the person by its reason, not as a generic failure', () => {
  for (const code of ['storyboard_not_approved', 'style_not_confirmed', 'review_incomplete', 'not_keepable']) {
    assert.equal(safeError(Object.assign(new Error(code), { status: 409 })), code, code);
  }
});
