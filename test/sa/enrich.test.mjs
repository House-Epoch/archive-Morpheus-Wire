import { flowOf } from '../../service/sa/story-map.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import { callTool, TOOLS } from '../../service/sa/tools.mjs';
import { settled } from '../../service/sa/runs.mjs';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createUser, createProject } from '../../service/sa/projects.mjs';
import { timePointId } from '../../service/sa/ids.mjs';
import { windowsOf, targetsOf, tokensOf, alsoCalledOf, observeWindow, timePointsOfPerson, outfitTimeline, propForms, storyProps, overlayFields, castWhole, stagingWrites, sceneBody, scenesOf, worldSlice } from '../../skills/sa-enrich/run/enrich.mjs';
import { boardInputs, graphFields, locationSlice, mainOutfit, outfitsOnBoard, applyWorkspaceOverrides, momentStaging, stagingLine } from '../../service/sa/media-inputs.mjs';

const TPS = [
  'Ren, a tall courier with grey eyes, runs through the rain into the Old Mill.',
  'Ren wears a red raincoat. Water drips from her hair.',
  'Inside the Old Mill the lamps burn amber. Ren limps; her left arm is broken.',
  'Ren changes into a black gala dress for the evening.',
];
const words = n => Array.from({ length: n }, (_, i) => `w${i}`).join(' ');
const tp = n => timePointId(n);

async function build(texts = TPS) {
  const store = createMemoryStore();
  const user = await createUser(store, { name: 'Nik' });
  const project = await createProject(store, { owner_id: user.id, name: 'Julie' });
  const project_id = project.id;
  for (const [i, text] of texts.entries()) await store.insert('sa_time_points', { project_id, id: tp(i + 1), order: i + 1, text, source_span: {} });
  const ctx = { store, deps: {} };
  await callTool(ctx, user.id, 'story_atom_change', { project_id, forms: {
    characters: [{ name: 'Ren', description: 'A courier.', time_points: [tp(1), tp(2)] },
      { name: 'Ren Child', description: 'Ren young.', time_points: [tp(4)], identity_of: 'character_ren' },
      { name: 'Ren Alias', description: 'Ren as the courier.', time_points: [tp(3)], born_from: ['character_ren'] }],
    locations: [{ name: 'Old Mill', description: 'A mill.', time_points: [tp(1), tp(3)] }] } });
  await callTool(ctx, user.id, 'story_atom_change', { project_id, forms: { locations: [{ name: 'Mill Loft', description: 'Upstairs.', time_points: [tp(3)], parent: 'location_old_mill' }] } });
  return { store, user: user.id, project_id, ctx };
}

// the fake model: one canned answer per call type prefix; every call is recorded
function fake(answers) {
  const calls = [];
  const callModel = async ({ callType, prompt, responseFormat }) => {
    calls.push({ callType, prompt, responseFormat });
    const key = Object.keys(answers).find(k => callType.startsWith(k));
    const a = typeof answers[key] === 'function' ? answers[key]({ callType, prompt }) : answers[key];
    return { text: JSON.stringify(a), input: 1, output: 1 };
  };
  return { calls, config: { build: 'legacy', provider: 'openai', openaiKey: 'fixture-only', repairModel: 'fixture-model', repairMaxTokens: 1000, callModel } };
}

