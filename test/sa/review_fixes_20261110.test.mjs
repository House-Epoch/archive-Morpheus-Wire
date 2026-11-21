// Review fixes (2026-11-10): handle stripping only for issued handles; a stored manifest gets its performer from persona_of;
// a staging with no visible list is not labelled as known visibility; "nothing stated" does not swallow a multi-clause value.
import test from 'node:test';
import assert from 'node:assert/strict';
import { dropHandles, scrubValue } from '../../service/sa/hybrid/writer.mjs';
import { frameManifest } from '../../service/sa/frame-manifest.mjs';

test('an entity keeps its own name; a composed name loses a leftover handle', async () => {
  assert.equal(dropHandles('P13 confines Evan (L03)'), 'confines Evan');
  const { projectWithTimePoints } = await import('../helpers/project.mjs');
  const { writeHybridGraph } = await import('../../service/sa/hybrid/writer.mjs');
  const x = await projectWithTimePoints(1);
  const tp1 = 'time_point_0001';
  const input = { source_id: 'source_0001', text: 'x', marked: '', points: [{ n: 1, id: '0001', tp_id: tp1, text: 'words', start: 0, end: 1 }] };
  const node = (kind, id, fields) => ({ kind, id, fields, time_points: '0001' });
  const graph = { people: [], places: [], lanes: [], time_points: [], nodes: [node('props', 'prop.p38_pistol', { name: 'P38 pistol', look: null, names: ['P38 pistol'], states: [] })] };
  await writeHybridGraph(x.store, x.project_id, graph, { input, run: 'build' });
  const prop = (await x.store.list('sa_nodes', { project_id: x.project_id })).find(r => r.kind === 'props');
  assert.equal(prop?.name, 'P38 pistol');
});

test('a value with a real clause is kept; a bare "nothing visible" is not a value', () => {
  const V = v => ({ v, basis: 'evidence', quote: '' });
  assert.equal(scrubValue(V('No hat; a scar visible')).dropped, null);
  assert.equal(scrubValue(V('None visible')).value.v, '');
  assert.equal(scrubValue(V('No tattoos visible')).value.v, '');
});

const tp = 'time_point_0001';
const nodes = [
  { id: 'character_julie_hart', kind: 'characters', name: 'Julie Hart', fields: {}, time_points: [tp] },
  { id: 'character_officer_reed', kind: 'characters', name: 'Officer Reed', time_points: [tp], fields: { persona_of: 'character_julie_hart', _semantic_relations: [{ relation: 'persona_of', target: 'character_julie_hart', time_points: [tp], physical: 'transformed', revealed_at: tp }] } },
  { id: 'information_staging', kind: 'information', name: 'staging', time_points: [tp], fields: { staging: { [tp]: { shot: 'wide', angle: 'eye level' } } } },
];

test('a stored manifest with no performer gets it from persona_of; one that names a performer keeps it', () => {
  const stored = { visible: [{ node: 'character_officer_reed', performer: null }, { node: 'character_julie_hart', performer: 'someone_else' }], source: 'spatial' };
  const m = frameManifest({ id: tp, cast: ['character_officer_reed'], frame_manifest: stored }, { nodes });
  assert.equal(m.source, 'spatial');
  assert.equal(m.visible[0].performer, 'character_julie_hart');
  assert.equal(m.visible[1].performer, 'someone_else');
});

test('a staging with no visible list is labelled time_point, not staging', () => {
  const m = frameManifest({ id: tp, cast: ['character_officer_reed'] }, { nodes });
  assert.equal(m.source, 'time_point');
  assert.equal(m.visible[0].node, 'character_officer_reed');
  assert.equal(m.visible[0].performer, 'character_julie_hart');
  assert.equal(m.camera.shot, 'wide');
});

