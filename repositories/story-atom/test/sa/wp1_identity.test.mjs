// WP1 (spec 2026-11-09, production-system-fix-spec): the identity model. Performer / identity / look are stored; reads fold only on
// stored same_as; persona_of is a stored relation; no text sent to a model differs from the stored text by a name swap.
// Model-dependent parts (that the roster model really returns persona_of for Julie) are NOT proven here: these fixtures stand in
// for the model answer and exercise the real writer, store, read and media code paths.
import test from 'node:test';
import assert from 'node:assert/strict';
import { projectWithTimePoints } from '../helpers/project.mjs';
import { createStore } from '../../service/sa/store/index.mjs';
import { writeHybridGraph, expandTimePoints } from '../../service/sa/hybrid/writer.mjs';
import { boardInputs } from '../../service/sa/media-inputs.mjs';
import { requiredMedia } from '../../service/sa/media.mjs';
import { readStateAt } from '../../service/sa/reads.mjs';
import { runGraphOp } from '../../service/sa/graph-ops.mjs';
import { foldSameAs } from '../../service/sa/same-as.mjs';
import { planHeuristicSameAs, migrateHeuristicSameAs, legacySameAsCanon } from '../../service/sa/migrations/same-as-heuristic.mjs';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';

const V = (v, basis = 'evidence', quote = '') => ({ v, basis, quote });
const tpId = n => `time_point_${String(n).padStart(4, '0')}`;
const node = (kind, id, fields, tps) => ({ kind, id, fields, time_points: tps, tp_count: expandTimePoints(tps).length, involves: [] });
const person = (id, name, o = {}) => ({ id, name, roster: true, members: [id], names: [name], tps: '0001-0006', tp_count: 6, kind: 'person', aka: [], persona_of: null, ...o });
const character = (id, name, o = {}, tps = '0001-0006') => node('characters', id, { name, person_kind: 'person', aka: [], persona_of: null, count: 1, identity: null, wardrobe: [], ...o }, tps);
const answer = (tp, chars, o = {}) => ({ tp, location: { handle: 'L01', new_place: null, int_ext: 'EXT' }, characters: chars.map(h => ({ handle: h, new_entry: null, kind: 'person', count: 1, on_screen: true, speaks: true, doing: '' })),
  mentioned: [], props: [], wardrobe: [], dialogue: [], action: '', camera: { shot: 'medium', angle: 'eye level', move: 'static', subject: chars[0] ?? null }, narrative_voice: null, story_time: null, ...o });

// The Julie shape: Julie Hart plays Officer Reed (revealed at 0004) and June Bell (never revealed); both are "transformed" on screen.
function julieGraph({ extraPeople = [], extraNodes = [], tg = null } = {}) {
  const people = [
    person('P01', 'Julie Hart', { tps: '0005-0006' }),
    person('P02', 'Officer Reed', { tps: '0001-0004', persona_of: 'Julie Hart', persona_physical: 'transformed', persona_revealed_tp: '0004' }),
    person('P03', 'June Bell', { tps: '0003', persona_of: 'P01', persona_physical: 'transformed', persona_revealed_tp: null }),
    person('P04', 'Evan Mercer', { aka: ['Evan'] }),
    ...extraPeople,
  ];
  const places = [{ id: 'L01', name: 'Side Street', roster: true, members: ['L01'], names: ['Side Street'], tps: '0001-0006', tp_count: 6, building: 'Side Street', room: null, parent: null, walls: null }];
  const nodes = [
    character('P01', 'Julie Hart', { identity: { hair: V('chestnut-brown waves', 'evidence', 'chestnut hair') } }, '0005-0006'),
    character('P02', 'Officer Reed', { persona_of: 'Julie Hart', persona_physical: 'transformed', persona_revealed_tp: '0004', identity: { hair: V('short blonde crop', 'evidence', 'blonde') } }, '0001-0004'),
    character('P03', 'June Bell', { persona_of: 'P01', persona_physical: 'transformed', persona_revealed_tp: null }, '0003'),
    character('P04', 'Evan Mercer', { aka: ['Evan'] }),
    node('locations', 'L01', { name: 'Side Street', parent: null, walls: null, views: null, exterior: null }, '0001-0006'),
    ...extraNodes,
  ];
  const timeGraph = tg ?? [
    { tp: '0001', answer: answer('0001', ['P02', 'P04'], { action: 'Officer Reed walks up to Evan\'s car.', dialogue: [{ speaker: 'P02', line: 'License, please.' }] }) },
    { tp: '0002', answer: answer('0002', ['P02', 'P04'], { action: 'Evan hands over the license.', dialogue: [{ speaker: 'Evan', line: 'Here.' }] }) },
    { tp: '0003', answer: answer('0003', ['P03'], { action: 'June Bell waves from the curb.' }) },
    { tp: '0004', answer: answer('0004', ['P02', 'P04'], { action: 'Officer Reed pulls off the cap: it is Julie.' }) },
    { tp: '0005', answer: answer('0005', ['P01', 'P04'], { action: 'Julie laughs.' }) },
    { tp: '0006', answer: answer('0006', ['P01'], { action: 'Julie drives off.' }) },
  ];
  return { time_points: 6, people, places, nodes, kinds: {}, tg: timeGraph, wardrobe_states: [], time_of_day_by_tp: {}, metrics: {} };
}