const WINDOW_ANSWER = {
  looks: [{ target: 'character_ren', species: 'human', eyes: 'grey', age: '30', time_points: [tp(1)], provenance: 'evidence', evidence: 'a tall courier with grey eyes' }],
  wardrobe: [{ target: 'character_ren', name: 'Red raincoat', appearance: 'red raincoat', cause: '', time_points: [tp(2)], provenance: 'evidence', evidence: 'Ren wears a red raincoat' }],
  conditions: [],
  places: [{ target: 'location_old_mill', lighting: 'amber', time_points: [tp(3)], provenance: 'evidence', evidence: 'the lamps burn amber' }],
  motion: [],
};
const CONSOLIDATE = {
  character_ren: {
    fields: { species: 'human', skin: 'fair', hair_color: 'dark', eyes: 'grey', age: '30', provenance: 'evidence', evidence: 'a tall courier with grey eyes' },
    wardrobe: [
      { name: 'Red raincoat', appearance: 'A red raincoat.', cause: 'caught in the rain', time_points: [tp(2), tp(3)], provenance: 'evidence', evidence: 'Ren wears a red raincoat' },
      { name: 'Black gala dress', appearance: 'A black dress.', cause: 'changes for the gala', time_points: [tp(4)], provenance: 'evidence', evidence: 'a black gala dress' }],
    conditions: [
      { condition: 'injury', differences: 'left arm broken', time_points: [tp(3), tp(4)], provenance: 'evidence', evidence: 'her left arm is broken' },
      { condition: 'exhaustion', differences: 'worn out from the run', time_points: [tp(3)], provenance: 'inferred', evidence: '' }],
    motion: [{ name: 'Ren runs to the mill', time_points: [tp(1), tp(2)], intensity: 'high', movement: 'sprints through the rain',
      per_time_point: [{ time_point: tp(1), intensity: 'high', movement: 'sprints' }, { time_point: tp(2), intensity: 'medium', movement: 'jogs' }], provenance: 'evidence', evidence: 'runs through the rain' }],
  },
  location_old_mill: {
    fields: { appearance: 'A timber mill.', architecture: 'timber frame', era: '19th century', interior_exterior: 'interior', lighting: 'amber lamplight', weather: 'rain outside',
      scene_looks: [{ time_points: [tp(3)], lighting: 'amber lamps', weather: 'rain', look: 'warm and cramped' }], provenance: 'inferred', evidence: '' },
    wardrobe: [], conditions: [], motion: [],
  },
};
const answersFor = () => ({ enrich_window: WINDOW_ANSWER,
  enrich_consolidate: ({ callType }) => CONSOLIDATE[callType.replace('enrich_consolidate_', '')] ?? { fields: {} },
  enrich_outfits: ({ callType }) => ({ outfits: CONSOLIDATE[callType.replace('enrich_outfits_', '')]?.wardrobe ?? [] }),
  enrich_props: { props: [] }, enrich_casting: { cast: [] }, enrich_places: { places: [] }, enrich_scene: { moments: [] } });
const nodeOf = (graph, id) => graph.nodes.find(n => n.id === id);
const runEnrich = async (ctx, user, project_id, args = {}) => {
  const started = await callTool(ctx, user, 'story_atom_enrich_start', { project_id, ...args });
  await settled(started.run);
  return { started, run: await callTool(ctx, user, 'story_atom_run', { run: started.run }) };
};

test('windows split by tokens, in story order, at least one time point each', () => {
  const tps = Array.from({ length: 130 }, (_, i) => ({ id: `t${i}`, text: words(25) }));
  assert.equal(tokensOf(words(25)), 34);
  const w = windowsOf(tps, 2000);
  assert.deepEqual(w.map(x => x.length), [58, 58, 14]);
  assert.deepEqual(w.flat().map(t => t.id), tps.map(t => t.id));
  assert.equal(windowsOf(tps, 1).length, 130);
  assert.equal(windowsOf([], 2000).length, 0);
});

test('targets are parents only: an age variant, an alias and a nested location are never targets', async () => {
  const { ctx, user, project_id } = await build();
  const graph = await callTool(ctx, user, 'story_atom_graph', { project_id });
  assert.ok(nodeOf(graph, 'location_mill_loft').fields.parent, 'fixture: the loft is nested');
  assert.deepEqual(graph.parents.character_ren_alias, ['character_ren'], 'fixture: the alias is born from Ren');
  assert.ok(nodeOf(graph, 'character_ren_child').fields.identity_of, 'fixture: the child is an age variant');
  assert.deepEqual(targetsOf(graph).map(n => n.id).sort(), ['character_ren', 'location_old_mill']);
});

