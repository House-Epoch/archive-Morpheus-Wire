import test from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import { media, users, PROJECT } from './helpers.js';
import { mcpService, stack } from './stack.js';
import { fakeStoryAtom } from './fake-story-atom.js';
import { bytesOf, dissectAfterIngest } from '../src/core/compose/service.js';
import { isBoardLink, isBoardMedia } from '../src/core/board-policy.js';
import { boardFrameEntries, priceSlot } from '../src/core/execution/waves.js';
import { linkMedia } from '../src/core/execution/links.js';
import { MEDIA_LINK_TTL_SECONDS } from '../src/core/chat-preview.js';

// Owner directive (generic for all projects): ALL media is visible, the composed director board and its working sheets included.
// Listed, previewed, delivered and linkable like any other media (no board_internal); the video pipeline still reads the board in code.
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

// One stored storyboard grid cut into four frames: the frames link to their time points, the board is composed internally.
async function storedBoard(t) {
  const h = await wired(t);
  const grid = await h.put(await solid(2016, 1134, '#345'));
  const front = await h.put(await solid(648, 1152, '#0a0')), topdown = await h.put(await solid(2048, 1152, '#ccc'));
  const tps = [1, 2, 3, 4].map(n => ({ time_point: 'time_point_000' + n, verbatim: 'Source ' + n, dialogue: [{ speaker: 'Julie', line: 'Line ' + n }] }));
  const job = { job_id: 'job_' + 'b'.repeat(32), project_id: PROJECT, workspace_id: WS, spec: { route: 'storyboard', association: { node: BOARD_NODE, role: 'board', workspace_id: WS },
    dissect: { kind: 'storyboard', board: { time_points: tps, cast: [{ node: 'character_julie', front }], location_topdown: topdown } } } };
  const bytes = async id => h.s.repo.download((await h.s.repo.media(users[0], 'media_capability', { project_id: PROJECT, media_id: id })).object_path);
  const out = await dissectAfterIngest(h.ctx, job, { media_id: grid, bytes: await bytes(grid), mime: 'image/png' });
  return { ...h, out, tps, boardId: out.director_board.media_id };
}

test('the composed board is listed: list_node_media, list_media and the portal return it', async t => {
  const { s, call, boardId, out } = await storedBoard(t);
  assert.equal((await media(s.db, 'node_links', { project_id: PROJECT, node: BOARD_NODE })).links.length, 1);
  const onBoard = ok(await call('list_node_media', { project_id: PROJECT, node: BOARD_NODE }));
  assert.equal(onBoard.links.length, 1);
  assert.ok(onBoard.media.some(m => m.media_id === boardId), 'the board is on its node');
  const listed = ok(await call('list_media', { project_id: PROJECT }));
  assert.ok(listed.media.some(m => m.media_id === boardId), 'the board is in the project media');
  const portal = await s.repo.portal(users[0], PROJECT);
  assert.ok(portal.links.some(isBoardLink), 'the portal snapshot keeps board links');
  assert.ok(portal.media.some(m => m.media_id === boardId));
  assert.equal(out.media.length, 4);
});

