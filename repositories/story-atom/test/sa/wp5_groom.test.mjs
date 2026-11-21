// WP5 (spec 2026-11-09): story_atom_audit returns candidates only; agent edits are pinned and survive a rebuild and a forced
// hybrid enrichment. The "older Julie build" is not available here: the audit runs on a fixture with its documented problems
// (Marilyn Monroe as cast, mention-only places, Boardwalk beside Beach Walk, garment-fragment outfits, a feeling as a state).
import test from 'node:test';
import assert from 'node:assert/strict';
import { projectWithTimePoints } from '../helpers/project.mjs';
import { callTool } from '../../service/sa/tools.mjs';
import { writeHybridGraph, expandTimePoints } from '../../service/sa/hybrid/writer.mjs';
import { startHybridEnrichment, markHybridBuilt } from '../../service/sa/hybrid/enrich.mjs';
import { settled, readRun } from '../../service/sa/runs.mjs';

const tp = n => `time_point_${String(n).padStart(4, '0')}`;

async function oldJulie() {
  const x = await projectWithTimePoints(8);
  const P = x.project_id;
  const add = (id, kind, name, time_points, fields = {}) => x.store.insert('sa_nodes', { project_id: P, id, kind, level: 4, version: 1, name, media: [], fields, time_points });
  await add('character_julie_hart', 'characters', 'Julie Hart', [tp(1), tp(2), tp(3)]);
  await add('character_evan_mercer', 'characters', 'Evan Mercer', [tp(1), tp(2), tp(4)]);
  await add('character_evan', 'characters', 'Evan', [tp(4)]);
  await add('character_marilyn_monroe', 'characters', 'Marilyn Monroe', [tp(5)]);
  await add('location_boardwalk', 'locations', 'Boardwalk', [tp(1), tp(2)]);
  await add('location_beach_walk', 'locations', 'Beach Walk', [tp(3)]);
  await add('location_a_boat', 'locations', 'a boat', [tp(6)]);
  await add('location_estate_sales', 'locations', 'estate sales', [tp(6)]);
  await add('location_penthouse', 'locations', 'penthouse', [tp(7)]);
  await add('wardrobe_shirt', 'wardrobe', 'shirt', [tp(4)], { worn_by: ['character_evan_mercer'] });
  await add('wardrobe_three_shirts', 'wardrobe', 'Three shirts', [tp(4)], { worn_by: ['character_evan_mercer'] });
  await add('wardrobe_a_fourth', 'wardrobe', 'A fourth on Evan.', [tp(4)], {});
  await add('wardrobe_julie_work', 'wardrobe', 'Julie Hart: salon smock', [tp(1), tp(2)], { worn_by: ['character_julie_hart'], appearance: 'black smock' });
  await add('state_julie_nervous', 'state', 'Julie: nervous', [tp(2)], { of_node: 'character_julie_hart', differences: 'nervous and hopeful', confirmed: true });
  await add('state_julie_wet', 'state', 'Julie: soaked', [tp(3)], { of_node: 'character_julie_hart', differences: 'soaked hair from the rain', confirmed: true });
  const rows = { 1: ['location_boardwalk', ['character_julie_hart', 'character_evan_mercer']], 2: ['location_boardwalk', ['character_julie_hart', 'character_evan_mercer']], 3: ['location_beach_walk', ['character_julie_hart']], 4: ['location_boardwalk', ['character_evan_mercer', 'character_evan']] };
  for (const [n, [location, cast]] of Object.entries(rows)) await x.store.update('sa_time_points', { project_id: P, id: tp(Number(n)) }, { location, cast, text: `moment ${n}` });
  await x.store.update('sa_time_points', { project_id: P, id: tp(5) }, { text: '"You look like Marilyn Monroe," Evan says.' });
  return { ...x, P };
}