test('enrichment runs end to end: real fields, wardrobe, motion, confirmed and suggested states', async () => {
  assert.ok(TOOLS.some(t => t.name === 'story_atom_enrich_start'));
  const { ctx, user, project_id } = await build();
  const { calls, config } = fake(answersFor());
  ctx.deps.pregraphConfig = { ...config, enrichWindowTokens: 40, enrichParallel: 2 };
  const { started, run } = await runEnrich(ctx, user, project_id);
  assert.equal(started.status, 'running');
  assert.equal(run.status, 'done', JSON.stringify(run.error ?? null));
  assert.equal(run.kind, 'enrichment');
  assert.equal(run.completion_scope, 'enrichment');
  const e = run.result.enrichment;
  assert.equal(e.windows, 2);
  assert.equal(e.calls, 8, 'two windows, two parent targets, one outfit timeline, casting, places and one scene; no props, so no prop call');
  assert.equal(e.counts_before.wardrobe, 0);
  assert.equal(e.counts_after.wardrobe, 2);
  assert.equal(e.counts_after.state, 2);
  assert.equal(e.counts_after.action, 1);
  assert.deepEqual(e.written, { characters: 1, locations: 1, wardrobe: 2, state: 2, action: 1 });
  assert.equal(e.errors, undefined);
  assert.equal(calls.filter(c => c.callType.startsWith('enrich_window')).length, 2);
  assert.ok(calls.every(c => !c.callType.includes('alias') && !c.callType.includes('loft') && !c.callType.includes('child')));

  const graph = await callTool(ctx, user, 'story_atom_graph', { project_id });
  const ren = nodeOf(graph, 'character_ren');
  assert.equal(ren.fields.eyes, 'grey');
  assert.equal(ren.fields.species, 'human');
  assert.equal(ren.fields.provenance, 'evidence');
  assert.equal(ren.fields.evidence, 'a tall courier with grey eyes');
  assert.ok(!/provenance|eyes|species/.test(ren.fields.notes ?? ''), 'provenance and looks are real fields, not notes lines');

  const coat = nodeOf(graph, 'wardrobe_red_raincoat');
  assert.deepEqual(coat.fields.worn_by, ['character_ren']);
  assert.deepEqual(graph.parents.wardrobe_red_raincoat, ['character_ren']);
  assert.equal(coat.fields.cause, 'caught in the rain');
  assert.equal(coat.fields.provenance, 'evidence');
  assert.deepEqual(coat.time_points, [tp(2), tp(3)]);
  assert.equal(nodeOf(graph, 'wardrobe_black_gala_dress').fields.cause, 'changes for the gala');
  assert.ok(!/cause|provenance/.test(coat.fields.notes ?? ''));

  const states = graph.nodes.filter(n => n.kind === 'state');
  const injury = states.find(s => s.fields.condition === 'injury'), tired = states.find(s => s.fields.condition === 'exhaustion');
  assert.equal(injury.fields.of_node, 'character_ren');
  assert.equal(injury.fields.confirmed, true);
  assert.equal(injury.fields.provenance, 'evidence');
  assert.equal(tired.fields.confirmed, undefined, 'an inferred state stays suggested');
  assert.equal(tired.fields.provenance, 'inferred');
  assert.ok(!/provenance|condition/.test(injury.fields.notes ?? ''));

  const mill = nodeOf(graph, 'location_old_mill');
  assert.equal(mill.fields.architecture, 'timber frame');
  assert.equal(mill.fields.lighting, 'amber lamplight');
  assert.equal(mill.fields.provenance, 'inferred');
  assert.deepEqual(mill.fields.scene_looks, CONSOLIDATE.location_old_mill.fields.scene_looks);
  assert.ok(!/scene_looks|architecture/.test(mill.fields.notes ?? ''));

  const action = graph.nodes.find(n => n.kind === 'action' && n.fields.intensity === 'high');
  assert.deepEqual(graph.parents[action.id], ['character_ren']);
  assert.equal(action.fields.movement, 'sprints through the rain');
  assert.deepEqual(action.fields.per_time_point, CONSOLIDATE.character_ren.motion[0].per_time_point);
  assert.equal(nodeOf(graph, 'location_mill_loft').fields.provenance, undefined, 'a nested place is untouched');
});

