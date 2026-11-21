// WP2 producer side (spec 2026-11-09): a structured frame_manifest per time point, served from /internal/board_inputs (boardInputs)
// and from an MCP read (story_atom_projects action frame_manifest), editable by the agent through the time point form.
import test from 'node:test';
import assert from 'node:assert/strict';
import { projectWithTimePoints } from '../helpers/project.mjs';
import { boardInputs } from '../../service/sa/media-inputs.mjs';
import { callTool } from '../../service/sa/tools.mjs';

const tp = n => `time_point_000${n}`;
async function fixture() {
  const x = await projectWithTimePoints(4);
  const P = x.project_id;
  const add = (id, kind, name, time_points, fields = {}) => x.store.insert('sa_nodes', { project_id: P, id, kind, level: 4, version: 1, name, media: [], fields, time_points });
  await add('location_side_street', 'locations', 'Side Street', [tp(1), tp(2), tp(3), tp(4)]);
  await add('character_julie_hart', 'characters', 'Julie Hart', [tp(4)]);
  await add('character_officer_reed', 'characters', 'Officer Reed', [tp(1), tp(2), tp(3)], { persona_of: 'character_julie_hart', _semantic_relations: [{ relation: 'persona_of', target: 'character_julie_hart', time_points: [tp(1), tp(2), tp(3)], physical: 'transformed', revealed_at: tp(3) }] });
  await add('character_evan_mercer', 'characters', 'Evan Mercer', [tp(1), tp(2), tp(3), tp(4)]);
  await add('wardrobe_officer_reed_traffic_stop', 'wardrobe', 'Officer Reed: traffic stop', [tp(1), tp(2), tp(3)], { worn_by: ['character_officer_reed'], appearance: 'police uniform' });
  await add('prop_license', 'props', 'license', [tp(2)]);
  await add('state_evan_nervous', 'state', 'Evan: sweating', [tp(1)], { of_node: 'character_evan_mercer', differences: 'sweating', confirmed: true });
  await add('information_scene_staging_time_point_0001', 'information', 'scene staging', [tp(1), tp(2)], { staging: {
    [tp(1)]: { place: 'location_side_street', shot: 'medium', angle: 'eye level', visible_cast: [{ id: 'character_officer_reed', screen_position: 'right, midground', facing: 'toward camera', posture: 'standing', lip_sync: true }], referenced_cast: [], props: [] },
    [tp(2)]: { place: 'location_side_street', shot: 'close-up', angle: 'low', visible_cast: [{ id: 'character_evan_mercer', screen_position: 'center, foreground', facing: 'left', posture: 'seated', lip_sync: false }], props: ['license'] },
  } });
  for (const [n, cast, props] of [[1, ['character_officer_reed', 'character_evan_mercer'], []], [2, ['character_officer_reed', 'character_evan_mercer'], ['prop_license']], [3, ['character_officer_reed'], []], [4, ['character_julie_hart', 'character_evan_mercer'], []]])
    await x.store.update('sa_time_points', { project_id: P, id: tp(n) }, { location: 'location_side_street', cast, props, text: `moment ${n}` });
  await x.store.insert('sa_workspaces', { project_id: P, id: 'workspace_wp2', name: 'Main', output: 'film', time_points: [1, 2, 3, 4].map(tp), media: {} });
  return { ...x, P };
}

test('WP2: board inputs carry a structured frame_manifest per time point from the staging (performer, wardrobe, states, position)', async () => {
  const x = await fixture();
  const b = await boardInputs(x.store, { project_id: x.P, workspace_id: 'workspace_wp2', time_point: tp(1) });
  const m1 = b.time_points.find(t => t.time_point === tp(1)).frame_manifest;
  assert.equal(m1.source, 'staging');
  assert.deepEqual(m1.place, { node: 'location_side_street', room: null });
  assert.deepEqual(m1.camera, { shot: 'medium', angle: 'eye level', pose: null });
  assert.deepEqual(m1.visible, [{ node: 'character_officer_reed', performer: 'character_julie_hart', wardrobe: 'wardrobe_officer_reed_traffic_stop', states: [],
    screen_position: 'right, midground', facing: 'toward camera', posture: 'standing', coverage: null, occluded: null, speaking: true }]);
  assert.deepEqual(m1.present_not_visible, ['character_evan_mercer'], 'on the time point but not in the picture');
  assert.ok(!m1.visible.some(v => v.node === 'character_evan_mercer'));
  const m2 = b.time_points.find(t => t.time_point === tp(2)).frame_manifest;
  assert.deepEqual(m2.visible.map(v => v.node), ['character_evan_mercer']);
  assert.deepEqual(m2.props_visible, ['prop_license'], 'a staging prop name resolves to the prop on the time point');
  const m3 = b.time_points.find(t => t.time_point === tp(3)).frame_manifest;
  assert.equal(m3.source, 'time_point', 'no staging: the cast list, positions unknown');
  assert.deepEqual(m3.visible.map(v => [v.node, v.screen_position]), [['character_officer_reed', null]]);
});

