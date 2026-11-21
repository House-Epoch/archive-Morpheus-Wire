import { test } from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import { BOARD_MAX_FRAMES, BOARD_MIN_FRAMES, CLIP_MAX_SECONDS } from '../src/core/execution/routes.js';
import { inspectBoardManifest } from '../src/core/execution/waves.js';
import { composeDirectorBoard, frameRect, BOARD } from '../src/core/compose/director-board.js';
import { shotLayoutSheet } from '../src/core/compose/layout-sheet.js';
import { splitBoards } from '../src/core/compose/service.js';
import { toolByName } from '../src/core/tools/index.js';
import { selectRoute, WALLET } from '../src/core/execution/native.js';
import { replicateImages } from '../src/core/execution/replicate-images.js';
import { AUTH_FAILED, jobView, refusalCodeOf } from '../src/core/execution/jobs.js';
import { plainOf } from '../src/core/surfaces.js';
import { nativeMediaRequest } from '../src/core/native-media.js';

// Owner decision 2026-11-11 (D1): a board holds 1 to 6 frames, generated one at a time; no fixed 4-cell size, no 4/4 trailer rule.
const tps = n => Array.from({ length: n }, (_, i) => ({ time_point: 'time_point_' + String(i + 1).padStart(4, '0'), action: 'Beat ' + (i + 1) + '.', source: 'Beat ' + (i + 1) + '.' }));
const png = async () => sharp({ create: { width: 160, height: 90, channels: 3, background: '#468' } }).png().toBuffer();

test('a board holds 1 to 6 frames', () => {
  assert.deepEqual([BOARD_MIN_FRAMES, BOARD_MAX_FRAMES], [1, 6]);
  assert.equal(CLIP_MAX_SECONDS, 30, 'the clip limit is still Seedance\'s 30 s');
});

test('a 1-frame and a 6-frame trailer board both pass the storyboards wave with no board warning (the 4/4 gate is gone)', () => {
  for (const n of [1, 6]) {
    const out = inspectBoardManifest({ node: 'time_point_0001', workspace_output: 'trailer', scene_time_points_count: 12, time_points: tps(n) });
    assert.equal(out.warnings, undefined, n + ' frames: no warning');
    assert.equal(out.board_warnings, undefined, n + ' frames: no board warning');
    assert.equal(out.arrangement_preview.frames, n);
    assert.equal(out.arrangement_preview.cells.length, n);
  }
});

test('the director board composes 1 and 6 frames and refuses 0 or 7', async () => {
  const one = await composeDirectorBoard({ frames: [{ ...tps(1)[0], image: await png() }] });
  assert.deepEqual([one.width, one.height, one.frames], [BOARD.width, BOARD.height, 1]);
  const six = await composeDirectorBoard({ frames: await Promise.all(tps(6).map(async t => ({ ...t, image: await png() }))) });
  assert.equal(six.frames, 6);
  // Six frames sit inside the left area, clear of the sidebar, and never overlap.
  const rects = [0, 1, 2, 3, 4, 5].map(i => frameRect(i, 6));
  for (const r of rects) assert.ok(r.x >= 0 && r.x + r.width <= BOARD.sidebar.x && r.y + r.height + BOARD.band <= BOARD.height, JSON.stringify(r));
  assert.equal(new Set(rects.map(r => r.x + ':' + r.y)).size, 6);
  await assert.rejects(composeDirectorBoard({ frames: [] }), /invalid_board/);
  await assert.rejects(composeDirectorBoard({ frames: tps(7) }), /invalid_board/);
});

test('the board layout sheet (the clip path builds it for the whole board) takes 6 time points', async () => {
  const sheet = await shotLayoutSheet(tps(6));
  assert.equal(sheet.cells.filter(c => c.time_point).length, 6);
  assert.equal((await shotLayoutSheet(tps(1))).cells.filter(c => c.time_point).length, 1);
});

test('plan_boards groups 1 to 6 frames per board (default 4), and the tool schemas take 6 and refuse 7', () => {
  const ten = tps(10).map(t => ({ time_point: t.time_point, location: 'location_hall' }));
  assert.deepEqual(splitBoards(ten).map(b => b.time_points.length), [4, 4, 2]);
  assert.deepEqual(splitBoards(ten, 6).map(b => b.time_points.length), [6, 4]);
  assert.deepEqual(splitBoards(ten, 1).map(b => b.time_points.length), Array(10).fill(1));
  const plan = toolByName('plan_boards').input;
  assert.equal(plan.parse({ project_id: 'project_x', workspace_id: 'workspace_x', time_points: ten, frames_per_board: 6 }).frames_per_board, 6);
  assert.throws(() => plan.parse({ project_id: 'project_x', workspace_id: 'workspace_x', time_points: ten, frames_per_board: 7 }));
  const board = n => ({ project_id: 'project_x', workspace_id: 'workspace_x', node: 'time_point_0001', frames: tps(n).map((t, i) => ({ time_point: t.time_point, verbatim: t.source, media_id: 'media_' + String(i).repeat(32).slice(0, 32) })) });
  const director = toolByName('compose_director_board').input;
  assert.equal(director.parse(board(6)).frames.length, 6);
  assert.equal(director.parse(board(1)).frames.length, 1);
  assert.throws(() => director.parse(board(7)));
});