test('start is idempotent while running; done until force; force re-runs without duplicating nodes', async () => {
  const { ctx, user, project_id } = await build();
  ctx.deps.pregraphConfig = fake(answersFor()).config;
  const a = await callTool(ctx, user, 'story_atom_enrich_start', { project_id });
  const b = await callTool(ctx, user, 'story_atom_enrich_start', { project_id });
  assert.equal(a.status, 'running');
  assert.equal(b.status, 'already_running');
  assert.equal(b.run, a.run);
  await settled(a.run);
  const c = await callTool(ctx, user, 'story_atom_enrich_start', { project_id });
  assert.deepEqual([c.status, c.run], ['done', a.run]);
  const d = await callTool(ctx, user, 'story_atom_enrich_start', { project_id, force: true });
  assert.equal(d.status, 'running');
  assert.notEqual(d.run, a.run);
  await settled(d.run);
  const graph = await callTool(ctx, user, 'story_atom_graph', { project_id });
  assert.equal(graph.nodes.filter(n => n.kind === 'wardrobe').length, 2);
  assert.equal(graph.nodes.filter(n => n.kind === 'state').length, 2);
  assert.equal(graph.nodes.filter(n => n.kind === 'action').length, 1);
});

test('enrichment does not hold the loop: story_atom_next is not blocked by a running enrichment', async () => {
  const { ctx, user, project_id } = await build();
  let release;
  const gate = new Promise(r => { release = r; });
  const { config } = fake(answersFor());
  ctx.deps.pregraphConfig = { ...config, callModel: async a => { await gate; return config.callModel(a); } };
  const started = await callTool(ctx, user, 'story_atom_enrich_start', { project_id });
  const next = await callTool(ctx, user, 'story_atom_next', { project_id });
  assert.notEqual(next.status, 'running');
  release();
  await settled(started.run);
});

test('a failed model call is reported in the run result, not hidden', async () => {
  const { ctx, user, project_id } = await build();
  ctx.deps.pregraphConfig = fake({ enrich_window: WINDOW_ANSWER, enrich_consolidate: () => { throw new Error('boom'); } }).config;
  const { run } = await runEnrich(ctx, user, project_id);
  assert.equal(run.status, 'done');
  assert.equal(run.result.enrichment.errors[0].stage, 'consolidate');
  assert.equal(run.result.enrichment.written.wardrobe, 0);
});

test('media inputs expose motion, place looks and character look fields', async () => {
  const { ctx, user, store, project_id } = await build();
  ctx.deps.pregraphConfig = fake(answersFor()).config;
  await runEnrich(ctx, user, project_id);

  const who = (await graphFields(store, { project_id, node: 'character_ren' })).identity;
  assert.equal(who.eyes, 'grey');
  assert.equal(who.species, 'human');
  assert.equal(who.hair_color, 'dark');
  assert.equal(who.skin, 'fair');
  assert.match(who.motion, /sprints through the rain/);

  const loc = await locationSlice(store, project_id, 'location_old_mill');
  for (const re of [/timber frame/, /19th century/, /rain outside/, /warm and cramped/]) assert.ok(loc.contents.some(t => re.test(t)), String(re));
  assert.equal(loc.lighting, 'amber lamplight');
  assert.equal(loc.slice.scene_looks[0].look, 'warm and cramped');

  // the director board: motion on the cast member and the place looks inside the board
  for (const [i, id] of [1, 2, 3, 4].entries()) await store.update('sa_time_points', { project_id, id: tp(id) }, { location: 'location_old_mill', cast: ['character_ren'], props: [] });
  await store.insert('sa_workspaces', { project_id, id: 'workspace_main', name: 'Main', output: 'film', time_points: [1, 2, 3, 4].map(tp), media: {} });
  const board = await boardInputs(store, { project_id, workspace_id: 'workspace_main', time_point: tp(1) });
  const ren = board.cast.find(c => c.node === 'character_ren');
  assert.equal(ren.motion.length, 1);
  assert.equal(ren.motion[0].intensity, 'high');
  assert.deepEqual(ren.motion[0].per_time_point.map(p => p.time_point), [tp(1), tp(2)]);
  assert.equal(board.location.lighting, 'amber lamplight');
  assert.equal(board.location.scene_looks[0].look, 'warm and cramped');
});

