import test from 'node:test';
import assert from 'node:assert/strict';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createUser, createProject, storyConfirmed } from '../../service/sa/projects.mjs';
import { callTool } from '../../service/sa/tools.mjs';

test('Direct Agent Graph Lane: LLM authors beats, nodes, states, and semantic relations directly via story_atom_change on an empty project, inserts/reorders/deletes beats, and confirms story immediately', async () => {
  const store = createMemoryStore();
  const user = await createUser(store, { name: 'Agent' });
  const project = await createProject(store, { owner_id: user.id, name: 'Direct Comic' });
  const project_id = project.id;
  const ctx = { store };

  // 1. Author time points, characters, locations, props, states, and semantic relations in one story_atom_change call
  const r1 = await callTool(ctx, user.id, 'story_atom_change', {
    project_id,
    forms: {
      locations: [
        { name: 'Neon Alley', interior_exterior: 'exterior', appearance: 'Rain-slicked cyberpunk alley', time_points: ['time_point_0001', 'time_point_0002'] },
      ],
      characters: [
        { name: 'Kael', appearance: 'Cybernetic courier in a weathered trenchcoat', time_points: ['time_point_0001', 'time_point_0002'] },
      ],
      props: [
        { name: 'Data Case', appearance: 'Glowing titanium briefcase', owner: 'Kael', time_points: ['time_point_0001', 'time_point_0002'] },
      ],
      time_point: [
        { time_point: 'time_point_0001', text: 'Kael steps into the rain-slicked Neon Alley.', location: 'Neon Alley', cast: ['Kael'], props: ['Data Case'], action: 'Kael steps into the rain-slicked Neon Alley.', time_of_day: 'night' },
        { time_point: 'time_point_0002', text: 'Kael checks the glowing Data Case.', location: 'Neon Alley', cast: ['Kael'], props: ['Data Case'], action: 'Kael checks the glowing Data Case.', dialogue: [{ line: 'Almost there.', speaker: 'Kael', delivery: 'on_camera' }] },
      ],
      state: [
        { of_node: 'character_kael', differences: 'visor lifted, coat drenched', time_points: ['time_point_0002'] },
      ],
      semantic_relation: [
        { node: 'prop_data_case', relation: 'held_by', target: 'character_kael', time_points: ['time_point_0001', 'time_point_0002'] },
      ],
    },
  });

  assert.equal(r1.rejected.length, 0);
  const tps1 = await store.list('sa_time_points', { project_id }, { order: 'order.asc' });
  assert.deepEqual(tps1.map(t => t.id), ['time_point_0001', 'time_point_0002']);
  assert.equal(tps1[0].location, 'location_neon_alley');
  assert.deepEqual(tps1[0].cast, ['character_kael']);
  assert.deepEqual(tps1[0].props, ['prop_data_case']);

  // 2. Insert a beat between time_point_0001 and time_point_0002 via after_time_point
  const r2 = await callTool(ctx, user.id, 'story_atom_change', {
    project_id,
    forms: {
      time_point: [
        { after_time_point: 'time_point_0001', text: 'A drone sweeps a searchlight down the alley.', location: 'location_neon_alley', cast: ['character_kael'], action: 'A drone sweeps a searchlight down the alley.' },
      ],
    },
  });
  assert.equal(r2.rejected.length, 0);
  const insertedId = r2.written_entries.find(w => w.kind === 'time_point')?.time_point;
  assert.equal(insertedId, 'time_point_0001_01');
  const tps2 = await store.list('sa_time_points', { project_id }, { order: 'order.asc' });
  assert.deepEqual(tps2.map(t => t.id), ['time_point_0001', 'time_point_0001_01', 'time_point_0002']);

  // 3. Delete the inserted beat via delete: true
  await callTool(ctx, user.id, 'story_atom_change', {
    project_id,
    forms: {
      time_point: [{ time_point: 'time_point_0001_01', delete: true }],
    },
  });
  const tps3 = await store.list('sa_time_points', { project_id }, { order: 'order.asc' });
  assert.deepEqual(tps3.map(t => t.id), ['time_point_0001', 'time_point_0002']);

  // 4. Confirm the story immediately without running pregraph
  const confirmed = await callTool(ctx, user.id, 'story_atom_projects', { action: 'confirm_story', project_id });
  assert.equal(confirmed.story_confirmed, true);
  assert.equal(storyConfirmed(await store.get('sa_projects', { id: project_id })), true);

  // 5. High-level graph ops (rename, fold, link, unlink, move, place) work directly via story_atom_change op
  const ren = await callTool(ctx, user.id, 'story_atom_change', {
    project_id,
    op: 'rename',
    node: 'character_kael',
    name: 'Kael Vance',
  });
  assert.deepEqual(ren.done, ['It is now called Kael Vance.']);
  assert.deepEqual(ren.not_done, []);

  // Create a duplicate character and fold it into Kael Vance
  await callTool(ctx, user.id, 'story_atom_change', {
    project_id,
    forms: { characters: [{ name: 'The Courier', age: '29', time_points: ['time_point_0002'] }] },
  });
  const previewFold = await callTool(ctx, user.id, 'story_atom_change', {
    project_id,
    op: 'fold',
    node: 'character_the_courier',
    target: 'character_kael',
    confirm: false,
  });
  assert.match(previewFold.plan, /will be folded into Kael Vance/);
  const appliedFold = await callTool(ctx, user.id, 'story_atom_change', {
    project_id,
    op: 'fold',
    node: 'character_the_courier',
    target: 'character_kael',
    confirm: true,
  });
  assert.deepEqual(appliedFold.not_done, []);
  const kaelRead = await callTool(ctx, user.id, 'story_atom_node', { project_id, node: 'character_kael' });
  assert.equal(kaelRead.node.fields.age, '29');

  // 6. Direct staging & lane on time_point + wardrobe/state graph ops + wardrobe->cast_state chaining
  await callTool(ctx, user.id, 'story_atom_change', {
    project_id,
    forms: {
      wardrobe: [{ name: 'Tactical Armor', appearance: 'Matte black carbon-fiber armor', time_points: ['time_point_0001'] }],
      time_point: [
        { time_point: 'time_point_0001', staging: 'Low-angle tracking shot through neon mist', lane: 'parallel_heist' },
        { time_point: 'time_point_0002', staging: 'Extreme close-up on Kael eyes', lane: 'main' },
      ],
    },
  });
  const linkWorn = await callTool(ctx, user.id, 'story_atom_change', {
    project_id,
    op: 'link',
    relation: 'worn_by',
    node: 'wardrobe_tactical_armor',
    target: 'character_kael',
  });
  assert.deepEqual(linkWorn.not_done, []);
  const linkWardrobeTp = await callTool(ctx, user.id, 'story_atom_change', {
    project_id,
    op: 'link',
    relation: 'present_at',
    node: 'wardrobe_tactical_armor',
    time_point: 'time_point_0002',
  });
  assert.deepEqual(linkWardrobeTp.not_done, []);

  // Confirm the state on Kael at time_point_0002 and verify requiredMedia chains cast_state off wardrobe_tactical_armor
  await callTool(ctx, user.id, 'story_atom_states', {
    project_id,
    action: 'confirm',
    states: ['state_character_kael_1'],
  });
  const ws = await callTool(ctx, user.id, 'story_atom_workspace', {
    project_id,
    action: 'create',
    name: 'Cut',
    output: 'trailer',
  });
  const { requiredMedia } = await import('../../service/sa/media.mjs');
  const { boardInputs } = await import('../../service/sa/media-inputs.mjs');
  const req = await requiredMedia(store, project_id, ws.id);
  const stateItem = req.find(i => i.node === 'state_character_kael_1');
  assert.equal(stateItem?.parent, 'wardrobe_tactical_armor');
  assert.equal(stateItem?.wardrobe_node, 'wardrobe_tactical_armor');

  const bi = await boardInputs(store, { project_id, workspace_id: ws.id, time_point: 'time_point_0001' });
  assert.equal(bi.time_points[0].staging, 'Low-angle tracking shot through neon mist');
  assert.equal(bi.time_points[0].lane, 'parallel_heist');
  assert.equal(bi.time_points[1].lane, 'main');
  assert.equal(bi.time_points[0].duration_seconds, undefined);
});
