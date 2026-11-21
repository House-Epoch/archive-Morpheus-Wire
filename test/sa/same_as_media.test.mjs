import test from 'node:test';
import assert from 'node:assert/strict';
import { createStore } from '../../service/sa/store/index.mjs';
import { boardInputs, graphFields } from '../../service/sa/media-inputs.mjs';
import { requiredMedia, workspaceNodes } from '../../service/sa/media.mjs';
import { foldSameAs } from '../../service/sa/same-as.mjs';
import { planHeuristicSameAs } from '../../service/sa/migrations/same-as-heuristic.mjs';

const same = target => ({ _semantic_relations: [{ relation: 'same_as', target, time_points: [] }] });

// A note lands on a place's canonical record while the time points name its same_as twin (nested inside the board's place).
async function seed() {
  const store = createStore({}, { log: () => {} });
  const P = 'project_same_as', W = 'workspace_main';
  const tp = n => 'time_point_000' + n;
  await store.insert('sa_projects', { id: P, name: 'x' });
  for (const n of [
    { id: 'location_mill', kind: 'locations', name: 'the mill', fields: {} },
    { id: 'location_loft', kind: 'locations', name: 'loft', description: null, fields: { appearance: 'A low beamed loft with sacks along one wall.', contents: ['sacks'] } },
    { id: 'location_grain_loft', kind: 'locations', name: 'Grain Loft', fields: { parent: 'location_mill', ...same('location_loft') } },
    { id: 'character_ora', kind: 'characters', name: 'Ora', fields: {} },
  ]) await store.insert('sa_nodes', { project_id: P, level: 4, version: 1, media: [], time_points: [], ...n });
  const rows = [
    { id: tp(1), order: 1, text: 'Ora climbs up.', location: 'location_mill', cast: ['character_ora'], props: [] },
    { id: tp(2), order: 2, text: 'Ora counts the sacks.', location: 'location_grain_loft', cast: ['character_ora'], props: [] },
  ];
  for (const r of rows) await store.insert('sa_time_points', { project_id: P, media: [], dialogue: [], ...r });
  await store.insert('sa_workspaces', { project_id: P, id: W, name: 'Main', output: 'film', time_points: rows.map(r => r.id), media: {} });
  return { store, P, W, tp };
}

test('same_as fold: members fill the canonical, ids point at it, a self parent is dropped, loops stop', () => {
  const nodes = [
    { id: 'a', kind: 'locations', fields: { appearance: 'kept' } },
    { id: 'b', kind: 'locations', description: 'from b', fields: { parent: 'p', appearance: 'ignored', ...same('a') }, media: [{ link_id: 'l1' }] },
    { id: 'p', kind: 'locations', fields: {} },
    { id: 'x', kind: 'locations', fields: same('y') }, { id: 'y', kind: 'locations', fields: same('x') },
    { id: 'z', kind: 'props', fields: same('a') },
  ];
  const { nodes: out, timePoints, canonOf } = foldSameAs(nodes, [{ id: 't', location: 'b', cast: [], props: [] }]);
  const a = out.find(n => n.id === 'a');
  assert.equal(a.description, 'from b');
  assert.equal(a.fields.appearance, 'kept', 'the canonical keeps its own values');
  assert.equal(a.fields.parent, 'p', 'a member fills what the canonical leaves empty');
  assert.deepEqual(a.media, [{ link_id: 'l1' }]);
  assert.ok(!out.some(n => n.id === 'b'));
  assert.equal(timePoints[0].location, 'a');
  assert.equal(canonOf('z'), 'z', 'same_as never crosses kinds');
  assert.ok(['x', 'y'].includes(canonOf('x')) && canonOf('x') === canonOf('y'), 'a loop folds into one node');
});

