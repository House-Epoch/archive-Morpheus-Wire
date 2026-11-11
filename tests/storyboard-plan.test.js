import test from 'node:test';
import assert from 'node:assert/strict';
import { storyboardPlan } from '../src/core/tools/execution.js';

const m = c => 'media_' + c.repeat(32);
const links = {
  character_ada: [{ slot: 'cast_turnaround_front', media_id: m('1') }, { slot: 'cast_turnaround_back', media_id: m('2') }, { slot: 'cast_turnaround_icon', media_id: m('3') },
    { slot: 'cast_turnaround_back_head', media_id: m('4') }, { slot: 'cast_turnaround_profile_left', media_id: m('5') }, { slot: 'cast_turnaround_strip', media_id: m('6') },
    { slot: null, role: 'reference', media_id: m('7') }],
  location_bakery: [{ slot: 'location_draft', media_id: m('8') }, { slot: 'location_icon', media_id: m('9') }, { slot: 'location_topdown', media_id: m('a') }],
  location_oven_room: [{ slot: 'location_icon', media_id: m('b') }],
  prop_tray: [{ slot: 'prop_base', media_id: m('c') }, { slot: 'prop_grid_cell', role: 'icon', media_id: m('d') }],
};
const slotsOf = async node => { const l = links[node] ?? []; return { links: l, slot: s => l.find(x => x.slot === s && !x.is_stale)?.media_id }; };
const bi = { node: 'time_point_0001', style_line: 'Warm film.',
  time_points: [{ time_point: 'time_point_0001', source: 'Ada sets the tray down.', location: 'location_bakery', cast: ['character_ada'], props: ['prop_tray'], action: 'Sets the tray.', dialogue: [] },
    { time_point: 'time_point_0002', source: 'The oven opens.', location: 'location_oven_room', parent_location: 'location_bakery', cast: [], props: [], dialogue: [{ speaker: 'Ada', line: 'Now.' }] }],
  cast: [{ node: 'character_ada', name: 'Ada', billing: 1, sheet: m('1') }], props: [{ node: 'prop_tray', name: 'tray', connections: 2 }],
  location: { node: 'location_bakery', name: 'the bakery', sublocations: [{ node: 'location_oven_room', connections: 1 }] } };

test('a storyboard plan reads cast sheet crops, the location icon and top-down, sub-location icons and prop cells; the cut plan freezes cells and sidebar', async () => {
  const { compose, dissect } = await storyboardPlan(bi, slotsOf);
  assert.deepEqual(compose.cast[0].images, { front: m('1'), back: m('2'), icon: m('3'), back_of_head: m('4'), rest: [m('5')] }, 'crops only, never the plain portrait');
  assert.deepEqual([compose.location.icon, compose.location.topdown], [m('9'), m('a')]);
  assert.deepEqual(compose.location.sublocations, [{ node: 'location_oven_room', icon: m('b'), connections: 1 }]);
  assert.equal(compose.props[0].cell, m('d'), 'the prop grid base cell before the base picture');
  assert.equal(compose.time_points[0].source, 'Ada sets the tray down.');
  assert.equal(compose.time_points[1].parent_location, 'location_bakery');
  assert.equal(compose.style_line, 'Warm film.');
  assert.deepEqual(dissect.board.time_points.map(t => t.verbatim), ['Ada sets the tray down.', 'The oven opens.']);
  assert.deepEqual(dissect.board.time_points[1].dialogue, [{ speaker: 'Ada', line: 'Now.' }]);
  assert.deepEqual(dissect.board.cast, [{ node: 'character_ada', sheet: m('1'), front: m('1'), back: m('2'), icon: m('3'), strip: m('6') }]);
  assert.equal(dissect.board.location_topdown, m('a'));
});