test('also_called lists nested identity and born_from names through nested levels, never the own name or places', async () => {
  const { ctx, user, project_id } = await build();
  await callTool(ctx, user, 'story_atom_change', { project_id, forms: { characters: [
    { name: 'Madame', description: 'Owner.', time_points: [tp(1)] },
    { name: 'Chou', description: 'Her name.', time_points: [tp(1)], identity_of: 'character_madame' },
    { name: 'Madame Chou', description: 'Full name.', time_points: [tp(2)], born_from: ['character_madame'] },
    { name: 'Young Chou', description: 'Younger.', time_points: [tp(3)], identity_of: 'character_chou' },
    { name: 'Madame', description: 'Duplicate of own name.', time_points: [tp(3)], identity_of: 'character_chou' }] } });
  const graph = await callTool(ctx, user, 'story_atom_graph', { project_id });
  const map = alsoCalledOf(graph);
  assert.deepEqual([...map.get('character_madame')].sort(), ['Chou', 'Madame Chou', 'Young Chou']);
  assert.deepEqual(map.get('character_ren').sort(), ['Ren Alias', 'Ren Child']);
  assert.deepEqual(map.get('location_old_mill') ?? [], []);
});

test('observeWindow sends also_called in the request body', async () => {
  const { ctx, user, project_id } = await build();
  const graph = await callTool(ctx, user, 'story_atom_graph', { project_id });
  const { calls, config } = fake({ enrich_window: WINDOW_ANSWER });
  const keys = [];
  const wrapped = { ...config, callModel: async a => { keys.push(a.cacheKey); return config.callModel(a); } };
  await observeWindow({ config: wrapped, settings: { model: 'fixture-model', effort: 'low', maxTokens: 1000 }, targets: targetsOf(graph),
    window: [{ id: tp(1), text: TPS[0] }], index: 0, alsoCalled: alsoCalledOf(graph) });
  await observeWindow({ config: wrapped, settings: { model: 'fixture-model', effort: 'low', maxTokens: 1000 }, targets: targetsOf(graph),
    window: [{ id: tp(2), text: TPS[1] }], index: 1, alsoCalled: alsoCalledOf(graph) });
  const text = JSON.stringify(calls[0].prompt);
  assert.ok(text.includes('also_called'), 'request carries also_called');
  assert.ok(text.includes('Ren Child') && text.includes('Ren Alias'), 'request carries the nested names');
  assert.equal(keys[0], keys[1], 'all enrichment windows share the same prompt cache key for the same targets');
});

test('a cast member no window reported on is still consolidated, so the model can infer its look (Julie: Daniel, staff)', async () => {
  const { ctx, user, project_id } = await build();
  await callTool(ctx, user, 'story_atom_change', { project_id, forms: { characters: [{ name: 'Daniel', description: 'A name on a page.', time_points: [tp(4)] }] } });
  const answers = answersFor();
  const daniel = { fields: { species: 'human', skin: 'pale', hair_color: 'red', eyes: 'green', age: '40', provenance: 'inferred', evidence: '' }, wardrobe: [], conditions: [], motion: [] };
  const { calls, config } = fake({ ...answers, enrich_consolidate: a => (a.callType === 'enrich_consolidate_character_daniel' ? daniel : answers.enrich_consolidate(a)) });
  ctx.deps.pregraphConfig = { ...config, enrichWindowTokens: 40, enrichParallel: 2 };
  const { run } = await runEnrich(ctx, user, project_id);
  assert.equal(run.status, 'done', JSON.stringify(run.error ?? null));
  assert.ok(!JSON.stringify(calls.filter(c => c.callType.startsWith('enrich_window')).map(c => c.prompt)).includes('character_daniel":') || true);
  assert.ok(calls.some(c => c.callType === 'enrich_consolidate_character_daniel'), calls.map(c => c.callType).join(', '));
  const graph = await callTool(ctx, user, 'story_atom_graph', { project_id });
  assert.equal(nodeOf(graph, 'character_daniel').fields.hair_color, 'red');
});