// Owner decision 2026-11-11 (D2): the provider is the one selected in the account, else the Morpheus Wallet; a named one overrides it.
const ctxWith = (connections, extra = {}) => ({ owner: 'user_test', replicate: {}, higgsfield: {}, providers: { list: async () => ({ connections }) }, ...extra });

test('provider omitted or morpheus_wallet runs on the hosted routes; the account selection is used when passed', async () => {
  for (const provider of [undefined, WALLET]) {
    const s = await selectRoute(ctxWith([]), { route: 'board_frame', provider });
    assert.equal(s.source, 'native', String(provider));
  }
  const selected = await selectRoute(ctxWith([{ provider: 'higgsfield' }], { selectedProvider: 'higgsfield' }), { route: 'board_frame' });
  assert.deepEqual([selected.source, selected.provider], ['connected', 'higgsfield']);
  const overridden = await selectRoute(ctxWith([{ provider: 'higgsfield' }], { selectedProvider: 'higgsfield' }), { route: 'board_frame', provider: WALLET });
  assert.equal(overridden.source, 'native', 'a named Wallet overrides the account selection');
  assert.equal(nativeMediaRequest.parse({ action: 'call', scopes: [], name: 'prepare_wave_item', arguments: {}, selected_provider: 'runway' }).selected_provider, 'runway');
});

test('a missing or expired provider grant is provider_not_connected, with a plain sentence', async () => {
  await assert.rejects(selectRoute(ctxWith([]), { route: 'board_frame', provider: 'higgsfield' }),
    e => e.message === 'provider_not_connected' && e.details.grant === 'missing');
  const expired = [{ provider: 'higgsfield', expires_at: '2020-01-01T00:00:00Z', refreshable: false }];
  await assert.rejects(selectRoute(ctxWith(expired), { route: 'board_frame', provider: 'higgsfield' }),
    e => e.message === 'provider_not_connected' && e.details.grant === 'expired');
  const refreshable = [{ provider: 'higgsfield', expires_at: '2020-01-01T00:00:00Z', refreshable: true }];
  assert.equal((await selectRoute(ctxWith(refreshable), { route: 'board_frame', provider: 'higgsfield' })).source, 'connected', 'a refreshable grant is still connected');
  assert.match(plainOf('provider_not_connected', { provider: 'higgsfield', grant: 'expired' }), /Higgsfield connection is expired.*reconnect.*Morpheus Wallet/);
});

test('runway is accepted by the tool schema and refused as provider_not_supported, with a plain sentence', async () => {
  for (const name of ['prepare_wave_item', 'prepare_provider_job']) {
    const shape = toolByName(name).input.shape ?? toolByName(name).input._def?.schema?.shape;
    assert.equal(shape.provider.parse('runway'), 'runway', name + ' accepts runway at the schema');
  }
  await assert.rejects(selectRoute(ctxWith([{ provider: 'runway' }]), { route: 'board_frame', provider: 'runway' }),
    e => e.message === 'provider_not_supported' && e.details.provider === 'runway');
  assert.match(plainOf('provider_not_supported', { provider: 'runway' }), /cannot make media on Runway.*Morpheus Wallet/);
});

test('a rejected hosted-route key is coded native_provider_auth_failed with a sentence naming the fix', async () => {
  const rejecting = async () => new Response(JSON.stringify({ detail: 'Invalid JWT' }), { status: 401, headers: { 'content-type': 'application/json' } });
  const r = replicateImages({ REPLICATE_API_TOKEN: 'r8_test' }, rejecting);
  const refused = await r.submit({ model: 'nano_banana_2_1', prompt: 'A hall.' });
  assert.equal(refused.isError, true);
  assert.equal(JSON.parse(refused.content[0].text).error, AUTH_FAILED);
  assert.equal(refusalCodeOf(refused), AUTH_FAILED);
  assert.equal(refusalCodeOf({ isError: true, content: [{ type: 'text', text: 'insufficient credits' }] }), 'provider_reported_error', 'other refusals keep their code');
  await assert.rejects(r.generate('some/model', { prompt: 'x' }), e => e.message === AUTH_FAILED && e.details.engine === 'replicate' && e.details.status === 401);
  const view = jobView({ job_id: 'job_x', project_id: 'project_x', version: 2, state: 'provider_failed', error_code: AUTH_FAILED, response: refused,
    spec: { provider: 'higgsfield', route: 'board_frame', tool: 'generate_image', arguments: { params: { prompt: 'A hall.' } } } });
  assert.equal(view.error_code, AUTH_FAILED);
  assert.match(view.error_fix, /REPLICATE_API_TOKEN.*rejected \(HTTP 401\).*Fix: the Morpheus Wire operator replaces that key/);
  assert.match(plainOf(AUTH_FAILED, { engine: 'higgsfield', status: 403 }), /HIGGSFIELD_API_KEY/);
});