async function built(graph = julieGraph()) {
  const f = await projectWithTimePoints(6);
  const input = { source_id: 'source_0001', text: 'x', marked: '', points: Array.from({ length: 6 }, (_, i) => ({ n: i + 1, id: String(i + 1).padStart(4, '0'), tp_id: tpId(i + 1), text: `words of moment ${i + 1}`, start: 0, end: 1 })) };
  const result = await writeHybridGraph(f.store, f.project_id, graph, { input, run: 'run_wp1' });
  const nodes = await f.store.list('sa_nodes', { project_id: f.project_id });
  const byName = n => nodes.find(x => x.kind === 'characters' && x.name === n);
  return { ...f, input, result, nodes, byName };
}

test('WP1 writer: Officer Reed and June Bell are personas of Julie Hart (transformed); revealed_at set for Reed; three separate nodes', async () => {
  const { byName, nodes } = await built();
  const julie = byName('Julie Hart'), reed = byName('Officer Reed'), june = byName('June Bell');
  assert.ok(julie && reed && june, 'three character nodes, none folded');
  for (const p of [reed, june]) {
    assert.equal(p.fields.persona_of, julie.id, `${p.name}: fields.persona_of`);
    const rel = p.fields._semantic_relations.find(r => r.relation === 'persona_of');
    assert.equal(rel.target, julie.id); assert.equal(rel.physical, 'transformed');
  }
  assert.equal(reed.fields._semantic_relations.find(r => r.relation === 'persona_of').revealed_at, tpId(4));
  assert.equal(june.fields._semantic_relations.find(r => r.relation === 'persona_of').revealed_at, null);
  const { canonOf } = foldSameAs(nodes, []);
  assert.notEqual(canonOf(reed.id), julie.id, 'a persona is never folded into its performer');
});

test('WP1 writer: a node\'s own name beats another node\'s aka; a name owned twice stays unresolved and raises one flag', async () => {
  const graph = julieGraph({
    extraPeople: [person('P05', 'Sam Cole', { aka: ['Jo'] }), person('P06', 'Jo'), person('P07', 'Alex Lee', { aka: ['Lee'] }), person('P08', 'Lee Park', { aka: ['Lee'] })],
    extraNodes: [character('P05', 'Sam Cole', { aka: ['Jo'] }), character('P06', 'Jo'), character('P07', 'Alex Lee', { aka: ['Lee'] }), character('P08', 'Lee Park', { aka: ['Lee'] })],
  });
  graph.tg[5].answer.dialogue = [{ speaker: 'Jo', line: 'Bye.' }, { speaker: 'Lee', line: 'See you.' }];
  graph.tg[5].answer.characters.push(...['P06', 'P07', 'P08'].map(h => ({ handle: h, new_entry: null, kind: 'person', count: 1, on_screen: true, speaks: false, doing: '' })));
  const s = await built(graph);
  const lines = s.nodes.filter(n => n.kind === 'dialogue' && n.time_points.includes(tpId(6)));
  const jo = lines.find(n => n.fields.line === 'Bye.'), lee = lines.find(n => n.fields.line === 'See you.');
  assert.equal(jo.fields.speaker, s.byName('Jo').id, '"Jo" is Jo\'s own name, not Sam Cole\'s aka');
  assert.equal(lee.fields.speaker, undefined, '"Lee" is an aka of two people: unresolved');
  assert.equal(lee.fields.speaker_name, 'Lee');
  const flags = (await s.store.list('sa_flags', { project_id: s.project_id })).filter(f => f.kind === 'ambiguous_name');
  assert.equal(flags.length, 1); assert.match(flags[0].message, /"Lee"/);
  await writeHybridGraph(s.store, s.project_id, graph, { input: s.input, run: 'run_wp1b' });
  assert.equal((await s.store.list('sa_flags', { project_id: s.project_id })).filter(f => f.kind === 'ambiguous_name').length, 1, 'a rewrite does not stack the flag');
});

