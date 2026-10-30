import test from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import { media, users, PROJECT } from './helpers.js';
import { mcpService, stack } from './stack.js';
import { fakeStoryAtom } from './fake-story-atom.js';
import { bytesOf, dissectAfterIngest } from '../src/core/compose/service.js';
import { isBoardLink, isInternalMedia } from '../src/core/board-policy.js';
import { priceSlot } from '../src/core/execution/waves.js';
import { linkMedia } from '../src/core/execution/links.js';

// Round 2 (Nik): the composed director board is INTERNAL ONLY. No user-facing call returns a board URL, preview or delivery;
// the storyboard FRAMES stay visible; the video pipeline still reads the board in code.
const WS = 'workspace_trailer';
const BOARD_NODE = 'board_0001';
const solid = (width, height, color) => sharp({ create: { width, height, channels: 3, background: color } }).png().toBuffer();
const dims = async b => { const m = await sharp(b).metadata(); return [m.width, m.height]; };
const ok = r => { assert.equal(r.isError, undefined, r.content?.[0]?.text); return r._meta['mw/payload']; };
const refusal = (r, code) => { assert.equal(r.isError, true, 'expected a refusal'); assert.match(r.content[0].text, new RegExp(code)); };

async function wired(t) {
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const s = await stack({ service: { ...mcpService, ui: '<!doctype html><title>media</title>' }, env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token } }); t.after(s.close);
  sa.state.tokens.set(s.token, { user_id: users[0] });
  const handed = [];
  const ctx = { repo: s.repo, owner: users[0], storyAtom: { raiseFlag: async () => ({ delivered: true }),
    linkMedia: async (_owner, link) => { handed.push(link); return { delivered: true, held: false }; } } };
  let n = 0;
  const put = async (bytes, mime_type = 'image/png', filename = 'image.png') => {
    const m = await media(s.db, 'reserve_media_upload', { project_id: PROJECT, filename, mime_type, size: bytes.length, idempotency_key: 'put-' + (++n) + '-' + Date.now() });
    await s.repo.store(m.object_path, bytes, mime_type);
    await media(s.db, 'finalize_media_upload', { project_id: PROJECT, media_id: m.media_id, idempotency_key: 'fin-' + n + '-' + Date.now() });
    return m.media_id;
  };
  const call = (name, args) => s.call(name, args, { client: 'chatgpt' });
  return { s, ctx, put, call, handed };
}

// One stored storyboard grid cut into six frames: the frames link to their time points, the board is composed internally.
async function storedBoard(t) {
  const h = await wired(t);
  const grid = await h.put(await solid(3024, 1296, '#345'));
  const front = await h.put(await solid(648, 1152, '#0a0')), topdown = await h.put(await solid(2048, 1152, '#ccc'));
  const tps = [1, 2, 3, 4, 5, 6].map(n => ({ time_point: 'time_point_000' + n, verbatim: 'Source ' + n, dialogue: [{ speaker: 'Julie', line: 'Line ' + n }] }));
  const job = { job_id: 'job_' + 'b'.repeat(32), project_id: PROJECT, workspace_id: WS, spec: { route: 'storyboard', association: { node: BOARD_NODE, role: 'board', workspace_id: WS },
    dissect: { kind: 'storyboard', board: { time_points: tps, cast: [{ node: 'character_julie', front }], location_topdown: topdown } } } };
  const bytes = async id => h.s.repo.download((await h.s.repo.media(users[0], 'media_capability', { project_id: PROJECT, media_id: id })).object_path);
  const out = await dissectAfterIngest(h.ctx, job, { media_id: grid, bytes: await bytes(grid), mime: 'image/png' });
  return { ...h, out, tps, boardId: out.director_board.media_id };
}