test('WP5 audit: presence lists Marilyn Monroe and the mention-only places; place pairs Boardwalk with Beach Walk; nothing is edited', async () => {
  const x = await oldJulie();
  const call = a => callTool({ store: x.store }, x.user.id, 'story_atom_audit', { project_id: x.P, ...a });
  const versions = async () => (await x.store.list('sa_node_versions', { project_id: x.P })).length + (await x.store.list('sa_nodes', { project_id: x.P })).map(n => n.version).join();
  const before = await versions();
  const presence = await call({ lens: 'presence' });
  const named = new Set(presence.candidates.flatMap(c => c.nodes.map(n => n.name)));
  for (const n of ['Marilyn Monroe', 'a boat', 'estate sales', 'penthouse']) assert.ok(named.has(n), `presence lists ${n}`);
  for (const n of ['Julie Hart', 'Evan Mercer', 'Boardwalk', 'Beach Walk']) assert.ok(!named.has(n), `${n} is on screen`);
  const marilyn = presence.candidates.find(c => c.nodes[0].name === 'Marilyn Monroe');
  assert.match(marilyn.source[0].text, /Marilyn Monroe/, 'the candidate quotes the source');
  assert.equal(marilyn.suggested_op.tool, 'story_atom_change');
  assert.equal(marilyn.suggested_op.args.op, 'retire');
  const place = await call({ lens: 'place' });
  assert.ok(place.candidates.some(c => c.nodes.map(n => n.name).sort().join('|') === 'Beach Walk|Boardwalk'), JSON.stringify(place.candidates.map(c => c.nodes.map(n => n.name))));
  const wardrobe = await call({ lens: 'wardrobe' });
  assert.deepEqual(wardrobe.candidates.map(c => c.nodes[0].name).sort(), ['A fourth on Evan.', 'Three shirts', 'shirt']);
  const state = await call({ lens: 'state' });
  assert.deepEqual(state.candidates.map(c => c.nodes[0].node), ['state_julie_nervous'], 'a feeling, not the soaked hair');
  const identity = await call({ lens: 'identity' });
  assert.ok(identity.candidates.some(c => c.nodes.map(n => n.node).sort().join() === 'character_evan,character_evan_mercer' && c.suggested_op.args.op === 'alias'));
  const cont = await call({ lens: 'continuity' });
  assert.ok(cont.candidates.some(c => c.nodes.map(n => n.node).includes('wardrobe_shirt') && c.nodes.map(n => n.node).includes('wardrobe_three_shirts')), 'two outfits on Evan at time point 4');
  for (const c of [...presence.candidates, ...place.candidates, ...cont.candidates]) assert.ok(typeof c.reason === 'string' && c.reason.length > 10);
  const all = await call({});
  assert.ok(all.count >= presence.count + place.count);
  assert.equal(await versions(), before, 'the audit wrote nothing');
});

// a small hybrid graph: Julie and Officer Reed (not yet linked)
function graph({ withReed = true } = {}) {
  const node = (kind, id, fields, tps) => ({ kind, id, fields, time_points: tps, tp_count: expandTimePoints(tps).length, involves: [] });
  const person = (id, name) => ({ id, name, roster: true, members: [id], names: [name], tps: '0001-0004', tp_count: 4, kind: 'person', aka: [], persona_of: null });
  const ch = (id, name, tps) => node('characters', id, { name, person_kind: 'person', aka: [], persona_of: null, count: 1, identity: null, wardrobe: [] }, tps);
  const ans = (t, who) => ({ tp: t, answer: { tp: t, location: null, characters: who.map(h => ({ handle: h, new_entry: null, kind: 'person', count: 1, on_screen: true, speaks: false, doing: '' })), mentioned: [], props: [], wardrobe: [], dialogue: [], action: 'x', camera: {}, narrative_voice: null, story_time: null } });
  return { time_points: 4, people: [person('P01', 'Julie Hart'), ...(withReed ? [person('P02', 'Officer Reed')] : [])], places: [], kinds: {}, wardrobe_states: [], time_of_day_by_tp: {}, metrics: {},
    nodes: [ch('P01', 'Julie Hart', '0003-0004'), ...(withReed ? [ch('P02', 'Officer Reed', '0001-0002')] : [])],
    tg: [ans('0001', withReed ? ['P02'] : []), ans('0002', withReed ? ['P02'] : []), ans('0003', ['P01']), ans('0004', ['P01'])] };
}

