import test from 'node:test';
import assert from 'node:assert/strict';
import { ROUTES, NANO, GPT, providerArguments, routeOf } from '../src/core/execution/routes.js';
import { priceSlot, waveItems, KINDS } from '../src/core/execution/waves.js';
import { castSidebarLayout, BOARD } from '../src/core/compose/director-board.js';
import { waveTools } from '../src/core/tools/waves.js';

const WS = 'workspace_0001';

// Rectangles overlap when they share area (touching edges are fine).
const overlaps = (a, b) => a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;

test('round 2: location step 1 is a Nano Banana 2.1 draft (1.5 credits), text only or with the picked exploration picture as image 1; steps 2 and 3 stay Nano Banana edits', () => {
  const draft = ROUTES.location_draft;
  assert.equal(draft.model, NANO);
  assert.equal(draft.fallback, null);
  assert.equal(draft.media_role, 'image_references', 'an optional image 1: the picked exploration picture');
  assert.equal(draft.tool, 'generate_image');
  // Grounding is not a priced argument: location and prop routes get search only at the Replicate dispatch (jobs.js replicateParams).
  assert.deepEqual(providerArguments('location_draft').arguments.params, { model: NANO, aspect_ratio: '16:9', thinking_level: 'high', resolution: '1k' });
  assert.equal(priceSlot(WS, { node: 'location_bar', slot: 'location_draft' }).credits, 1.5);

  assert.equal(ROUTES.location_icon.model, NANO);
  assert.equal(ROUTES.location_icon.fallback, GPT);
  assert.equal(ROUTES.location_final.model, NANO);
  assert.equal(ROUTES.location_final.fallback, GPT);
});

test('source sizes per Figma: landscape views 2048x1152, icon and prop 2048x2048, cast turnaround kept 16:9', () => {
  assert.equal(ROUTES.cast_turnaround.size, '2048x1152');
  assert.equal(ROUTES.location_draft.size, '2048x1152');
  assert.equal(ROUTES.location_final.size, '2048x1152');
  assert.equal(ROUTES.location_state.size, '2048x1152');
  assert.equal(ROUTES.sublocation.size, '2048x2048', 'a sub-location has only its step 2 (1:1 icon)');
  assert.equal(ROUTES.location_icon.size, '2048x2048');
  assert.equal(ROUTES.prop_base.size, '2048x2048');
  assert.equal(ROUTES.prop_grid.size, '2048x2048');
  assert.equal(ROUTES.prop_mode.size, '2048x2048');
  // The size is route metadata: the provider arguments stay the aspect ratio only.
  assert.equal(providerArguments('prop_grid').arguments.params.size, undefined);
  // The canvas follows the cell count (propGridShape), set at prepare; the route itself has no fixed ratio.
  assert.equal(ROUTES.prop_grid.aspect, 'grid');
});

test('time-point frame routes take the workspace aspect; board frames keep their fixed 16:9 canvas', () => {
  for (const name of ['frame_edit', 'frame_regenerate']) {
    const r = ROUTES[name];
    assert.equal(r.aspect, 'workspace', name);
    assert.equal(r.args.aspect_ratio, undefined, name);
    assert.equal(r.fallback_args.aspect_ratio, undefined, name);
    assert.equal(r.wave, null, name);
    assert.equal(r.model, NANO, name);
    assert.deepEqual(providerArguments(name).arguments.params, { model: NANO, thinking_level: 'high', resolution: '1k' });
    assert.equal(priceSlot(WS, { node: 'time_point_0001', slot: name, time_point: 'time_point_0001' }).credits, 1.5, name);
  }
  assert.equal(ROUTES.storyboard, undefined, 'the grid route is deleted (Phase 5)');
  assert.equal(ROUTES.board_frame.aspect, undefined);
  assert.equal(ROUTES.board_frame.args.aspect_ratio, '16:9');
  assert.equal(ROUTES.board_frame.size, '1376x768');
  assert.equal(ROUTES.cover_edit, undefined, 'the project cover belongs to Story Atom');
});

test('one cast fills OPTION 2 exactly: A B C across, D eyes full width, E profiles full width, in 1479 × 1274', () => {
  const layout = castSidebarLayout(1);
  assert.deepEqual(layout.map(p => p.piece), ['front', 'back', 'icon', 'eyes', 'strip_1', 'strip_2', 'strip_3']);
  const byPiece = Object.fromEntries(layout.map(p => [p.piece, p]));
  assert.deepEqual([byPiece.front.width, byPiece.front.height], [391, 696]);
  assert.deepEqual([byPiece.icon.width, byPiece.icon.height], [695, 695]);
  assert.deepEqual([byPiece.eyes.x, byPiece.eyes.width], [0, 1479]);
  assert.equal(byPiece.strip_3.x + byPiece.strip_3.width, 1478);
  for (const p of layout) assert.ok(p.x >= 0 && p.y >= 0 && p.x + p.width <= BOARD.cast.w && p.y + p.height <= BOARD.cast.h, p.piece);
});

test('2 cast are stacked full sheets, 3 to 5 are column cards, 6 are a 2 × 3 grid of 738 × 415', () => {
  assert.deepEqual(castSidebarLayout(2).map(p => [p.piece, p.x, p.y, p.width, p.height]), [['sheet', 173, 0, 1132, 637], ['sheet', 173, 637, 1132, 637]]);
  for (const [n, W] of [[3, 491], [4, 367], [5, 293]]) {
    const layout = castSidebarLayout(n);
    assert.equal(layout.length, 7 * n);
    assert.ok(layout.filter(p => p.piece === 'icon').every(p => p.width === W && p.height === W), 'n=' + n);
  }
  const six = castSidebarLayout(6);
  assert.ok(six.every(p => p.piece === 'sheet' && p.width === 738 && p.height === 415));
  assert.deepEqual(six.map(p => [p.x, p.y]), [[0, 11], [741, 11], [0, 429], [741, 429], [0, 847], [741, 847]]);
});