test('a cast member with an empty sheet field is left out (omitted, reason sheet_missing) with one CAST_SHEET_MISSING warning naming who; a skip goes in without sheet pieces', async () => {
  const noSheet = await storyboardPlan({ ...bi, cast: [...bi.cast, { node: 'character_new', name: 'New', billing: 2 }] }, slotsOf);
  assert.deepEqual(noSheet.compose.cast.map(c => c.node), ['character_ada']);
  assert.ok(noSheet.omitted.some(o => o.node === 'character_new' && o.kind === 'cast' && o.reason === 'sheet_missing'));
  // The bi here has no frame manifests, so the plan also says so (frame_manifest_missing); the sheet warning is still the one.
  assert.deepEqual(noSheet.warnings.map(w => w.code), ['CAST_SHEET_MISSING', 'frame_manifest_missing']);
  assert.deepEqual(noSheet.warnings[0].cast, [{ node: 'character_new', name: 'New' }]);
  // Neither 'skip' nor a media id, but a linked picture of her (role reference): that picture is her reference until the sheet exists
  // (live run 2026-11-11 item 8: frames went out with no picture of either character while both had one linked).
  const yes = await storyboardPlan({ ...bi, cast: [{ node: 'character_ada', name: 'Ada', billing: 1, sheet: 'yes' }] }, slotsOf);
  assert.deepEqual(yes.compose.cast.map(c => [c.node, c.images]), [['character_ada', { front: m('7') }]]);
  assert.deepEqual(yes.base_cast, ['character_ada']);
  assert.equal(yes.warnings[0].code, 'cast_base_picture_used');
  assert.ok(!yes.warnings.some(w => w.code === 'CAST_SHEET_MISSING'));
  const skipped = await storyboardPlan({ ...bi, cast: [...bi.cast, { node: 'character_extra', name: 'Extra', billing: 2, sheet: 'skip' }] }, slotsOf);
  assert.deepEqual(skipped.compose.cast.map(c => c.node), ['character_ada']);
  assert.ok(skipped.omitted.some(o => o.node === 'character_extra' && o.kind === 'cast'));
  assert.deepEqual(skipped.warnings.map(w => w.code), ['frame_manifest_missing'], 'no sheet warning for a skip; no manifest here');
});

test('a place with no final top-down (a stale one included) never holds the board and is never replaced by the draft: it goes in without its sheet', async () => {
  const s = slotsWith({ location_bakery: [{ slot: 'location_draft', media_id: m('8') }, { slot: 'location_icon', media_id: m('9') }, { slot: 'location_topdown', media_id: m('a'), is_stale: true }] });
  const { compose, dissect, omitted } = await storyboardPlan(bi, s);
  assert.equal(compose.location, undefined);
  assert.equal(dissect.board.location_topdown, undefined);
  assert.ok(omitted.some(o => o.node === 'location_bakery' && o.kind === 'location'));
});

const slotsWith = extra => async node => { const l = extra[node] ?? links[node] ?? []; return { links: l, slot: s => l.find(x => x.slot === s && !x.is_stale)?.media_id }; };

test('the top-down is the location_topdown link only: step 3, or step 1 when the person chose to keep it', async () => {
  const kept = slotsWith({ location_bakery: [{ slot: 'location_draft', media_id: m('8') }, { slot: 'location_icon', media_id: m('9') },
    { slot: 'location_topdown', media_id: m('8'), association_meta: { chosen: 'draft' } }] });
  assert.equal((await storyboardPlan(bi, kept)).compose.location.topdown, m('8'));
});

test('states at time T: each entity carries its confirmed states with their time points and pictures', async () => {
  const withStates = { ...bi, cast: [{ ...bi.cast[0], states: [{ node: 'state_ada_apron', time_points: ['time_point_0002'], differences: 'flour apron' }] }],
    location: { ...bi.location, states: [{ node: 'state_bakery_burnt', time_points: ['time_point_0002'] }] },
    props: [{ ...bi.props[0], states: [{ node: 'state_tray_empty', time_points: ['time_point_0002'] }] }] };
  const s = slotsWith({ state_ada_apron: [{ slot: 'cast_state_front', role: 'state', media_id: m('e') }, { slot: 'state_icon', role: 'state', media_id: m('f') }],
    state_bakery_burnt: [{ slot: 'location_state', role: 'state', media_id: m('0') }], state_tray_empty: [{ slot: 'prop_grid_cell', role: 'state', media_id: m('1') }] });
  const { compose } = await storyboardPlan(withStates, s);
  assert.deepEqual(compose.cast[0].states, [{ node: 'state_ada_apron', time_points: ['time_point_0002'], differences: 'flour apron', images: { front: m('e'), icon: m('f') } }]);
  assert.deepEqual(compose.location.states[0].images, { topdown: m('0'), icon: m('9') }, 'a place state keeps the base eye-level icon');
  assert.deepEqual(compose.props[0].states[0].images, { cell: m('1') });
});

