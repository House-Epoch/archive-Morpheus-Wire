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