async function julieBoard() {
  const s = await built();
  const julie = s.byName('Julie Hart'), reed = s.byName('Officer Reed');
  // stored prose that names the persona, plus an alias that a heuristic would once have swapped
  for (const [n, text] of [[1, 'Officer Reed walks up to the car. Reed taps the glass.'], [2, 'Evan hands over the license to Reed.'], [3, 'June Bell waves.'], [4, 'Officer Reed pulls off the cap.'], [5, 'Julie laughs.'], [6, 'Julie drives off.']])
    await s.store.update('sa_time_points', { project_id: s.project_id, id: tpId(n) }, { text });
  await s.store.insert('sa_workspaces', { project_id: s.project_id, id: 'workspace_wp1', name: 'Main', output: 'film', time_points: [1, 2, 3, 4, 5, 6].map(tpId), media: {} });
  return { ...s, julie, reed };
}

test('WP1 board inputs: a Reed time point says "Officer Reed" in prose and carries performer: Julie Hart; the reveal board carries both references', async () => {
  const s = await julieBoard();
  const b = await boardInputs(s.store, { project_id: s.project_id, workspace_id: 'workspace_wp1', time_point: tpId(1) });
  const t1 = b.time_points.find(t => t.time_point === tpId(1));
  assert.equal(t1.source, 'Officer Reed walks up to the car. Reed taps the glass.');
  const reedCast = b.cast.find(c => c.node === s.reed.id);
  assert.ok(reedCast, 'Officer Reed is on the board as Officer Reed');
  assert.equal(reedCast.name, 'Officer Reed');
  assert.equal(reedCast.performer, s.julie.id);
  assert.equal(reedCast.physical, 'transformed');
  assert.ok(b.time_points.some(t => t.time_point === tpId(4)), 'the board holds the reveal time point');
  assert.equal(reedCast.reveal, true);
  assert.deepEqual(reedCast.references, [s.reed.id, s.julie.id], 'a frame at the reveal carries both references');
});

test('WP1 no name swap: every text sent to a model equals the stored text, even with a stored same_as group', async () => {
  const s = await julieBoard();
  // a stored same_as: "Evan" is Evan Mercer (as the migration or alias would write it); prose still says what the source says
  const evan = s.byName('Evan Mercer');
  await s.store.insert('sa_nodes', { project_id: s.project_id, id: 'character_evan_short', kind: 'characters', level: 4, version: 1, name: 'Evan', media: [], time_points: [tpId(2)],
    fields: { _semantic_relations: [{ relation: 'same_as', target: evan.id, time_points: [tpId(2)], basis: 'agent' }] } });
  // explicit speaker cues: "Evan" (a stored same_as member of Evan Mercer) and "Reed" must reach the model as written
  await s.store.update('sa_time_points', { project_id: s.project_id, id: tpId(2) }, { dialogue: [{ speaker: 'Evan', line: 'Here.' }, { speaker: 'Reed', line: 'Thanks.' }] });
  const stored = new Map((await s.store.list('sa_time_points', { project_id: s.project_id })).map(t => [t.id, t]));
  let speakersSeen = 0;
  for (const at of [1, 5]) {
    const b = await boardInputs(s.store, { project_id: s.project_id, workspace_id: 'workspace_wp1', time_point: tpId(at) });
    for (const t of [...b.time_points, ...b.context_before, ...b.context_after, ...b.skipped]) {
      assert.equal(t.source, stored.get(t.time_point).text, `${t.time_point} source is the stored text`);
      const act = stored.get(t.time_point).action;
      // pronoun-led actions are resolved to a name by a separate, pre-existing rule (reported as an open decision, not WP1)
      if (act && !/^(He|She|They|His|Her|Their)\b/.test(act)) assert.equal(t.action, act, `${t.time_point} action is the stored action`);
      const said = (stored.get(t.time_point).dialogue || []).filter(d => d && typeof d === 'object' && d.speaker).map(d => d.speaker);
      const sent = t.dialogue.filter(d => d.speaker).map(d => d.speaker);
      speakersSeen += sent.length;
      assert.deepEqual(sent, said, `${t.time_point} speaker cues are the stored cues`);
    }
  }
  assert.ok(speakersSeen >= 2, 'the speaker cues were actually checked');
});