test('same_as media reads: the twin a time point names carries the canonical notes; the place is one sub-location, which reuses its parent\'s pictures', async () => {
  const { store, P, W, tp } = await seed();
  const b = await boardInputs(store, { project_id: P, workspace_id: W, time_point: tp(2) });
  assert.equal(b.time_points[1].location, 'location_loft');
  assert.equal(b.time_points[1].parent_location, 'location_mill');
  assert.deepEqual(b.location.sublocations, [{ node: 'location_loft', connections: 1 }]);

  const slice = await graphFields(store, { project_id: P, workspace_id: W, node: 'location_mill' });
  assert.deepEqual(slice.location.sub_locations.map(s => [s.node, s.appearance]), [['location_loft', 'A low beamed loft with sacks along one wall.']]);
  const twin = await graphFields(store, { project_id: P, workspace_id: W, node: 'location_grain_loft' });
  assert.equal(twin.location.node, 'location_loft', 'a member asked for reads as its canonical');

  const subs = (await requiredMedia(store, P, W)).filter(i => i.slot === 'sublocation');
  assert.deepEqual(subs.map(i => i.node), [], 'Nik 2026-10-30: rooms reuse their parent\'s pictures');
  const tops = (await requiredMedia(store, P, W)).filter(i => i.slot === 'location_draft');
  assert.deepEqual(tops.map(i => i.node), ['location_mill'], 'the canonical takes its member parent, so it is never a top-level place');
});

test('same_as fold (WP1): a short-name character no longer folds on read; the migration stores the fold as same_as and then it preserves sheet and same_as_members', () => {
  const sheetId = 'media_' + 'a'.repeat(32);
  const raw = [
    { id: 'character_julie_miller', kind: 'characters', name: 'Julie Miller', fields: { appearance: 'Dark bob, trench coat.' }, media: [] },
    { id: 'character_julie', kind: 'characters', name: 'Julie', fields: { sheet: sheetId }, media: [{ link_id: 'l_julie', media_id: sheetId, slot: 'cast_turnaround_front' }] },
  ];
  assert.equal(foldSameAs(raw, []).canonOf('character_julie'), 'character_julie', 'no read-time name heuristic');
  const plan = planHeuristicSameAs(raw, []);
  assert.deepEqual(plan.map(p => [p.node, p.relation, p.target, p.basis]), [['character_julie', 'same_as', 'character_julie_miller', 'migrated_heuristic']]);
  const nodes = raw.map(n => (n.id === 'character_julie' ? { ...n, fields: { ...n.fields, _semantic_relations: [{ relation: 'same_as', target: plan[0].target, time_points: [], basis: plan[0].basis }] } } : n));
  const { nodes: out, timePoints, canonOf } = foldSameAs(nodes, [
    { id: 'tp_1', cast: ['character_julie', 'character_julie_miller'], props: [] },
  ]);
  assert.equal(canonOf('character_julie'), 'character_julie_miller');
  assert.equal(out.length, 1);
  assert.equal(out[0].id, 'character_julie_miller');
  assert.equal(out[0].fields.sheet, sheetId, 'a real sheet media_id on the short-name member is preserved');
  assert.deepEqual(out[0].same_as_members, ['character_julie']);
  assert.deepEqual(timePoints[0].cast, ['character_julie_miller']);
});

test('same_as fold: ambiguous short-name characters (two Julies) or age variants never fold implicitly', () => {
  const nodes = [
    { id: 'character_julie', kind: 'characters', name: 'Julie', fields: {} },
    { id: 'character_julie_miller', kind: 'characters', name: 'Julie Miller', fields: {} },
    { id: 'character_julie_chen', kind: 'characters', name: 'Julie Chen', fields: {} },
    { id: 'character_mara', kind: 'characters', name: 'Mara', fields: {} },
    { id: 'character_mara_young', kind: 'characters', name: 'Young Mara', fields: { identity_of: 'character_mara' } },
  ];
  const { canonOf } = foldSameAs(nodes, []);
  assert.equal(canonOf('character_julie'), 'character_julie', 'two Julies -> ambiguous, never folds');
  assert.equal(canonOf('character_mara'), 'character_mara', 'identity_of / variant never folds');
});