test('a state with no picture (and no twin with one) is left out and named: the person is drawn from the identity, the board is not refused', async () => {
  const withStates = { ...bi, cast: [{ ...bi.cast[0], states: [
    { node: 'state_ada_soaked', time_points: ['time_point_0001'], differences: 'Soaked' },
    { node: 'state_ada_wet', time_points: ['time_point_0002'], differences: 'Soaked' },
    { node: 'state_ada_tired', time_points: ['time_point_0002'], differences: 'Tired' }] }] };
  const none = await storyboardPlan(withStates, slotsOf);
  assert.equal(none.compose.cast[0].states, undefined, 'no state has a picture: the identity crops stand');
  assert.deepEqual(none.omitted.filter(o => o.kind === 'state').map(o => o.node), ['state_ada_soaked', 'state_ada_wet', 'state_ada_tired']);
  const { composeBoardSheets } = await import('../src/core/compose/service.js');
  await assert.rejects(composeBoardSheets({}, { project_id: 'project_x', node: 'time_point_0001', time_points: none.compose.time_points,
    cast: [{ ...none.compose.cast[0], images: {} }] }), /references_missing/, 'a person with no front at all is still refused');
  const twin = slotsWith({ state_ada_wet: [{ slot: 'cast_state_front', role: 'state', media_id: m('e') }] });
  const some = await storyboardPlan(withStates, twin);
  assert.deepEqual(some.compose.cast[0].states.map(s => s.node), ['state_ada_soaked', 'state_ada_wet'], 'a twin with a picture keeps the pair (reuse)');
  assert.deepEqual(some.omitted.filter(o => o.kind === 'state').map(o => o.node), ['state_ada_tired']);
});

test('props and sub-locations with no picture are named as omitted, never dropped silently', async () => {
  const { compose, omitted } = await storyboardPlan({ ...bi, props: [...bi.props, { node: 'prop_bare', name: 'bare', connections: 1 }],
    location: { ...bi.location, sublocations: [...bi.location.sublocations, { node: 'location_cellar', connections: 1 }] } }, slotsOf);
  assert.deepEqual(compose.props.map(p => p.node), ['prop_tray']);
  assert.deepEqual(omitted, [{ node: 'location_cellar', kind: 'sublocation' }, { node: 'prop_bare', kind: 'prop' }]);
});

test('a priced frame item freezes its time point, and the item request carries it to the prepare', async () => {
  const { priceSlot, waveItemRequest } = await import('../src/core/execution/waves.js');
  const item = priceSlot('workspace_main', { node: 'time_point_0001', slot: 'board_frame', route: 'board_frame', kind: 'board', time_point: 'time_point_0001', time_points: ['time_point_0001'] });
  assert.deepEqual(item.time_points, ['time_point_0001']);
  const ctx = { owner: 'user_x', repo: { wave: async () => ({ workspace_id: 'workspace_main', items: [item] }) } };
  assert.deepEqual((await waveItemRequest(ctx, { project_id: 'project_x', wave_id: 'wave_x', item_key: item.key })).time_points, ['time_point_0001']);
});