test('7 to 9 cast show front and back at 234 × 416; 10 to 18 cast show front only', () => {
  for (const n of [7, 8, 9]) {
    const layout = castSidebarLayout(n);
    assert.equal(layout.length, 2 * n, 'n=' + n);
    assert.ok(layout.every(p => p.width === 234 && p.height === 416 && ['front', 'back'].includes(p.piece)), 'n=' + n);
  }
  for (const n of [10, 14, 18]) {
    const layout = castSidebarLayout(n);
    assert.equal(layout.length, n, 'n=' + n);
    assert.ok(layout.every(p => p.piece === 'front' && p.width === 234 && p.height === 416), 'n=' + n);
  }
  // Over the 18 slot limit, the board keeps 18 (composeDirectorBoard drops the rest).
  assert.equal(castSidebarLayout(20).length, 18);
});

test('every tier stays inside the cast area and no two pieces overlap', () => {
  for (let n = 1; n <= 18; n++) {
    const layout = castSidebarLayout(n);
    for (const p of layout) {
      assert.ok(p.x >= 0 && p.y >= 0 && p.x + p.width <= BOARD.cast.w && p.y + p.height <= BOARD.cast.h, 'n=' + n + ' ' + p.piece);
    }
    for (let i = 0; i < layout.length; i++) for (let j = i + 1; j < layout.length; j++) {
      assert.equal(overlaps(layout[i], layout[j]), false, 'n=' + n + ' ' + layout[i].piece + ' vs ' + layout[j].piece);
    }
  }
});

test('make-references scope by kind: only the named kinds are priced', async () => {
  const required = [
    { node: 'character_julie', slot: 'cast_turnaround', kind: 'cast' },
    { node: 'location_bar', slot: 'location_draft', kind: 'location' },
    { node: 'prop_locket', slot: 'prop_grid', kind: 'prop' },
    { node: 'state_julie_tired', slot: 'cast_state', kind: 'state', time_point: 'time_point_0002' },
  ];
  const ctx = { owner: 'user_nik', storyAtom: { requiredMedia: async () => required, staleSet: async () => [] }, repo: {} };
  const keys = async kinds => (await waveItems(ctx, 'project_0001', WS, 'references', kinds ? { kinds } : {})).items.map(i => i.node).sort();

  assert.deepEqual(await keys(), ['character_julie', 'location_bar', 'prop_locket', 'state_julie_tired']);
  assert.deepEqual(await keys([]), ['character_julie', 'location_bar', 'prop_locket', 'state_julie_tired']);
  assert.deepEqual(await keys(['cast']), ['character_julie']);
  assert.deepEqual(await keys(['cast', 'prop']), ['character_julie', 'prop_locket']);
  assert.deepEqual(await keys(['identity']), []);
  assert.deepEqual(await keys(['state']), ['state_julie_tired']);
  assert.deepEqual((await waveItems(ctx, 'project_0001', WS, 'output', { kinds: ['cast'] })).items, []);
});

test('make-references refuses an unknown kind', async () => {
  const ctx = { owner: 'user_nik', storyAtom: { requiredMedia: async () => [], staleSet: async () => [] }, repo: {} };
  await assert.rejects(waveItems(ctx, 'project_0001', WS, 'references', { kinds: ['cast', 'vehicle'] }), err => {
    assert.equal(err.status, 409);
    assert.deepEqual(err.details.missing, ['vehicle']);
    return true;
  });
  assert.deepEqual(KINDS, ['cast', 'location', 'prop', 'identity', 'state']);
});

test('the wave tools take kinds: optional, the five kinds only; default is all kinds', () => {
  const base = { project_id: 'project_0001', workspace_id: 'workspace_0001', wave: 'references' };
  assert.equal(waveTools.find(t => t.name === 'estimate_wave'), undefined, 'no estimate tool (Rule-Clear-Authority detail 8)');
  const request = waveTools.find(t => t.name === 'request_wave_approval');
  assert.deepEqual(request.input.parse({ ...base, idempotency_key: 'idem-000000' }).kinds, []);
  assert.deepEqual(request.input.parse({ ...base, kinds: ['cast', 'prop'], idempotency_key: 'idem-000000' }).kinds, ['cast', 'prop']);
  assert.throws(() => request.input.parse({ ...base, kinds: ['vehicle'], idempotency_key: 'idem-000000' }));
  assert.deepEqual(request.input.parse({ ...base, kinds: ['state'], idempotency_key: 'idem-000001' }).kinds, ['state']);
});

// Lead ruling (8.6): a prop state is made only through the prop state grid; the single per-state route is refused.
test('prop_mode (one prop state at a time) is refused with prop_state_via_grid; the prop state grid still routes', () => {
  assert.throws(() => routeOf('prop_mode'), err => err.message === 'prop_state_via_grid' && err.status === 400 && err.details.route === 'prop_mode');
  assert.throws(() => providerArguments('prop_mode'), err => err.message === 'prop_state_via_grid');
  assert.equal(routeOf('prop_grid').model, NANO);
  assert.equal(routeOf('prop_grid').aspect, 'grid');
  assert.equal(routeOf('cast_state').model, NANO, 'cast and location states stay Nano Banana');
  assert.equal(routeOf('location_state').model, NANO);
});