test('WP1 writer: Evan Mercer next to a "Regulars" group gets no alias "Regular" and no same_as', async () => {
  const graph = julieGraph({ extraPeople: [person('P09', 'Regulars', { kind: 'group', aka: ['Regular', 'regulars'] })], extraNodes: [character('P09', 'Regulars', { person_kind: 'group', aka: ['Regular', 'regulars'], count: 4 })] });
  graph.tg[1].answer.characters.push({ handle: 'P09', new_entry: null, kind: 'group', count: 4, on_screen: true, speaks: false, doing: '' });
  const s = await built(graph);
  const evan = s.byName('Evan Mercer');
  assert.deepEqual(evan.fields.aka, ['Evan']);
  assert.ok(!(evan.fields._semantic_relations ?? []).some(r => r.relation === 'same_as'));
  const { nodes, canonOf } = foldSameAs(s.nodes, []);
  assert.notEqual(canonOf(s.byName('Regulars').id), evan.id);
  assert.equal(nodes.find(n => n.id === evan.id).folded_names, undefined);
});

test('WP1 enrichment prompt: base identity fields describe the identity at rest (prompt only; the model answer is UNVERIFIED)', async () => {
  const { readFile } = await import('node:fs/promises');
  const text = await readFile(new URL('../../service/sa/hybrid/instructions-back.md', import.meta.url), 'utf8');
  assert.match(text, /Base identity fields describe the identity at rest\. Anything temporary is a state/);
  assert.match(text, /not "temporarily blonde while disguised"/);
});

test('WP1 reads fold only on stored same_as: Evan Mercer gets no alias "Regular" from a role word; identity_of keeps its age-variant meaning', () => {
  const nodes = [
    { id: 'character_evan_mercer', kind: 'characters', name: 'Evan Mercer', fields: {} },
    { id: 'character_regular', kind: 'characters', name: 'Regular', fields: { born_from: ['character_evan_mercer'] } },
    { id: 'character_regulars', kind: 'characters', name: 'regulars', fields: {} },
    { id: 'character_evan', kind: 'characters', name: 'Evan', fields: {} },
  ];
  const edges = [{ child_id: 'character_regular', parent_id: 'character_evan_mercer', relation: 'born_from' }];
  const { nodes: out, canonOf } = foldSameAs(nodes, [], edges);
  for (const id of ['character_regular', 'character_regulars', 'character_evan']) assert.equal(canonOf(id), id, `${id} is its own node`);
  assert.equal(out.find(n => n.id === 'character_evan_mercer').folded_names, undefined, 'no alias names at all without a stored same_as');
  // the same alias stored as same_as does fold, visibly
  const stored = nodes.map(n => (n.id === 'character_evan' ? { ...n, fields: { _semantic_relations: [{ relation: 'same_as', target: 'character_evan_mercer', time_points: [], basis: 'agent' }] } } : n));
  const f2 = foldSameAs(stored, [], edges);
  assert.equal(f2.canonOf('character_evan'), 'character_evan_mercer');
  assert.deepEqual(f2.nodes.find(n => n.id === 'character_evan_mercer').folded_names, ['Evan']);
  assert.equal(f2.canonOf('character_regular'), 'character_regular');
  // identity_of stays an age variant: never a fold, and the id inside it points at its canonical
  const f3 = foldSameAs([...stored, { id: 'character_evan_young', kind: 'characters', name: 'Young Evan', fields: { identity_of: 'character_evan' } }], [], edges);
  assert.equal(f3.canonOf('character_evan_young'), 'character_evan_young');
  assert.equal(f3.nodes.find(n => n.id === 'character_evan_young').fields.identity_of, 'character_evan_mercer');
});