test('the composed board is never listed: list_node_media, list_media and the portal leave it out', async t => {
  const { s, call, boardId, out, tps, handed } = await storedBoard(t);
  // The board is linked (internal ledger), so the node has a board link that the person-facing list must not show.
  assert.equal((await media(s.db, 'node_links', { project_id: PROJECT, node: BOARD_NODE })).links.length, 1);
  const onBoard = ok(await call('list_node_media', { project_id: PROJECT, node: BOARD_NODE }));
  assert.deepEqual(onBoard.links, []);
  assert.deepEqual(onBoard.media, []);
  const raw = JSON.stringify(await call('list_node_media', { project_id: PROJECT, node: BOARD_NODE }));
  assert.ok(!raw.includes(boardId), 'no board id, URL or preview on the board node');
  const listed = ok(await call('list_media', { project_id: PROJECT }));
  assert.ok(!listed.media.some(m => m.media_id === boardId), 'the board is not in the project media');
  assert.ok(!JSON.stringify(await call('list_media', { project_id: PROJECT })).includes(boardId));
  const portal = await s.repo.portal(users[0], PROJECT);
  assert.ok(!portal.links.some(isBoardLink), 'the portal snapshot drops board links');
  assert.ok(!(boardId in portal.previews));
  assert.equal(out.media.length, 6);
});

test('asked for directly, the board is refused with board_internal: list, delivery, preview and link', async t => {
  const { call, boardId, tps } = await storedBoard(t);
  refusal(await call('list_node_media', { project_id: PROJECT, node: BOARD_NODE, role: 'board' }), 'board_internal');
  refusal(await call('get_media_delivery', { project_id: PROJECT, media_id: boardId }), 'board_internal');
  refusal(await call('refresh_media_preview', { project_id: PROJECT, media_id: boardId }), 'board_internal');
  refusal(await call('refresh_media_preview', { project_id: PROJECT, media_ids: [boardId] }), 'board_internal');
  refusal(await call('link_node_media', { project_id: PROJECT, idempotency_key: 'link-board-0001', node: BOARD_NODE, media_id: boardId, role: 'board' }), 'board_internal');
  refusal(await call('run_link_media', { project_id: PROJECT, idempotency_key: 'batch-board-0001', links: [{ node: BOARD_NODE, media_id: boardId, role: 'board' }] }), 'board_internal');
  // No other role carries the board either: the media itself is internal.
  refusal(await call('link_node_media', { project_id: PROJECT, idempotency_key: 'link-board-0002', node: BOARD_NODE, media_id: boardId, role: 'reference' }), 'board_internal');
  refusal(await call('run_link_media', { project_id: PROJECT, idempotency_key: 'batch-board-0002', links: [{ node: BOARD_NODE, media_id: boardId, role: 'reference' }] }), 'board_internal');
});