// 2026-11-09 Julie build: a retry re-minted ids (character_julie_hart -> character_julie_hart_2) because the row key holds the
// roster handle, and a fresh roster call numbered the same people differently.
test('a rerun that hands the same person another roster handle keeps the node id', async () => {
  const { projectWithTimePoints } = await import('../helpers/project.mjs');
  const { writeHybridGraph } = await import('../../service/sa/hybrid/writer.mjs');
  const x = await projectWithTimePoints(1);
  const P = x.project_id;
  const input = { source_id: 'source_0001', text: 'x', marked: '', points: [{ n: 1, id: '0001', tp_id: 'time_point_0001', text: 'words', start: 0, end: 1 }] };
  const person = (id, name) => ({ id, name, roster: true, members: [id], names: [name], tps: '0001', tp_count: 1, kind: 'person', aka: [], persona_of: null });
  const cnode = (id, name) => ({ kind: 'characters', id, fields: { name, person_kind: 'person', aka: [], persona_of: null, count: 1, identity: null, wardrobe: [] }, time_points: '0001' });
  const graph = order => ({ people: order.map(([h, n]) => person(h, n)), places: [], lanes: [], time_points: [], nodes: order.map(([h, n]) => cnode(h, n)) });
  await writeHybridGraph(x.store, P, graph([['P01', 'Julie Hart'], ['P02', 'Evan Mercer']]), { input, run: 'build' });
  const ids = async () => (await x.store.list('sa_nodes', { project_id: P }, { includeRetired: true })).filter(r => r.kind === 'characters').map(r => r.id).sort();
  assert.deepEqual(await ids(), ['character_evan_mercer', 'character_julie_hart']);
  await x.store.update('sa_nodes', { project_id: P, id: 'character_julie_hart' }, { media: [{ media_id: 'media_1', role: 'sheet' }] });
  // the retry: the same two people, numbered the other way round, plus a newcomer
  await writeHybridGraph(x.store, P, graph([['P01', 'Evan Mercer'], ['P02', 'Julie Hart'], ['P03', 'Ben Russo']]), { input, run: 'retry' });
  assert.deepEqual(await ids(), ['character_ben_russo', 'character_evan_mercer', 'character_julie_hart']);
  const julie = await x.store.get('sa_nodes', { project_id: P, id: 'character_julie_hart' });
  assert.equal(julie.name, 'Julie Hart');
  assert.equal(julie.fields._retired, undefined);
  // the link stays on the same node; the rewrite marks it stale as any changed node does (here only the handle changed)
  assert.deepEqual(julie.media.map(m => m.media_id), ['media_1'], 'the media link is still on the same node');
  assert.equal(julie.fields.hybrid_id, 'P02');
});

test('the fold migration leaves out a fold the owner skipped, and writes the rest', async () => {
  const { projectWithTimePoints } = await import('../helpers/project.mjs');
  const { migrateHeuristicSameAs } = await import('../../service/sa/migrations/same-as-heuristic.mjs');
  const x = await projectWithTimePoints(2);
  const P = x.project_id, t1 = 'time_point_0001';
  const add = (id, name) => x.store.insert('sa_nodes', { project_id: P, id, kind: 'characters', level: 4, version: 1, name, media: [], fields: {}, time_points: [t1] });
  await add('character_evan_mercer', 'Evan Mercer'); await add('character_evan', 'Evan');
  await add('character_julie_hart', 'Julie Hart'); await add('character_julie', 'Julie');
  const all = await migrateHeuristicSameAs(x.store, P, { dryRun: true });
  assert.deepEqual(all.planned.map(p => p.node).sort(), ['character_evan', 'character_julie']);
  const dry = await migrateHeuristicSameAs(x.store, P, { dryRun: true, skip: ['character_evan'] });
  assert.deepEqual(dry.planned.map(p => p.node), ['character_julie']);
  await migrateHeuristicSameAs(x.store, P, { skip: ['character_evan'] });
  const rel = async id => ((await x.store.get('sa_nodes', { project_id: P, id })).fields?._semantic_relations ?? []).filter(r => r.relation === 'same_as').map(r => r.target);
  assert.deepEqual(await rel('character_julie'), ['character_julie_hart']);
  assert.deepEqual(await rel('character_evan'), []);
});