test('WP1 media: a costume (same_body) persona gets a sheet chained from its performer\'s sheet; a transformed persona an independent one', async () => {
  const store = createStore({}, { log: () => {} });
  const P = 'project_costume', W = 'workspace_costume';
  await store.insert('sa_projects', { id: P, name: 'Masked' });
  const rows = [
    { id: 'character_bruce', kind: 'characters', name: 'Bruce Wade', fields: {}, time_points: [tpId(1)] },
    { id: 'character_nightowl', kind: 'characters', name: 'Nightowl', time_points: [tpId(2)],
      fields: { persona_of: 'character_bruce', _semantic_relations: [{ relation: 'persona_of', target: 'character_bruce', time_points: [tpId(2)], physical: 'same_body', revealed_at: null }] } },
    { id: 'character_mimic', kind: 'characters', name: 'The Mimic', time_points: [tpId(2)],
      fields: { persona_of: 'character_bruce', _semantic_relations: [{ relation: 'persona_of', target: 'character_bruce', time_points: [tpId(2)], physical: 'transformed', revealed_at: null }] } },
  ];
  for (const n of rows) await store.insert('sa_nodes', { project_id: P, level: 4, version: 1, media: [], ...n });
  for (const [i, cast] of [[1, ['character_bruce']], [2, ['character_nightowl', 'character_mimic']]])
    await store.insert('sa_time_points', { project_id: P, id: tpId(i), order: i, text: 'x', location: null, cast, props: [], media: [], dialogue: [] });
  // only the persona time point is on the workspace: the same_body persona still brings its performer, whose sheet it is made from
  await store.insert('sa_workspaces', { project_id: P, id: W, name: 'Night', output: 'film', time_points: [tpId(2)], media: {} });
  const items = (await requiredMedia(store, P, W)).filter(i => i.slot === 'cast_turnaround');
  const by = id => items.find(i => i.node === id);
  assert.ok(by('character_bruce'), 'the performer is asked for: the chained sheet starts from it');
  assert.equal(by('character_nightowl').parent, 'character_bruce');
  assert.equal(by('character_nightowl').chain, 'same_body');
  assert.equal(by('character_mimic').parent, undefined, 'transformed: an independent sheet');
  assert.equal(by('character_mimic').performer, 'character_bruce');
});

test('WP1 graph ops: persona / unpersona and alias / unalias store visible relations (same_as basis agent)', async () => {
  const { store, project_id } = await projectWithTimePoints(4);
  const add = async (id, name, tps) => store.insert('sa_nodes', { project_id, id, kind: 'characters', level: 4, version: 1, name, media: [], fields: {}, time_points: tps });
  await add('character_julie_hart', 'Julie Hart', [tpId(3), tpId(4)]);
  await add('character_officer_reed', 'Officer Reed', [tpId(1), tpId(2)]);
  await add('character_jules', 'Jules', [tpId(4)]);
  const p = await runGraphOp(store, { project_id, op: 'persona', node: 'character_officer_reed', target: 'character_julie_hart', physical: 'transformed', revealed_at: tpId(2) });
  assert.deepEqual(p.not_done, [], JSON.stringify(p));
  let reed = await store.get('sa_nodes', { project_id, id: 'character_officer_reed' });
  assert.equal(reed.fields.persona_of, 'character_julie_hart');
  assert.deepEqual(reed.fields._semantic_relations.map(r => [r.relation, r.target, r.physical, r.revealed_at]), [['persona_of', 'character_julie_hart', 'transformed', tpId(2)]]);
  const st = await readStateAt(store, project_id, { node: 'character_officer_reed', time_point: tpId(2) });
  assert.equal(st.identity_at.identity.node, 'character_officer_reed');
  assert.equal(st.identity_at.performer.node, 'character_julie_hart');
  assert.equal(st.identity_at.performer.revealed, true);
  const st1 = await readStateAt(store, project_id, { node: 'character_officer_reed', time_point: tpId(1) });
  assert.equal(st1.identity_at.performer.revealed, false, 'before the reveal');
  const u = await runGraphOp(store, { project_id, op: 'unpersona', node: 'character_officer_reed' });
  assert.deepEqual(u.not_done, []);
  reed = await store.get('sa_nodes', { project_id, id: 'character_officer_reed' });
  assert.ok(!reed.fields.persona_of && !(reed.fields._semantic_relations ?? []).some(r => r.relation === 'persona_of'));

  const a = await runGraphOp(store, { project_id, op: 'alias', node: 'character_jules', target: 'character_julie_hart' });
  assert.deepEqual(a.not_done, [], JSON.stringify(a));
  const jules = await store.get('sa_nodes', { project_id, id: 'character_jules' });
  assert.deepEqual(jules.fields._semantic_relations.map(r => [r.relation, r.target, r.basis]), [['same_as', 'character_julie_hart', 'agent']]);
  assert.equal((await store.list('sa_edges', { project_id, child_id: 'character_jules' })).length, 0, 'alias writes no born_from edge');
  const un = await runGraphOp(store, { project_id, op: 'unalias', node: 'character_jules' });
  assert.deepEqual(un.not_done, [], JSON.stringify(un));
  const after = await store.list('sa_nodes', { project_id });
  assert.equal(foldSameAs(after, []).canonOf('character_jules'), 'character_jules');
});