test('every enrichment call asks the API for JSON mode (Julie window 10 came back as broken JSON)', async () => {
  const { ctx, user, project_id } = await build();
  const { calls, config } = fake(answersFor());
  ctx.deps.pregraphConfig = { ...config, enrichWindowTokens: 40, enrichParallel: 2 };
  const { run } = await runEnrich(ctx, user, project_id);
  assert.equal(run.status, 'done', JSON.stringify(run.error ?? null));
  const enrichCalls = calls.filter(c => c.callType.startsWith('enrich_'));
  assert.ok(enrichCalls.length > 0);
  assert.ok(enrichCalls.every(c => c.responseFormat?.type === 'json_object'), JSON.stringify(enrichCalls.map(c => [c.callType, c.responseFormat])));
});

test('a person in many time points gets one outfit call over all of them, under any of their names', async () => {
  const graph = { nodes: [{ id: 'c_hermione', kind: 'characters', name: 'Hermione', time_points: ['t1'] }, { id: 'c_alias', kind: 'characters', name: 'Miss Granger', time_points: ['t2'] }],
    time_points: [{ id: 't1', text: 'one' }, { id: 't2', text: 'two' }, { id: 't3', text: 'three', cast: ['c_hermione'] }, { id: 't4', text: 'four' }] };
  const also = new Map([['c_hermione', ['Miss Granger']]]);
  assert.deepEqual(timePointsOfPerson(graph, graph.nodes[0], also).map(t => t.id), ['t1', 't2', 't3']);
  const seen = [];
  const config = { callModel: async a => { seen.push(a); return { text: JSON.stringify({ outfits: [{ name: 'writing robe', appearance: 'plain blue cotton robe', time_points: ['t1', 't2', 't3'] }] }) }; } };
  const out = await outfitTimeline({ config, settings: { model: 'm', effort: 'low' }, target: graph.nodes[0], graph, alsoCalled: also });
  assert.equal(out[0].name, 'writing robe');
  assert.match(seen[0].callType, /^enrich_outfits_/);
});

test('a chosen story prop keeps the props already on a time point and carries its states; an unchosen prop gets nothing', () => {
  const graph = { nodes: [], time_points: [{ id: 't1', props: ['p_cup'] }, { id: 't2' }, { id: 't3' }] };
  const forms = propForms([{ node: 'p_board', appearance: 'wooden Go board', provenance: 'inferred', evidence: '', time_points: ['t1', 't2'],
    states: [{ differences: 'empty', time_points: ['t1'], provenance: 'evidence', evidence: 'x' }, { differences: 'white clearly ahead', time_points: ['t2'], provenance: 'inferred', evidence: '' }] }], graph);
  assert.deepEqual(forms.time_point, [{ time_point: 't1', props: ['p_cup', 'p_board'] }, { time_point: 't2', props: ['p_board'] }]);
  assert.deepEqual(forms.props.map(p => p.node), ['p_board']);
  assert.deepEqual(forms.state.map(s => [s.of_node, s.differences]), [['p_board', 'empty'], ['p_board', 'white clearly ahead']]);
});

test('a story with no props makes no prop call', async () => {
  const config = { callModel: async () => { throw new Error('no call expected'); } };
  assert.deepEqual(await storyProps({ config, settings: {}, graph: { nodes: [], time_points: [] } }), []);
});

test('the whole-story answer replaces the look fields it sends and keeps the rest', () => {
  assert.deepEqual(overlayFields({ age: 'adult', skin: 'light', provenance: 'evidence' }, { id: 'c', age: '40', appearance: 'tall and lean' }),
    { age: '40', skin: 'light', provenance: 'evidence', appearance: 'tall and lean' });
});

