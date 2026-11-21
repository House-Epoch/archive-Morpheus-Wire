// SCHEMA DRIFT: every row field the code writes must be a column some migration creates. The in-memory store takes any
// field, so a missing column passes every other test and fails only on the live database (2026-11-10: time-point rows
// carried `lane` and `staging` with no migration; every batch was rejected and new graphs stayed persistence_pending).
// Real write paths run through the commit store over a memory base that checks each write against supabase/migrations.
import test from 'node:test';
import assert from 'node:assert/strict';
import { callTool } from '../../service/sa/tools.mjs';
import { settled } from '../../service/sa/runs.mjs';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createCommitStore } from '../../service/sa/store/commit.mjs';
import { TABLES } from '../../service/sa/store/tables.mjs';
import { createUser, createProject } from '../../service/sa/projects.mjs';
import { SCRIPT, fakeModel } from '../helpers/hybrid_fake.mjs';
import { migrationSchema, strictStore } from '../helpers/schema.mjs';

// KNOWN DRIFT: fields the code writes today that no migration creates. Each is a live gap of the same class as the
// incident above; it is listed here so the suite stays green while the gap stays visible. Add the migration, then delete
// the entry (a listed column that is no longer reported fails the last test below). Never add an entry to hide a new one.
const KNOWN_DRIFT = [
  'sa_projects.story_confirmed_at',   // service/sa/projects.mjs markStoryConfirmed (story_atom_projects action confirm_story)
];

const LANE_MIGRATION = '20261110000100_time_point_lane_staging.sql';
const label = v => `${v.table}.${v.column}`;
// The violations that are not on the known list, as "table.column (method)".
const unexpected = violations => violations.filter(v => !KNOWN_DRIFT.includes(label(v))).map(v => `${label(v)} (${v.method})`);
const once = fn => { let p; return () => (p ??= fn()); };   // each write path runs once, whichever tests ask for it

function stores(schema = migrationSchema()) {
  const base = strictStore(createMemoryStore(), schema);
  return { base, store: createCommitStore({ base }) };
}

// Direct authoring through the tools: a time point with every documented field, node forms, a state, a semantic
// relation, a workspace and a flag. Returns the violations once the applier has written everything to the base.
async function author(schema) {
  const { base, store } = stores(schema);
  const user = (await createUser(store, { name: 'Drift' })).id;
  const project_id = (await createProject(store, { owner_id: user, name: 'Drift Direct' })).id;
  const ctx = { store };
  const tool = (name, args) => callTool(ctx, user, name, { project_id, ...args });
  const at = ['time_point_0001', 'time_point_0002'];
  const first = await tool('story_atom_change', { forms: {
    locations: [{ name: 'Neon Alley', interior_exterior: 'exterior', appearance: 'Rain-slicked alley', time_points: at }],
    characters: [{ name: 'Kael', appearance: 'Courier in a weathered trenchcoat', time_points: at }],
    props: [{ name: 'Data Case', appearance: 'Glowing titanium briefcase', owner: 'Kael', time_points: at }],
    wardrobe: [{ name: 'Tactical Armor', appearance: 'Matte black armor', time_points: at }],
    time_point: [
      { time_point: at[0], text: 'Kael steps into the alley.', location: 'Neon Alley', cast: ['Kael'], props: ['Data Case'], action: 'Kael steps into the alley.',
        time_of_day: 'night', staging: 'Low-angle tracking shot', lane: 'main', delivery: 'on_camera', dialogue: [{ line: 'Almost there.', speaker: 'Kael', delivery: 'voiceover' }] },
      { time_point: at[1], text: 'Kael checks the case.', location: 'Neon Alley', cast: ['Kael'], props: ['Data Case'], action: 'Kael checks the case.', lane: 'parallel_heist' },
    ],
    state: [{ of_node: 'character_kael', differences: 'visor lifted, coat drenched', time_points: [at[1]] }],
    semantic_relation: [{ node: 'prop_data_case', relation: 'held_by', target: 'character_kael', time_points: at }],
  } });
  assert.deepEqual(first.rejected, []);
  // a known time point: the patch path, with the frame manifest and an inserted, then deleted, time point
  const second = await tool('story_atom_change', { forms: { time_point: [
    { time_point: at[0], staging: 'Extreme close-up', lane: 'flashback', time_of_day: 'dawn',
      frame_manifest: { camera: { shot: 'wide', angle: 'eye level' }, visible: [{ node: 'character_kael', screen_position: 'left', speaking: true }], props_visible: ['prop_data_case'] } },
    { after_time_point: at[0], text: 'A drone sweeps the alley.', location: 'location_neon_alley', cast: ['character_kael'], action: 'A drone sweeps the alley.' },
  ] } });
  assert.deepEqual(second.rejected, []);
  await tool('story_atom_change', { forms: { time_point: [{ time_point: 'time_point_0001_01', delete: true }] } });
  await tool('story_atom_change', { op: 'rename', node: 'character_kael', name: 'Kael Vance' });
  await tool('story_atom_states', { action: 'confirm', states: ['state_character_kael_1'] });
  await tool('story_atom_workspace', { action: 'create', name: 'Cut', output: 'trailer', aspect_ratio: '16:9' });
  const raised = await tool('story_atom_flags', { entries: [{ kind: 'other', node: 'character_kael', message: 'Check the coat colour.' }] });
  const flag = (await store.list('sa_flags', { project_id })).at(-1);
  assert.ok(flag, JSON.stringify(raised.form));
  await tool('story_atom_flags', { entries: [{ flag: flag.id, status: 'resolved' }] });
  await tool('story_atom_projects', { action: 'confirm_story' });

  await store.flush();
  const row = await base.get('sa_time_points', { project_id, id: at[0] });
  assert.equal(row.lane, 'flashback', 'the applier wrote the time point to the base');
  assert.equal(row.staging, 'Extreme close-up');
  assert.equal(row.frame_manifest.source, 'agent');
  assert.equal(row.dialogue.length, 1);
  assert.ok((await base.list('sa_workspaces', { project_id })).length >= 1);
  return base.violations;
}