test('the storyboard frames stay visible: listed on their time points, previewed and deliverable', async t => {
  const { call, out, tps, boardId } = await storedBoard(t);
  const frame = out.media[0].media_id;
  const onPoint = ok(await call('list_node_media', { project_id: PROJECT, node: tps[0].time_point }));
  assert.ok(onPoint.links.some(l => l.role === 'frame' && l.media_id === frame));
  assert.ok(onPoint.media.some(m => m.media_id === frame));
  const delivered = ok(await call('get_media_delivery', { project_id: PROJECT, media_id: frame }));
  assert.equal(delivered.media_id, frame);
  assert.match(delivered.url, /^https?:\/\//);
  assert.ok(!JSON.stringify(ok(await call('list_media', { project_id: PROJECT }))).includes(boardId));
});

test('compose_director_board returns ids only, and the video still reads the board internally', async t => {
  const { ctx, call, out, tps, boardId, s } = await storedBoard(t);
  const frames = out.media.map((m, i) => ({ time_point: tps[i].time_point, verbatim: 'Source ' + (i + 1), media_id: m.media_id }));
  const raw = await call('compose_director_board', { project_id: PROJECT, workspace_id: WS, node: BOARD_NODE, frames });
  const payload = ok(raw);
  assert.equal(payload.node, BOARD_NODE);
  assert.ok(payload.media_id, 'the internal id is returned');
  const text = JSON.stringify(raw);
  for (const word of ['"url"', 'signedUrl', 'previews', 'http://', 'https://', 'preview']) assert.ok(!text.includes(word), 'no ' + word + ' in the compose output');
  // The internal read (video input, tagged = false) still finds the board at full size.
  assert.deepEqual(await dims(await bytesOf(ctx, PROJECT, payload.media_id, { tagged: false })), [5040, 2160]);
  const meta = (await s.db.query('select metadata from public.mwcp_media where media_id=$1', [payload.media_id])).rows[0].metadata;
  assert.equal(meta.internal, true);
  assert.equal(isInternalMedia({ metadata: meta }), true);
  refusal(await call('get_media_delivery', { project_id: PROJECT, media_id: payload.media_id }), 'board_internal');
  assert.notEqual(payload.media_id, boardId, 'a fresh recomposition is a new internal file');
});

test('a location top-down linked as a reference still composes the board: it is read clean, with no node to tag under', async t => {
  const h = await wired(t);
  const grid = await h.put(await solid(3024, 1296, '#345'));
  const front = await h.put(await solid(648, 1152, '#0a0')), topdown = await h.put(await solid(2048, 1152, '#ccc'));
  await linkMedia(h.ctx, PROJECT, { media_id: topdown, node: 'location_0001', role: 'reference', slot: 'location_topdown' }, { idempotency_key: 'loc-topdown-1' });
  const tps = [1, 2, 3, 4, 5, 6].map(n => ({ time_point: 'time_point_000' + n, verbatim: 'Source ' + n, dialogue: [] }));
  const job = { job_id: 'job_' + 'c'.repeat(32), project_id: PROJECT, workspace_id: WS, spec: { route: 'storyboard', association: { node: BOARD_NODE, role: 'board', workspace_id: WS },
    dissect: { kind: 'storyboard', board: { time_points: tps, cast: [{ node: 'character_julie', front }], location_topdown: topdown } } } };
  const out = await dissectAfterIngest(h.ctx, job, { media_id: grid, bytes: await solid(3024, 1296, '#345'), mime: 'image/png' });
  const board = await bytesOf(h.ctx, PROJECT, out.director_board.media_id, { tagged: false });
  assert.deepEqual(await dims(board), [5040, 2160]);
});

test('Story Atom is never handed the board, but it is handed the frames', async t => {
  const { handed, out } = await storedBoard(t);
  assert.ok(handed.some(l => l.role === 'frame' && l.media_id === out.media[0].media_id));
  assert.ok(!handed.some(isBoardLink), 'no board link goes to Story Atom');
});

// fC: a frame whose checks failed keeps its problems on its link (and in its details), so the review can show them.
test('a storyboard frame that fails its checks keeps its problems on its frame link; a blank grid gives blank frames', async t => {
  const { s, out, tps } = await storedBoard(t);
  assert.deepEqual(out.media.map(m => m.time_point), tps.map(tp => tp.time_point));
  for (const tp of tps) {
    const frame = (await media(s.db, 'node_links', { project_id: PROJECT, node: tp.time_point, role: 'frame' })).links[0];
    assert.deepEqual(frame.association_meta.problems, ['blank'], tp.time_point);
  }
});

test('a storyboard is priced as its frames: count and price per frame, never as a board', () => {
  const six = ['time_point_0001', 'time_point_0002', 'time_point_0003', 'time_point_0004', 'time_point_0005', 'time_point_0006'];
  const item = priceSlot(WS, { node: BOARD_NODE, slot: 'storyboard', kind: 'board', time_points: six });
  assert.equal(item.frames, 6);
  assert.equal(item.credits_per_frame, round2(item.credits / 6));
  assert.equal(item.credits, 1.5, 'one 21:9 generation per board');
  assert.match(item.label, / · storyboard/, 'the label names a storyboard');
  const unknown = priceSlot(WS, { node: BOARD_NODE, slot: 'storyboard', kind: 'board' });
  assert.equal(unknown.frames, undefined, 'no frame count is invented when the board does not say');
  assert.equal(priceSlot(WS, { node: BOARD_NODE, slot: 'clip', time_points: six.slice(0, 3) }).frames, undefined, 'clips keep their seconds, not frames');
});

test('board links and working kinds are caught by role, slot or kind; frames are not', () => {
  assert.equal(isBoardLink({ role: 'board', slot: 'director_board' }), true);
  assert.equal(isBoardLink({ role: 'frame', slot: 'storyboard_frame' }), false);
  assert.equal(isInternalMedia({ metadata: { kind: 'morpheus.frame/v1' } }), false);
  assert.equal(isInternalMedia({ metadata: { kind: 'morpheus.cast_sheet/v1', internal: true } }), true);
});

const round2 = n => Math.round(n * 100) / 100;