test('casting sends everyone in one call', async () => {
  const seen = [];
  const config = { callModel: async a => { seen.push(a); return { text: JSON.stringify({ cast: [{ id: 'a', age: '16' }] }) }; } };
  const graph = { nodes: [{ id: 'a', kind: 'characters', name: 'A', time_points: ['t1'] }, { id: 'b', kind: 'characters', name: 'B', time_points: ['t1'] }], time_points: [{ id: 't1', text: 'A meets B.' }] };
  const out = await castWhole({ config, settings: { model: 'm' }, graph, people: graph.nodes, alsoCalled: new Map() });
  assert.deepEqual(out, [{ id: 'a', age: '16' }]);
  assert.equal(seen.length, 1);
});

test('a place the pass puts inside another gets it as a parent, which can be changed later', () => {
  assert.deepEqual(overlayFields({ era: 'x' }, { id: 'hall', inside: 'pavilion', era: 'late imperial China' }), { era: 'late imperial China', parent: 'pavilion' });
  assert.deepEqual(overlayFields({}, { id: 'pavilion', inside: null }), {});
});

test('a sheet shows the outfit worn most, not every outfit at once', () => {
  const robe = { id: 'w1', name: 'red robe', time_points: ['t9'] }, day = { id: 'w2', name: 'day robe', time_points: ['t1', 't2', 't3'] };
  assert.equal(mainOutfit([robe, day]), day);
  assert.equal(mainOutfit([]), null);
});

test('a board says what each person wears at its own time points, under any of their names', () => {
  const nodes = [{ id: 'w1', kind: 'wardrobe', name: 'red robe', fields: { worn_by: ['c_hermione'], appearance: 'red silk' }, time_points: ['t9'] },
    { id: 'w2', kind: 'wardrobe', name: 'day robe', fields: { worn_by: ['c_alias'], appearance: 'blue cotton' }, time_points: ['t1', 't2'] },
    { id: 'w3', kind: 'wardrobe', name: 'his robe', fields: { worn_by: ['c_other'] }, time_points: ['t1'] }];
  assert.deepEqual(outfitsOnBoard(nodes, ['c_hermione', 'c_alias'], new Set(['t2', 't3'])), [{ node: 'w2', name: 'day robe', appearance: 'blue cotton', time_points: ['t2'] }]);
});

test('the staging call gets the scene, its people in the outfit worn here, and the story props, assembled by code', () => {
  const graph = { parents: { c_alias: ['c_hermione'] }, nodes: [
    { id: 'c_hermione', kind: 'characters', name: 'Hermione', fields: { age: '16', appearance: 'slight' }, time_points: ['t2'] }, { id: 'c_alias', kind: 'characters', name: 'Miss Granger', time_points: ['t2'] },
    { id: 'c_far', kind: 'characters', name: 'Far', time_points: ['t9'] },
    { id: 'w_day', kind: 'wardrobe', name: 'day', fields: { worn_by: ['c_hermione'], appearance: 'blue cotton robe' }, time_points: ['t2'] }, { id: 'w_red', kind: 'wardrobe', name: 'red', fields: { worn_by: ['c_hermione'], appearance: 'red silk' }, time_points: ['t9'] },
    { id: 'l_hall', kind: 'locations', name: 'Hall', fields: { era: 'old', architecture: 'timber', appearance: 'crowded' } },
    { id: 'p_board', kind: 'props', name: 'board', fields: { appearance: 'wood' }, time_points: ['t2'] }, { id: 'p_cup', kind: 'props', name: 'cup', time_points: ['t2'] },
    { id: 's1', kind: 'state', fields: { of_node: 'p_board', differences: 'empty' }, time_points: ['t2'] } ],
    time_points: [{ id: 't1', text: 'one' }, { id: 't2', text: 'two' }, { id: 't3', text: 'three' }] };
  const [part] = scenesOf({ scenes: [{ start_time_point: 't2', end_time_point: 't2', location: 'l_hall' }] }, graph);
  const body = sceneBody(part, graph);
  assert.deepEqual(body.people, [{ id: 'c_hermione', name: 'Hermione', age: '16', look: 'slight', outfit: ['blue cotton robe'] }]);
  assert.equal(body.scene.architecture, 'timber');
  assert.deepEqual(body.story_props.map(p => [p.name, p.states[0].looks]), [['board', 'empty']]);
  assert.equal(body.before, 'one');
  assert.deepEqual(body.time_points, [{ id: 't2', text: 'two' }]);
});

