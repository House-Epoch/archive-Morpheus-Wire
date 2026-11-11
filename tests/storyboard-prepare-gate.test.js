import test from 'node:test';
import assert from 'node:assert/strict';
import { prepareProviderJob } from '../src/core/execution/jobs.js';
import { safeError } from '../src/core/app.js';
import { STORYBOARD_GATED_ROUTES, assertStoryboardApproved } from '../src/core/execution/review.js';
import { ROUTES } from '../src/core/execution/routes.js';

// The storyboard gate runs first in prepare: a clip for a board the person has not approved is refused before anything is
// stored, submitted or priced. A context with only the wave read is enough: nothing past the gate is reached for a refusal.

const PROJECT = 'project_' + 'p'.repeat(24), WS = 'workspace_' + 'w'.repeat(24), BOARD = 'time_block_' + 'b'.repeat(24);
const clipRequest = { project_id: PROJECT, workspace_id: WS, route: 'clip', node: BOARD, provider: 'higgsfield', tool: 'generate_video', prompt: 'A scene.' };

function ctxWith(approved) {
  const reads = [];
  const repo = { wave: async (owner, action, p) => { reads.push([action, p]); return { approved }; } };
  return { ctx: { owner: 'user_nik', repo, storyAtom: {} }, reads };
}

test('a clip for a board that is not approved is advised by storyboard_not_approved, and refused when strict; that board approval is read', async () => {
  const { ctx, reads } = ctxWith(false);
  const warnings = await assertStoryboardApproved(ctx, clipRequest);
  assert.deepEqual(warnings.map(w => [w.code, w.board, w.route]), [['storyboard_not_approved', BOARD, 'clip']]);
  await assert.rejects(assertStoryboardApproved(ctx, clipRequest, { strict: true }), err => err.message === 'storyboard_not_approved' && err.status === 409);
  assert.deepEqual(reads[0], ['storyboard_read', { project_id: PROJECT, workspace_id: WS, board: BOARD }], 'the approval of that board is read');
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

test('an approved board feeds only its own clip: a board input must be linked under the approved node as its board', async () => {
  const OTHER = 'time_block_' + 'o'.repeat(24);
  const media = { media_board: { metadata: { kind: 'morpheus.director_board/v1' } }, media_clean: { metadata: {} } };
  const links = { [BOARD]: [{ media_id: 'media_board', role: 'board', slot: 'director_board' }], [OTHER]: [] };
  const ctx = { owner: 'user_nik', repo: {
    wave: async () => ({ approved: true }),
    media: async (owner, kind, p) => (kind === 'media_capability' ? media[p.media_id] : { links: links[p.node] ?? [] }),
  } };
  const clip = (over = {}) => ({ ...clipRequest, ...over });
  const refusal = (over, reason) => assert.rejects(assertStoryboardApproved(ctx, clip(over)), err => err.message === 'storyboard_not_approved' && err.details.reason === reason, reason);
  await assertStoryboardApproved(ctx, clip({ inputs: [{ role: 'image_references', media_id: 'media_clean' }] }));
  await assertStoryboardApproved(ctx, clip({ inputs: [{ role: 'image_references', media_id: 'media_board' }] }));
  await refusal({ node: OTHER, inputs: [{ role: 'image_references', media_id: 'media_board' }] }, 'board_input_not_of_board');
  await refusal({ association: { workspace_id: 'workspace_other' } }, 'workspace_mismatch');
});

// Every clip-making route is gated: a route whose provider tool makes a video (generate_video) must be in the gate's set.
// clip_extend is the sibling that makes a new clip from a clip's tail; it is refused without an approved board too.
test('every route that makes a video is gated (clip, clip_extend and music_video_clip, pinned against the route table)', async () => {
  const videoRoutes = Object.entries(ROUTES).filter(([, r]) => r.tool === 'generate_video').map(([name]) => name).sort();
  assert.deepEqual(videoRoutes, ['clip', 'clip_extend', 'music_video_clip']);
  for (const name of videoRoutes) assert.ok(STORYBOARD_GATED_ROUTES.has(name), name);
  const { ctx, reads } = ctxWith(false);
  // The automatic extension is strict: it is refused, not advised, while its board is not approved.
  await assert.rejects(assertStoryboardApproved(ctx, { ...clipRequest, route: 'clip_extend' }, { strict: true }), err => err.message === 'storyboard_not_approved' && err.details.reason === 'not_approved');
  assert.deepEqual(reads[0], ['storyboard_read', { project_id: PROJECT, workspace_id: WS, board: BOARD }], 'the extension reads the same board approval as the clip');
});

test('a missing approval refuses every gated route, including when the read returns nothing', async () => {
  for (const route of STORYBOARD_GATED_ROUTES) {
    const ctx = { owner: 'user_nik', repo: { wave: async () => undefined } };
    await assert.rejects(assertStoryboardApproved(ctx, { project_id: PROJECT, workspace_id: WS, route, node: BOARD }, { strict: true }), err => err.message === 'storyboard_not_approved' && err.details.reason === 'not_approved', route);
  }
});

// An approval is stored under (workspace_id, board). Both the approval and the gate's read use that pair.
test('an approval in workspace A does not unlock workspace B, nor another board of workspace A', async () => {
  const WS_A = 'workspace_' + 'a'.repeat(24), WS_B = 'workspace_' + 'b'.repeat(24), OTHER_BOARD = 'time_block_' + 'o'.repeat(24);
  const approvals = new Set([`${WS_A}|${BOARD}`]);
  const ctx = { owner: 'user_nik', repo: { wave: async (owner, action, p) => {
    assert.equal(action, 'storyboard_read');
    return { approved: approvals.has(`${p.workspace_id}|${p.board}`) };
  } } };
  const clip = { project_id: PROJECT, route: 'clip', node: BOARD };
  await assertStoryboardApproved(ctx, { ...clip, workspace_id: WS_A });
  await assert.rejects(assertStoryboardApproved(ctx, { ...clip, workspace_id: WS_B }, { strict: true }), err => err.message === 'storyboard_not_approved' && err.details.reason === 'not_approved');
  await assert.rejects(assertStoryboardApproved(ctx, { ...clip, workspace_id: WS_A, node: OTHER_BOARD }, { strict: true }), err => err.message === 'storyboard_not_approved' && err.details.reason === 'not_approved');
  // A clip from workspace B that names workspace A's approved board in its association is refused before the read.
  await assert.rejects(assertStoryboardApproved(ctx, { ...clip, workspace_id: WS_B, association: { workspace_id: WS_A, node: BOARD } }), err => err.details.reason === 'workspace_mismatch');
  // The association's node is where the clip is linked: it must be the board that was approved.
  await assert.rejects(assertStoryboardApproved(ctx, { ...clip, workspace_id: WS_A, association: { node: OTHER_BOARD } }), err => err.message === 'storyboard_not_approved' && err.details.reason === 'board_mismatch');
  await assertStoryboardApproved(ctx, { ...clip, workspace_id: WS_A, association: { workspace_id: WS_A, node: BOARD } });
});