test('WP1 migration: today\'s heuristic folds become explicit same_as (basis migrated_heuristic); reads then match the old read exactly; idempotent', async () => {
  const store = createMemoryStore();
  const project_id = 'project_migration';
  await store.insert('sa_projects', { id: project_id, name: 'm' });
  for (let i = 1; i <= 4; i++) await store.insert('sa_time_points', { project_id, id: tpId(i), order: i, text: 't', source_span: {} });
  const seed = [
    { id: 'character_rosa_vega', name: 'Rosa Vega', time_points: [tpId(1)] },
    { id: 'character_rosa', name: 'ROSA', time_points: [tpId(2)] },
    { id: 'character_officer_reed', name: 'Officer Reed', time_points: [tpId(3)] },
    { id: 'character_reed', name: 'Reed', time_points: [tpId(3)] },
    { id: 'character_chou', name: 'Chou', time_points: [tpId(4)], fields: { born_from: ['character_madame_chou'] } },
    { id: 'character_madame_chou', name: 'Madame Chou', time_points: [tpId(4)] },
    { id: 'character_kid', name: 'Kid', time_points: [tpId(4)] },
  ];
  for (const n of seed) await store.insert('sa_nodes', { project_id, kind: 'characters', level: 4, version: 1, media: [], fields: {}, ...n });
  const before = await store.list('sa_nodes', { project_id });
  const legacy = legacySameAsCanon(before, []);
  const plan = planHeuristicSameAs(before, []);
  assert.ok(plan.length >= 3 && plan.every(p => p.relation === 'same_as' && p.basis === 'migrated_heuristic'), JSON.stringify(plan));
  const dry = await migrateHeuristicSameAs(store, project_id, { dryRun: true });
  assert.equal(dry.written.length, 0); assert.equal((await store.list('sa_nodes', { project_id })).filter(n => n.fields?._semantic_relations).length, 0, 'dry run writes nothing');
  const res = await migrateHeuristicSameAs(store, project_id);
  assert.equal(res.written.length, plan.length);
  const after = await store.list('sa_nodes', { project_id });
  const { canonOf } = foldSameAs(after, []);
  for (const n of before) assert.equal(canonOf(n.id), legacy(n.id), `${n.id}: same canonical as the old read`);
  assert.equal((await migrateHeuristicSameAs(store, project_id, { dryRun: true })).planned.length, 0, 'idempotent');
  // each migrated fold is removable with unalias
  const un = await runGraphOp(store, { project_id, op: 'unalias', node: 'character_reed' });
  assert.deepEqual(un.not_done, [], JSON.stringify(un));
  assert.equal(foldSameAs(await store.list('sa_nodes', { project_id }), []).canonOf('character_reed'), 'character_reed');
});
