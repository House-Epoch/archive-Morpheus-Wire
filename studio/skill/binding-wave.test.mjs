// EXP-022: the frozen prefix, the union answer form, the procedures and the as-named writes.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { indexGraph, unionFormat, cachedPrefix, procText, bindingModeOf, BINDING_MODES, parentEnv, planPyramid, answerFormat } from './binding.mjs';
import { renderTimeGraph, buildKey, lensPrefixC0, lensPrefixC3, LENSES } from './binding-wave.mjs';
import { loadDefs } from './schema.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
if (!process.env.STAGE2_SA_ROOT) {
  const guess = path.resolve(here, '../../../../storyatom/storyatom-cloud-mcp-commit');
  if (fs.existsSync(guess)) process.env.STAGE2_SA_ROOT = guess;
}
const defs = await loadDefs();

// a small pop-culture graph as story_atom_graph returns it (nodes deliberately out of order)
const SC = {
  time_points: [
    { id: 'time_point_0002', order: 2, text: 'He sits at the counter.  "Hello," she says.' },
    { id: 'time_point_0001', order: 1, text: 'Tony Stark walks into Central Perk.' },
  ],
  nodes: [
    { id: 'location_counter', kind: 'locations', name: 'counter', time_points: ['time_point_0002'], fields: {} },
    { id: 'character_tony_stark', kind: 'characters', name: 'Tony Stark', time_points: ['time_point_0001'], fields: { appearance: 'red suit' } },
    { id: 'location_central_perk', kind: 'locations', name: 'Central Perk', time_points: ['time_point_0001'], fields: {} },
    { id: 'dialogue_hello', kind: 'dialogue', name: 'Hello', time_points: ['time_point_0002'], fields: { notes: 'spoken_by: she' } },
    { id: 'information_time_point_0002_notes', kind: 'information', name: 'time_point_0002 notes', time_points: ['time_point_0002'], fields: { notes: 'mentions: ["He","she"]' } },
  ],
  parents: {}, semantic: [{ node: 'dialogue_hello', relation: 'spoken_by', target: 'character_tony_stark', time_points: ['time_point_0002'] }],
};

test('the frozen Time Graph is byte-identical for the same graph, whatever the node order', () => {
  const a = renderTimeGraph(indexGraph(SC));
  const b = renderTimeGraph(indexGraph({ ...SC, nodes: [...SC.nodes].reverse(), time_points: [...SC.time_points].reverse() }));
  assert.equal(a, b);
  assert.ok(a.indexOf('[time_point_0001]') < a.indexOf('[time_point_0002]'), 'time points in story order');
  assert.match(a, /character_tony_stark \| Tony Stark \| appearance: red suit/);
  assert.match(a, /places: location_counter/);
  assert.match(a, /dialogue_hello: spoken_by character_tony_stark; notes: spoken_by: she/);
  assert.match(a, /mentions: mention:time_point_0002:he \("He"\), mention:time_point_0002:she \("she"\)/, 'time point mentions carry the key mentions.mjs uses');
  assert.doesNotMatch(a, /\d{4}-\d{2}-\d{2}T/, 'no timestamps');
});

test('one prefix and one key per build: the cached prefix and its key depend only on the graph', () => {
  const p1 = cachedPrefix(defs, indexGraph(SC)), p2 = cachedPrefix(defs, indexGraph(SC));
  assert.equal(p1, p2);
  assert.equal(buildKey('project_x', p1), buildKey('project_x', p2));
  assert.ok(buildKey('project_x', p1).length <= 64);
  assert.ok(p1.startsWith('STORY ATOM - GRAPH BINDING.'), 'the shared method comes first');
});

test('the union answer form holds every binding call, each key nullable, and is the same object for every call', () => {
  const u = unionFormat(defs, null);
  assert.deepEqual(u.required, Object.keys(u.properties));
  for (const t of ['binding_characters', 'binding_locations', 'binding_time_of_day', 'binding_dialogue', 'binding_action', 'binding_wardrobe',
    'binding_mentions_characters', 'binding_mentions_locations', 'binding_mergecheck_characters', 'binding_mergecheck_locations']) {
    assert.deepEqual(u.properties[t].anyOf[1], { type: 'null' }, t);
    assert.deepEqual(u.properties[t].anyOf[0], answerFormat(defs, t, null), t);
  }
  assert.equal(JSON.stringify(unionFormat(defs, null)), JSON.stringify(u));
});

test('every call over the cached prefix has a procedure (reconcile keeps its classic prompt)', () => {
  for (const t of ['binding_characters', 'binding_locations', 'binding_time_of_day', 'binding_dialogue', 'binding_action', 'binding_wardrobe',
    'binding_mentions_characters', 'binding_mentions_locations', 'binding_mergecheck_characters', 'binding_mergecheck_locations']) assert.match(procText(t), /^PROCEDURE: /, t);
  assert.equal(procText('binding_reconcile_wardrobe'), null);
  assert.doesNotMatch(procText('binding_mergecheck_locations'), /\{\{/, 'placeholders filled');
});

test('binding mode: rounds unless a known mode is set', () => {
  assert.equal(bindingModeOf({ config: {} }), 'rounds');
  assert.equal(bindingModeOf({ config: { bindingMode: 'nope' } }), 'rounds');
  for (const m of BINDING_MODES) assert.equal(bindingModeOf({ config: { bindingMode: m } }), m);
});

test('as named (EJ, no remapping): a parent claim on a merged twin lands on the twin and points at the node it names', () => {
  const g = indexGraph({
    time_points: [{ id: 'time_point_0001', order: 1, text: 'x' }],
    nodes: [
      { id: 'location_bar', kind: 'locations', name: 'the bar', time_points: ['time_point_0001'], fields: {} },
      { id: 'location_cheers', kind: 'locations', name: 'Cheers', time_points: ['time_point_0001'], fields: {} },
      { id: 'location_stool', kind: 'locations', name: 'stool', time_points: ['time_point_0001'], fields: {} },
    ],
    parents: {}, semantic: [{ node: 'location_bar', relation: 'same_as', target: 'location_cheers', time_points: ['time_point_0001'] }],
  });
  const cand = [{ node: 'location_stool', parent: 'location_bar', evidence: 'a stool at the bar', time_point: 'time_point_0001' }];
  // EXP-021 (02f0a55) made parent edges literal in every mode: the twin it names, never remapped to the canonical
  assert.deepEqual(planPyramid(cand, parentEnv(g)).winners.map(w => [w.place, w.parent]), [['location_stool', { id: 'location_bar' }]]);
  assert.deepEqual(planPyramid(cand, parentEnv(g, { asNamed: true })).winners.map(w => [w.place, w.parent]), [['location_stool', { id: 'location_bar' }]]);
});

test('PLAN-007 prefixes: C3 is C0 plus the wave 3 outputs, in lens order', () => {
  const c0 = lensPrefixC0(indexGraph(SC));
  assert.match(c0, /^# STORYATOM CONSTITUTIONAL FRAMING/);
  assert.match(c0, /THIS BUILD'S PREFIX C0/);
  const c3 = lensPrefixC3(c0, { '8B_locations': { locations: [] }, '8A_characters': { characters: [] } });
  assert.ok(c3.startsWith(c0));
  assert.ok(c3.indexOf('8A_characters') < c3.indexOf('8B_locations') && c3.indexOf('8B_locations') < c3.indexOf('8C_props'));
  assert.deepEqual(LENSES.wave3.map(l => l.item), ['characters', 'locations', 'props']);
});