test('asked for directly, the board is delivered, previewed and linkable (no board_internal)', async t => {
  const { call, boardId, s } = await storedBoard(t);
  const onNode = ok(await call('list_node_media', { project_id: PROJECT, node: BOARD_NODE, role: 'board' }));
  assert.ok(onNode.links.some(l => l.media_id === boardId));
  const delivered = ok(await call('get_media_delivery', { project_id: PROJECT, media_id: boardId }));
  assert.equal(delivered.media_id, boardId);
  assert.match(delivered.url, /^https?:\/\//);
  assert.equal(delivered.expires_in, MEDIA_LINK_TTL_SECONDS);
  ok(await call('refresh_media_preview', { project_id: PROJECT, media_id: boardId }));
  ok(await call('refresh_media_preview', { project_id: PROJECT, media_ids: [boardId] }));
  const link = await call('link_node_media', { project_id: PROJECT, idempotency_key: 'link-board-0001', node: BOARD_NODE, media_id: boardId, role: 'reference' });
  assert.doesNotMatch(JSON.stringify(link), /board_internal/);
  void s;
});

test('a board result carries an inline WebP preview from the cached derivative', async t => {
  const { call, boardId } = await storedBoard(t);
  const r = await call('get_media_delivery', { project_id: PROJECT, media_id: boardId });
  const image = r.content.find(c => c.type === 'image');
  assert.ok(image, 'an image content block');
  assert.equal(image.mimeType, 'image/webp');
  const m = await sharp(Buffer.from(image.data, 'base64')).metadata();
  assert.equal(m.format, 'webp');
  assert.ok(Math.max(m.width, m.height) <= 480, m.width + 'x' + m.height);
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
  });

test('compose_director_board returns the board, and the video still reads it internally', async t => {
  const { ctx, call, out, tps, boardId, s } = await storedBoard(t);
  const frames = out.media.map((m, i) => ({ time_point: tps[i].time_point, verbatim: 'Source ' + (i + 1), media_id: m.media_id }));
  const raw = await call('compose_director_board', { project_id: PROJECT, workspace_id: WS, node: BOARD_NODE, frames });
  const payload = ok(raw);
  assert.equal(payload.node, BOARD_NODE);
  assert.ok(payload.media_id, 'the board id is returned');
  assert.ok(raw.content.some(c => c.type === 'image'), 'with its inline preview');
  assert.deepEqual(await dims(await bytesOf(ctx, PROJECT, payload.media_id, { tagged: false })), [5040, 2160]);
  const meta = (await s.db.query('select metadata from public.mwcp_media where media_id=$1', [payload.media_id])).rows[0].metadata;
  assert.equal(meta.internal, true, 'the stored flag remains; it no longer hides or refuses');
  assert.equal(isBoardMedia({ metadata: meta }), true);
  ok(await call('get_media_delivery', { project_id: PROJECT, media_id: payload.media_id }));
  assert.notEqual(payload.media_id, boardId, 'a fresh recomposition is a new file');
});

test('a location top-down linked as a reference still composes the board: it is read clean, with no node to tag under', async t => {
  const h = await wired(t);
  const grid = await h.put(await solid(2016, 1134, '#345'));
  const front = await h.put(await solid(648, 1152, '#0a0')), topdown = await h.put(await solid(2048, 1152, '#ccc'));
  await linkMedia(h.ctx, PROJECT, { media_id: topdown, node: 'location_0001', role: 'reference', slot: 'location_topdown' }, { idempotency_key: 'loc-topdown-1' });
  const tps = [1, 2, 3, 4].map(n => ({ time_point: 'time_point_000' + n, verbatim: 'Source ' + n, dialogue: [] }));
  const job = { job_id: 'job_' + 'c'.repeat(32), project_id: PROJECT, workspace_id: WS, spec: { route: 'storyboard', association: { node: BOARD_NODE, role: 'board', workspace_id: WS },
    dissect: { kind: 'storyboard', board: { time_points: tps, cast: [{ node: 'character_julie', front }], location_topdown: topdown } } } };
  const out = await dissectAfterIngest(h.ctx, job, { media_id: grid, bytes: await solid(2016, 1134, '#345'), mime: 'image/png' });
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

test('a board is priced as its frames: one priced frame item per time point, never as a board', () => {
  const six = ['time_point_0001', 'time_point_0002', 'time_point_0003', 'time_point_0004'];
  // Phase 5: there is no board price anymore — the grid route is deleted, and a board requirement prices per frame.
  assert.equal(priceSlot(WS, { node: BOARD_NODE, slot: 'storyboard', kind: 'board', time_points: six }), null, 'a board is never priced as a board');
  const items = boardFrameEntries({ node: BOARD_NODE, slot: 'storyboard', kind: 'board', time_points: six }).map(e => priceSlot(WS, e));
  assert.equal(items.length, 4);
  for (const item of items) {
    assert.equal(item.route, 'board_frame');
    assert.equal(item.frames, 1, 'each frame item is exactly one frame');
    assert.equal(item.credits, 1.5, 'one 16:9 1k generation per frame');
    assert.match(item.label, / · board frame/, 'the label names a board frame');
  }
  assert.equal(items.reduce((s, i) => s + i.credits, 0), 6, 'the board costs the sum of its frames');
  assert.equal(priceSlot(WS, { node: BOARD_NODE, slot: 'clip', time_points: six.slice(0, 3) }).frames, undefined, 'clips keep their seconds, not frames');
});

test('board links and working kinds are caught by role, slot or kind; frames are not', () => {
  assert.equal(isBoardLink({ role: 'board', slot: 'director_board' }), true);
  assert.equal(isBoardLink({ role: 'frame', slot: 'storyboard_frame' }), false);
  assert.equal(isBoardMedia({ metadata: { kind: 'morpheus.frame/v1' } }), false);
  assert.equal(isBoardMedia({ metadata: { kind: 'morpheus.cast_sheet/v1' } }), true);
});

const round2 = n => Math.round(n * 100) / 100;