test('a wave item takes the appearance, age, wardrobe and mark of a person from the Story Atom identity answer', async () => {
  const { itemGraph } = await import('../src/core/tools/execution.js');
  const ctx = { owner: 'user_x', storyAtom: { graphFields: async () => ({ style_line: 'Warm film.',
    identity: { node: 'character_ada', character_name: 'Ada', appearance: 'Tall, cropped hair.', age: 'mid-thirties', wardrobe: 'grey coat', notable_mark: null } }) } };
  assert.deepEqual(await itemGraph(ctx, { project_id: 'project_x' }, { workspace_id: 'workspace_main', node: 'character_ada' }),
    { name: 'Ada', appearance: 'Tall, cropped hair.', age: 'mid-thirties', wardrobe: 'grey coat', style_line: 'Warm film.' });
  const numeric = { ...ctx, storyAtom: { graphFields: async () => ({ identity: { character_name: 'Ole', appearance: 'Grey beard.', age: 52, wardrobe: 'apron', notable_mark: 'scar' } }) } };
  const g = await itemGraph(numeric, { project_id: 'project_x' }, { node: 'character_ole' });
  assert.deepEqual([g.age, g.mark], ['52', 'scar']);
});

test('a stored cast sheet that was never linked is linked to its wave item person and cut into its pieces, with no provider call', async () => {
  const sharp = (await import('sharp')).default;
  const { linkStoredResult } = await import('../src/core/tools/execution.js');
  const sheet = await sharp({ create: { width: 2048, height: 1152, channels: 3, background: '#ccc' } }).png().toBuffer();
  const links = [], stored = [];
  const job = { job_id: 'job_' + 'a'.repeat(32), project_id: 'project_x', workspace_id: 'workspace_main', state: 'ingested', wave_id: 'wave_' + 'b'.repeat(32), item_key: 'character_ada:cast_turnaround',
    spec: { route: 'cast_turnaround', dissect: { kind: 'turnaround' }, association: null }, outputs: [{ status: 'ready', media_id: m('9') }] };
  const ctx = { owner: 'user_x', storyAtom: { linkMedia: async () => ({ delivered: true }) }, repo: {
    execution: async (o, action) => (action === 'read' ? job : null),
    wave: async () => ({ workspace_id: 'workspace_main', items: [{ key: 'character_ada:cast_turnaround', node: 'character_ada', slot: 'cast_turnaround', tool: 'generate_image', params: {} }] }),
    media: async (o, action, p) => {
      if (action === 'node_link') { links.push(p); return { links: [] }; }
      if (action === 'derived_reserve') return { media_id: 'media_' + String(stored.length).padStart(32, '0'), object_path: 'x/' + stored.length };
      if (action === 'media_capability') return { status: 'ready', variant: 'clean', mime_type: 'image/png', object_path: 'x/sheet' };
      return {};
    },
    store: async path => { stored.push(path); }, download: async () => sheet } };
  const r = await linkStoredResult(ctx, { project_id: 'project_x', job_id: job.job_id });
  assert.deepEqual(links[0], { project_id: 'project_x', node: 'character_ada', role: 'sheet', slot: 'cast_turnaround', workspace_id: 'workspace_main', media_id: m('9'), idempotency_key: 'stored-' + job.job_id });
  assert.ok(links.some(l => l.slot === 'cast_turnaround_front' && l.node === 'character_ada'), 'the front crop is linked to the person');
  assert.ok(r.data.dissected.media.length >= 6);
});