test('WP5 pinned edits: after the agent renames a node and links a persona, a forced enrichment run and a rebuild leave both in place', async () => {
  const x = await projectWithTimePoints(4);
  const input = { source_id: 'source_0001', text: 'x', marked: '', points: [1, 2, 3, 4].map(n => ({ n, id: String(n).padStart(4, '0'), tp_id: tp(n), text: `words ${n}`, start: 0, end: 1 })) };
  await writeHybridGraph(x.store, x.project_id, graph(), { input, run: 'build' });
  const byName = async n => (await x.store.list('sa_nodes', { project_id: x.project_id })).find(r => r.kind === 'characters' && r.name === n);
  const reed = await byName('Officer Reed'), julie = await byName('Julie Hart');
  const change = a => callTool({ store: x.store }, x.user.id, 'story_atom_change', { project_id: x.project_id, ...a });
  assert.deepEqual((await change({ op: 'rename', node: reed.id, name: 'Officer Dana Reed' })).not_done, []);
  assert.deepEqual((await change({ op: 'persona', node: reed.id, target: julie.id, physical: 'transformed', revealed_at: tp(2) })).not_done, []);
  const pinned = await x.store.get('sa_nodes', { project_id: x.project_id, id: reed.id });
  assert.equal(pinned.fields._pinned.name, true);
  assert.ok(pinned.fields._pinned.fields.includes('persona_of'));

  // a forced hybrid enrichment: the back waves run again (fixture model answers: the same graph), and the REAL writer rewrites the graph
  await markHybridBuilt(x.store, x.project_id);
  const deps = {
    buildMode: () => 'hybrid', loadHybridInput: async () => input,
    makeServiceRunner: ({ progress }) => ({ ask: async () => ({}), metrics: { waves: {} }, close: async () => {}, progress }),
    runHybrid: async () => graph(), writeHybridGraph,
  };
  const started = await startHybridEnrichment(x.store, { project_id: x.project_id, force: true }, { config: { callModel: async () => ({ text: '{}' }) }, deps });
  await settled(started.run);
  assert.equal((await readRun(x.store, started.run)).status, 'done');
  const check = async label => {
    const r = await x.store.get('sa_nodes', { project_id: x.project_id, id: reed.id });
    assert.ok(r && !r.fields._retired, `${label}: still there`);
    assert.equal(r.name, 'Officer Dana Reed', `${label}: the rename stays`);
    assert.equal(r.fields.persona_of, julie.id, `${label}: fields.persona_of stays`);
    const rel = (r.fields._semantic_relations ?? []).find(x2 => x2.relation === 'persona_of');
    assert.equal(rel?.target, julie.id, `${label}: the persona_of relation stays`);
    assert.equal(rel?.physical, 'transformed');
  };
  await check('after forced enrichment');
  // a rebuild whose graph no longer has Officer Reed does not remove the node the agent edited
  await writeHybridGraph(x.store, x.project_id, graph({ withReed: false }), { input, run: 'rebuild' });
  await check('after a rebuild without the node');
  // an unpinned hybrid row is still rewritten as before (the rule only protects what the agent wrote)
  const j = await x.store.get('sa_nodes', { project_id: x.project_id, id: julie.id });
  assert.equal(j.fields._pinned, undefined);
});

// Review fix (2026-11-10): a retire or fold by the person or their agent survives a rebuild. The marker is the one node-repair
// writes ({at, reason, time_points, written_by, replacement}); here it is set directly, so this proves the writer, not the op.
test('review fix: a row the agent retired stays retired on a rebuild, and a folded row hands its time points to its replacement', async () => {
  const x = await projectWithTimePoints(4);
  const P = x.project_id;
  const input = { source_id: 'source_0001', text: 'x', marked: '', points: [1, 2, 3, 4].map(n => ({ n, id: String(n).padStart(4, '0'), tp_id: tp(n), text: `words ${n}`, start: 0, end: 1 })) };
  await writeHybridGraph(x.store, P, graph(), { input, run: 'build' });
  const all = await x.store.list('sa_nodes', { project_id: P }, { includeRetired: true });
  const reed = all.find(r => r.kind === 'characters' && r.name === 'Officer Reed'), julie = all.find(r => r.kind === 'characters' && r.name === 'Julie Hart');
  assert.ok(reed && julie);
  await x.store.update('sa_nodes', { project_id: P, id: reed.id }, { fields: { ...reed.fields, _retired: { at: new Date().toISOString(), reason: 'folded into Julie Hart', time_points: reed.time_points ?? [], written_by: x.user.id, replacement: julie.id } } });
  await writeHybridGraph(x.store, P, graph(), { input, run: 'rebuild' });
  const after = await x.store.get('sa_nodes', { project_id: P, id: reed.id }, { includeRetired: true });
  assert.equal(after.fields._retired?.replacement, julie.id, 'the rebuild does not bring the folded row back');
  const j = await x.store.get('sa_nodes', { project_id: P, id: julie.id });
  for (const t of reed.time_points ?? []) assert.ok((j.time_points ?? []).includes(t), `the replacement holds ${t}`);
  const tps = await x.store.list('sa_time_points', { project_id: P });
  assert.ok(!tps.some(t => (t.cast ?? []).includes(reed.id)), 'no time point lists the retired row');
  // the build's own retirement is still undone when the graph has the row again (unchanged behaviour)
  await x.store.update('sa_nodes', { project_id: P, id: julie.id }, { fields: { ...j.fields, _retired: { reason: 'hybrid rewrite', at: new Date().toISOString() } } });
  await writeHybridGraph(x.store, P, graph(), { input, run: 'rebuild2' });
  assert.equal((await x.store.get('sa_nodes', { project_id: P, id: julie.id }, { includeRetired: true })).fields._retired, undefined);
});