test('the migrations parse to the tables the store knows, with quoted, added and renamed columns', () => {
  const schema = migrationSchema();
  for (const table of Object.keys(TABLES)) assert.ok(schema[table]?.size, `no migration creates ${table}`);
  for (const c of ['project_id', 'id', 'order', 'cast', 'source_span', 'media', 'frame_review', 'frame_manifest', 'lane', 'staging']) assert.ok(schema.sa_time_points.has(c), `sa_time_points.${c}`);
  for (const c of ['aspect_ratio', 'arrangement', 'overrides', 'press_drafts']) assert.ok(schema.sa_workspaces.has(c), `sa_workspaces.${c}`);
  assert.ok(schema.sa_flags.has('node') && !schema.sa_flags.has('target'), 'rename column target to node');
  assert.ok(!schema.sa_time_points.has('primary') && !schema.sa_edges.has('foreign') && !schema.sa_edges.has('check'), 'constraint lines are not columns');
});

// The hybrid build end to end through the tools (ingest, build, forced enrichment), with only the model faked.
async function build() {
  const { base, store } = stores();
  const user = (await createUser(store, { name: 'Drift E2E' })).id;
  const config = { build: 'hybrid', provider: 'openai', openaiKey: 'fixture-only', stage1Batch: 1, stage1Retries: 0, waitPollMs: 5, callModel: fakeModel([]) };
  const ctx = { store, deps: { pregraphConfig: config } };
  const run = async (name, args) => {
    const started = await callTool(ctx, user, name, args);
    await settled(started.run);
    const done = await callTool(ctx, user, 'story_atom_run', { run: started.run });
    assert.equal(done.status, 'done', JSON.stringify(done.error ?? null));
    return { ...started, ...done };
  };
  const { project_id } = await run('story_atom_start', { name: 'Julie drift', text: SCRIPT.slice(0, 4200) });
  const built = await run('story_atom_pregraph_start', { project_id });
  assert.equal(built.result.failed, 0, JSON.stringify(built.result.failed_calls));
  await run('story_atom_enrich_start', { project_id, force: true });

  await store.flush();
  assert.ok((await base.list('sa_nodes', { project_id })).length > 30, 'the applier wrote the graph to the base');
  assert.ok((await base.list('sa_time_points', { project_id })).some(t => t.lane), 'time points carry their lane');
  assert.equal((await callTool(ctx, user, 'story_atom_graph_readback', { project_id })).status, 'saved');
  return base.violations;
}
const authored = once(() => author()), built = once(build);

test('direct authoring through story_atom_change writes only fields the migrations create', async () => {
  assert.deepEqual(unexpected(await authored()), []);
});

test('self-check: without the lane and staging migration the same writes are reported (the 2026-11-10 incident)', async () => {
  const violations = await author(migrationSchema({ exclude: f => f === LANE_MIGRATION }));
  assert.ok(violations.some(v => v.table === 'sa_time_points' && v.column === 'lane' && v.method === 'bulkUpsert'), JSON.stringify(violations));
  assert.ok(violations.some(v => v.table === 'sa_time_points' && v.column === 'staging'), JSON.stringify(violations));
});

test('the hybrid build end to end writes only fields the migrations create', async () => {
  assert.deepEqual(unexpected(await built()), []);
});

test('every known drift entry is still a gap (delete an entry once its migration exists)', async () => {
  const reported = [...await authored(), ...await built()].map(label);
  assert.deepEqual(KNOWN_DRIFT.filter(c => !reported.includes(c)), []);
});