test('WP2: the agent edits a frame through the time point form (source agent); unknown ids land in notes; null goes back to the staging', async () => {
  const x = await fixture();
  const change = forms => callTool({ store: x.store }, x.user.id, 'story_atom_change', { project_id: x.P, forms });
  const r = await change({ time_point: [{ time_point: tp(1), frame_manifest: {
    camera: { shot: 'wide', angle: 'eye level' },
    visible: [{ node: 'character_evan_mercer', screen_position: 'left', speaking: false }, { node: 'character_nobody', screen_position: 'right' }],
    present_not_visible: ['character_officer_reed'],
  } }] });
  assert.deepEqual(r.rejected, []);
  const read = async () => (await callTool({ store: x.store }, x.user.id, 'story_atom_projects', { action: 'frame_manifest', project_id: x.P, time_point: tp(1) })).frame_manifests[0];
  const m = await read();
  assert.equal(m.source, 'agent');
  assert.deepEqual(m.visible.map(v => v.node), ['character_evan_mercer'], 'only graph nodes become visible entries');
  assert.deepEqual(m.present_not_visible, ['character_officer_reed']);
  assert.equal(m.camera.shot, 'wide');
  const b = await boardInputs(x.store, { project_id: x.P, workspace_id: 'workspace_wp2', time_point: tp(1) });
  assert.equal(b.time_points.find(t => t.time_point === tp(1)).frame_manifest.source, 'agent', 'board inputs use the agent manifest for that frame');
  assert.equal(b.time_points.find(t => t.time_point === tp(2)).frame_manifest.source, 'staging', 'other frames keep theirs');
  const tpRow = await x.store.get('sa_time_points', { project_id: x.P, id: tp(1) });
  assert.equal(tpRow.frame_manifest.source, 'agent');
  const notes = (await x.store.list('sa_nodes', { project_id: x.P })).map(n => n.fields?.notes ?? '').join('\n');
  assert.match(notes, /character_nobody/, 'the unknown entry is kept as text, not refused');
  // a spatial render's manifest is stored the same way with source spatial and replaces the staging for that frame
  await change({ time_point: [{ time_point: tp(2), frame_manifest: { source: 'spatial', visible: [{ node: 'character_evan_mercer', screen_position: 'center', occluded: 0.1 }] } }] });
  const sp = (await callTool({ store: x.store }, x.user.id, 'story_atom_projects', { action: 'frame_manifest', project_id: x.P, time_point: tp(2) })).frame_manifests[0];
  assert.equal(sp.source, 'spatial'); assert.equal(sp.visible[0].occluded, 0.1);
  await change({ time_point: [{ time_point: tp(1), frame_manifest: null }] });
  assert.equal((await read()).source, 'staging', 'clearing it goes back to the staging');
});

test('WP2: the MCP read serves a span of manifests (at most 12)', async () => {
  const x = await fixture();
  const r = await callTool({ store: x.store }, x.user.id, 'story_atom_projects', { action: 'frame_manifest', project_id: x.P, from: tp(1), to: tp(4) });
  assert.deepEqual(r.frame_manifests.map(m => m.time_point), [1, 2, 3, 4].map(tp));
  await assert.rejects(callTool({ store: x.store }, x.user.id, 'story_atom_projects', { action: 'frame_manifest', project_id: x.P, from: 'time_point_0001', to: 'time_point_0099' }), /NO_SUCH_TIME_POINT/);
  const m4 = r.frame_manifests[3];
  assert.deepEqual(m4.visible.map(v => v.node).sort(), ['character_evan_mercer', 'character_julie_hart']);
});