test('a place that merged a parent inside itself is still a place: it gets its pictures, and its room reuses them', async () => {
  const store = createStore({}, { log: () => {} });
  const P = 'project_parent_loop', W = 'workspace_main';
  await store.insert('sa_projects', { id: P, name: 'x' });
  for (const n of [
    { id: 'location_hall', kind: 'locations', name: 'the hall', fields: {} },
    { id: 'location_hall_short', kind: 'locations', name: 'hall', fields: { parent: 'location_chamber', ...same('location_hall') } },
    { id: 'location_chamber', kind: 'locations', name: 'chamber', fields: { parent: 'location_hall' } },
    { id: 'location_cellar', kind: 'locations', name: 'cellar', fields: { parent: 'location_hall' } },
  ]) await store.insert('sa_nodes', { project_id: P, level: 4, version: 1, media: [], time_points: [], ...n });
  const rows = [
    { id: 'time_point_0001', order: 1, text: 'One.', location: 'location_hall', cast: [], props: [] },
    { id: 'time_point_0002', order: 2, text: 'Two.', location: 'location_chamber', cast: [], props: [] },
  ];
  for (const r of rows) await store.insert('sa_time_points', { project_id: P, media: [], dialogue: [], ...r });
  await store.insert('sa_workspaces', { project_id: P, id: W, name: 'Main', output: 'film', time_points: rows.map(r => r.id), media: {} });
  const places = (await requiredMedia(store, P, W)).filter(i => String(i.slot).startsWith('location_'));
  assert.deepEqual(places.map(i => i.node + ':' + i.slot), ['location_hall:location_draft', 'location_hall:location_icon', 'location_hall:location_final']);
});

test('a parent loop breaks at the parent a member lent, and with none lent at the earliest listed', () => {
  const lent = foldSameAs([
    { id: 'a', kind: 'locations', fields: {} },
    { id: 'b', kind: 'locations', fields: { parent: 'c', ...same('a') } },
    { id: 'c', kind: 'locations', fields: { parent: 'a' } },
  ]).nodes;
  assert.equal(lent.find(n => n.id === 'a').fields.parent, undefined);
  assert.equal(lent.find(n => n.id === 'c').fields.parent, 'a');
  const own = foldSameAs([
    { id: 'x', kind: 'locations', fields: { parent: 'y' } },
    { id: 'y', kind: 'locations', fields: { parent: 'x' } },
  ]).nodes;
  assert.equal(own.find(n => n.id === 'x').fields.parent, undefined);
  assert.equal(own.find(n => n.id === 'y').fields.parent, 'x');
  const fine = foldSameAs([
    { id: 'top', kind: 'locations', fields: {} },
    { id: 'mid', kind: 'locations', fields: { parent: 'top' } },
    { id: 'low', kind: 'locations', fields: { parent: 'mid' } },
  ]).nodes;
  assert.equal(fine.find(n => n.id === 'low').fields.parent, 'mid');
  assert.equal(fine.find(n => n.id === 'mid').fields.parent, 'top');
});

test('workspace_nodes: the canonical nodes on a workspace, with its time points, for a rebuild to look through', async () => {
  const store = createStore({}, { log: () => {} });
  const P = 'project_nodes', W = 'workspace_main';
  await store.insert('sa_projects', { id: P, name: 'x' });
  for (const n of [
    { id: 'location_hall', kind: 'locations', name: 'the hall', fields: {} },
    { id: 'location_hall_short', kind: 'locations', name: 'hall', fields: same('location_hall') },
    { id: 'location_far', kind: 'locations', name: 'far away', fields: {} },
    { id: 'character_ora', kind: 'characters', name: 'Ora', fields: {} },
    { id: 'character_ora_short', kind: 'characters', name: 'O', fields: same('character_ora') },
    { id: 'character_off', kind: 'characters', name: 'Off', fields: {} },
    { id: 'prop_cup', kind: 'props', name: 'cup', fields: {} },
  ]) await store.insert('sa_nodes', { project_id: P, level: 4, version: 1, media: [], time_points: [], ...n });
  await store.insert('sa_time_points', { project_id: P, media: [], dialogue: [], id: 'time_point_0001', order: 1, text: 'One.', location: 'location_hall_short', cast: ['character_ora_short'], props: ['prop_cup'] });
  await store.insert('sa_time_points', { project_id: P, media: [], dialogue: [], id: 'time_point_0002', order: 2, text: 'Two.', location: 'location_far', cast: ['character_off'], props: [] });
  await store.insert('sa_workspaces', { project_id: P, id: W, name: 'Main', output: 'film', time_points: ['time_point_0001'], media: {} });
  const { nodes, time_points } = await workspaceNodes(store, P, W);
  assert.deepEqual(nodes.sort(), ['character_ora', 'location_hall', 'prop_cup']);
  assert.deepEqual(time_points, ['time_point_0001']);
});