test('a whole cast sheet is not handed to Story Atom as the node media, but is delivered; its crops are', async () => {
  const { isHiddenLink } = await import('../src/core/board-policy.js');
  const { afterLink } = await import('../src/core/execution/links.js');
  const { readyMedia } = await import('../src/core/tools/media.js');
  assert.equal(isHiddenLink({ role: 'sheet', slot: 'cast_turnaround' }), true);
  assert.equal(isHiddenLink({ role: 'state', slot: 'cast_state' }), true);
  assert.equal(isHiddenLink({ role: 'icon', slot: 'cast_turnaround_icon' }), false, 'the portrait crop is the thumbnail');
  assert.equal(isHiddenLink({ role: 'reference', slot: 'cast_turnaround_front' }), false);
  const handed = [];
  const ctx = { owner: 'u', storyAtom: { linkMedia: async (o, l) => { handed.push(l.media_id); return { delivered: true }; } }, repo: { media: async () => ({}) } };
  await afterLink(ctx, 'project_x', [{ variant: 'clean', is_current: true, role: 'sheet', slot: 'cast_turnaround', media_id: m('1'), node: 'character_ada' },
    { variant: 'clean', is_current: true, role: 'icon', slot: 'cast_turnaround_icon', media_id: m('2'), node: 'character_ada' }]);
  assert.deepEqual(handed, [m('2')], 'only the portrait crop reaches Story Atom');
  const dctx = { owner: 'u', repo: { media: async () => ({ status: 'ready', variant: 'clean', job_id: 'job_' + 'c'.repeat(32), metadata: {} }),
    execution: async () => ({ spec: { route: 'cast_turnaround' } }) } };
  assert.equal((await readyMedia(dctx, 'project_x', m('1'))).status, 'ready', 'the whole sheet is deliverable');
});

test('every storyboard cell guide is written on the shared 3 px grid: same size, same line pixels, text added only inside the cells', async () => {
  const sharp = (await import('sharp')).default;
  const { guideBytes } = await import('../src/core/compose/guides.js');
  const { shotLayoutSheet } = await import('../src/core/compose/layout-sheet.js');
  const sheet = await shotLayoutSheet([{ time_point: 'time_point_0001', source: 'A pot is set down.' }, { time_point: 'time_point_0002', source: 'Morning light.' }]);
  const a = await sharp(sheet.bytes).removeAlpha().raw().toBuffer({ resolveWithObject: true });
  const b = await sharp(await guideBytes('storyboard_grid')).removeAlpha().raw().toBuffer({ resolveWithObject: true });
  assert.deepEqual([a.info.width, a.info.height], [2016, 1134]);
  const px = (r, x, y) => r.data.subarray((y * r.info.width + x) * 3, (y * r.info.width + x) * 3 + 3).join(',');
  for (const [x, y] of [[0, 300], [1, 300], [2, 300], [1006, 300], [1009, 300], [2015, 900], [1500, 564], [1500, 569]]) assert.equal(px(a, x, y), px(b, x, y), x + ',' + y);
  assert.equal(px(b, 1, 300), '0,0,0');
  assert.equal(px(b, 3, 300), '255,255,255', 'the line is 3 px');
});

test('same_as_members fallback: currentSlots and storyboardPlan resolve cast crops linked on a folded short-name alias and remember the alias for tagLinkFor', async () => {
  const { currentSlots, tagLinkFor } = await import('../src/core/execution/links.js');
  const byNode = {
    character_julie_miller: [],
    character_julie: [
      { slot: 'cast_turnaround_front', role: 'reference', media_id: m('1'), is_stale: false, association_meta: { label: 'Julie · FRONT' } },
      { slot: 'cast_turnaround_back', role: 'reference', media_id: m('2'), is_stale: false },
      { slot: 'cast_turnaround_icon', role: 'icon', media_id: m('3'), is_stale: false },
    ],
  };
  const ctx = { owner: 'user_x', repo: { media: async (o, action, p) => (action === 'node_links' ? { links: byNode[p.node] ?? [] } : {}) } };
  const biAlias = {
    ...bi,
    cast: [{ node: 'character_julie_miller', name: 'Julie Miller', billing: 1, sheet: m('1'), same_as_members: ['character_julie'] }],
    props: [],
    location: null,
  };
  const { compose } = await storyboardPlan(biAlias, (node, also) => currentSlots(ctx, 'project_alias', node, 'ws_1', also));
  assert.deepEqual(compose.cast[0].images, { front: m('1'), back: m('2'), icon: m('3') });
  // Downstream tagLinkFor on the canonical node finds the link stored on the folded alias without needing explicit `also`
  const tag = await tagLinkFor(ctx, 'project_alias', 'character_julie_miller', m('1'));
  assert.deepEqual(tag, { role: 'reference', label: 'Julie · FRONT', node: 'character_julie' });
});