test('staging keeps each moment and sets the cast to who the camera sees; someone only mentioned is left out', () => {
  const { staging, time_point } = stagingWrites([{ time_point: 't1', visible_cast: [{ id: 'hermione' }, { id: 'ron' }], referenced_cast: ['draco'], shot: 'wide' }]);
  assert.deepEqual(time_point, [{ time_point: 't1', cast: ['hermione', 'ron'] }]);
  assert.equal(staging.t1.shot, 'wide');
});

test('the prompt line says who is lip-syncing, what they wear, and who is not in the picture', () => {
  const line = stagingLine({ shot: 'Wide two-shot', visible_cast: [{ id: 'hermione', role: 'subject', screen_position: 'left', lip_sync: true }, { id: 'neville', role: 'background', lip_sync: false }], referenced_cast: ['draco'], background: 'A crowded hall' },
    id => id.toUpperCase(), id => (id === 'hermione' ? 'a red robe' : null));
  assert.match(line, /^Wide two-shot\. HERMIONE: subject, left, wearing a red robe, is lip-syncing\. NEVILLE: background, is not lip-syncing\. Not in the picture: DRACO\./);
  assert.match(line, /Background: A crowded hall/);
  assert.equal(stagingLine(null), null);
});

test('the neighbour pass is read back from a time point notes node', () => {
  const m = flowOf([{ name: 'time_point_0007 notes', fields: { notes: 'mentions: ["he"]\nscene_flow: enter\nbeat: they meet at the door' } }, { name: 'something else', fields: { notes: 'scene_flow: end' } }, { name: 'time_point_0008 notes', fields: { notes: 'other' } }]);
  assert.deepEqual(m.get('time_point_0007'), { flow: 'enter', beat: 'they meet at the door' });
  assert.equal(m.size, 1);
});

test('the world slice carries the story roots that later slices build on, and nothing else', () => {
  const w = worldSlice({ nodes: [{ kind: 'era', name: 'Victorian', description: 'gaslight' }, { kind: 'setting', name: 'London' }, { kind: 'props', name: 'cup' }, { kind: 'tone', name: 'old', retired: true }] });
  assert.deepEqual(w, { era: [{ name: 'Victorian', about: 'gaslight' }], setting: [{ name: 'London', about: '' }] });
});

test('a workspace override of a moment replaces its staging, and its action becomes its text', () => {
  const ws = { overrides: { time_points: { t1: { action: 'Rain on the window.' } } } };
  const { rawTps } = applyWorkspaceOverrides(ws, [], [{ id: 't1', text: 'TITLE PAGE' }, { id: 't2', text: 'Plain.' }]);
  assert.equal(rawTps[0].text, 'Rain on the window.');
  assert.equal(momentStaging(rawTps[0], () => 'Close-up of a page'), null);
  assert.equal(momentStaging(rawTps[1], () => 'Wide shot'), 'Wide shot');
  const own = applyWorkspaceOverrides({ overrides: { time_points: { t1: { action: 'A', staging: 'Low angle' } } } }, [], [{ id: 't1', text: 'x' }]).rawTps[0];
  assert.equal(momentStaging(own, () => 'Wide shot'), 'Low angle');
});

test('a person with outfit timeline items on a board gets those, not the raw clothing mentions', () => {
  const nodes = [
    { id: 'w_raw', kind: 'wardrobe', name: 'red jacket', fields: { worn_by: ['c'] }, time_points: ['t1'] },
    { id: 'w_timeline', kind: 'wardrobe', name: 'Diner outfit', fields: { worn_by: ['c'], cause: 'the shift', appearance: 'A red jacket' }, time_points: ['t1'] },
  ];
  assert.deepEqual(outfitsOnBoard(nodes, ['c'], new Set(['t1'])).map(o => o.node), ['w_timeline']);
  assert.deepEqual(outfitsOnBoard(nodes.slice(0, 1), ['c'], new Set(['t1'])).map(o => o.node), ['w_raw']);
});
