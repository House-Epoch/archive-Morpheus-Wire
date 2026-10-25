// Every model call the studio sends must use pop-culture examples only: no project name may reach a model prompt.
// Assembles Tier 1 (system message) + Tier 2 (graph snapshot) with the existing builders, for every call type, from a small
// fake graph whose names are pop-culture. Nothing from a real project is in the fake graph, so a hit is a fixed example.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { loadDefs, rosterBlock } from './schema.mjs';
import { bindingTier1s } from './binding.mjs';
import { graphNoteTier1s } from './graph-note.mjs';
import { meshTier1s } from './graph-note-mesh.mjs';
import { timeGraphTier1 } from '../pregraph.mjs';

const FORBIDDEN = ['Julie', 'Evan', 'Mercer', 'Grant', 'Last Light', 'June Bell', 'Reed', 'Shah', 'Leena', 'Crane', 'Hale'];
const escapeRe = text => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const HITS = FORBIDDEN.map(word => [word, new RegExp(`(?<![\\p{L}\\p{N}])${escapeRe(word)}(?![\\p{L}\\p{N}])`, 'giu')]);
/** Whole-word, case-insensitive hits of the forbidden names in a text: [{word, text}]. */
export function projectNameHits(text) {
  const hits = [];
  for (const [word, re] of HITS) for (const m of String(text).matchAll(re)) hits.push({ word, text: m[0] });
  return hits;
}

// Story Atom's own definitions (read through STAGE2_SA_ROOT) were checked: none of them puts a project name into a prompt, so
// nothing is skipped. If one ever does, skip only that source here with its file:line in a TODO, never the whole check.
const defs = await loadDefs();

// A small fake graph of pop-culture nodes: two characters with a shared surname, two places, one prop, one time point.
const NODES = [
  { id: defs.nodeId('characters', 'Batman'), kind: 'characters', name: 'Batman' },
  { id: defs.nodeId('characters', 'Bruce Wayne'), kind: 'characters', name: 'Bruce Wayne' },
  { id: defs.nodeId('characters', 'Tony Stark'), kind: 'characters', name: 'Tony Stark' },
  { id: defs.nodeId('characters', 'Captain Jack Sparrow'), kind: 'characters', name: 'Captain Jack Sparrow' },
  { id: defs.nodeId('locations', 'Wayne Manor'), kind: 'locations', name: 'Wayne Manor' },
  { id: defs.nodeId('locations', 'Central Perk'), kind: 'locations', name: 'Central Perk' },
  { id: defs.nodeId('props', 'Batarang'), kind: 'props', name: 'Batarang' },
];

// Every call type with the Tier 2 text it is sent with. Time graph has no graph yet (no Tier 2).
const callTypes = () => {
  const tier2 = rosterBlock(NODES, { defs });
  const all = [['time_graph', timeGraphTier1(defs), '']];
  for (const [callType, tier1] of Object.entries(bindingTier1s(defs))) all.push([callType, tier1, tier2]);
  for (const [callType, tier1] of Object.entries(graphNoteTier1s(defs))) all.push([callType, tier1, tier2]);
  for (const [callType, tier1] of Object.entries(meshTier1s(defs))) all.push([`mesh ${callType}`, tier1, tier2]);
  return all;
};

test('the fake graph is pop-culture only (the check itself is sound)', () => {
  assert.deepEqual(projectNameHits('Batman meets Tony Stark at Wayne Manor and Central Perk.'), []);
  assert.equal(projectNameHits('Julie and the June Bell case').length, 2);
  assert.equal(projectNameHits('a Reedy plan').length, 0, 'whole words only');
});

test('every call type the studio sends is built', () => {
  const all = callTypes();
  assert.ok(all.some(([t]) => t === 'time_graph'));
  assert.ok(all.some(([t]) => t === 'binding_characters'));
  assert.ok(all.some(([t]) => t === 'binding_reconcile_wardrobe'));
  assert.ok(all.some(([t]) => t === 'binding_mergecheck_locations'));
  assert.ok(all.some(([t]) => t === 'binding_mentions_characters'));
  assert.ok(all.some(([t]) => t.startsWith('graph_note')));
  assert.ok(all.length >= 20, `only ${all.length} call types`);
});

for (const [callType, tier1, tier2] of callTypes()) {
  test(`no project name in the prompt of ${callType} (Tier 1 + Tier 2)`, () => {
    const hits = projectNameHits(`${tier1}\n${tier2}`);
    assert.deepEqual(hits, [], `${callType} has project names: ${hits.map(h => `"${h.text}"`).join(', ')}`);
  });
}
