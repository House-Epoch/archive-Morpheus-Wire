import './test-fast-image-gate.mjs';   // first: no real 10 s image spacing in tests
import test from 'node:test';
import assert from 'node:assert/strict';
import { foldCharacters, parentPlaces } from './tool-helpers.mjs';
import { allIdentitiesNeeds } from './chat-tools/create-cover.mjs';

const P = 'project_orchid_gambit';

// The Orchid cast as story_atom_find returns it (node id, name, kind) and the born_from parents from story_atom_graph.
const CAST = [
  ['chou', 'Chou'], ['madame_chou', 'Madame Chou'], ['mei', 'Mei'], ['madame_chou_mei', 'Madame Chou Mei'],
  ['zhao', 'Zhao'], ['commander_zhao', 'Commander Zhao'], ['wan', 'Wan'], ['sister_wan', 'SISTER WAN'],
  ['the_aide', 'the aide'], ['zhaos_aide', "Zhao's aide"], ['aide', 'Aide'], ['house_clerk_a', 'a house clerk'],
  ['the_house_clerk', 'the house clerk'], ['clerk', 'clerk'],
].map(([id, name]) => ({ id: 'character_' + id, name, kind: 'characters' }));
const PARENTS = {
  character_chou: ['character_madame_chou'],
  character_mei: ['character_madame_chou_mei'],
  character_zhao: ['character_commander_zhao'],
  character_wan: ['character_sister_wan'],
  character_the_aide: ['character_aide'],
  character_zhaos_aide: ['character_aide'],
  character_house_clerk_a: ['character_the_house_clerk'],
};

// A fake ctx answering the reads allIdentitiesNeeds makes. `graphFails` makes story_atom_graph throw (the parents map unavailable).
function fakeCtx({ nodes = CAST, parents = PARENTS, graphFails = false, pictured = [] } = {}) {
  const media = new Map(pictured.map(id => [id, [{ role: 'icon', media_id: 'media_' + id.replace(/\W/g, '').padEnd(32, '0') }]]));
  return {
    async sa(name, args) {
      if (name === 'story_atom_find') return { structuredContent: { nodes: nodes.filter(n => !args.kind || n.kind === args.kind) } };
      if (name === 'story_atom_node') {
        const n = nodes.find(x => x.id === args.node);
        if (!n) throw new Error('node_not_found');
        return { structuredContent: { node: n, media: media.get(n.id) ?? [] } };
      }
      if (name === 'story_atom_graph') {
        if (graphFails) throw new Error('graph unavailable');
        return { structuredContent: { nodes, parents, time_points: [], semantic: [] } };
      }
      throw new Error('unexpected ' + name);
    },
  };
}

const CANON = ['Madame Chou', 'Madame Chou Mei', 'Commander Zhao', 'SISTER WAN', 'Aide', 'the house clerk', 'clerk'];
const CANON_IDS = ['madame_chou', 'madame_chou_mei', 'commander_zhao', 'sister_wan', 'aide', 'the_house_clerk', 'clerk'].map(id => 'character_' + id);

test('foldCharacters returns exactly the seven Orchid identities, in list order, with their alias names', () => {
  const folded = foldCharacters(CAST, PARENTS);
  assert.deepEqual(folded.map(c => c.name), CANON);
  assert.deepEqual(folded.map(c => c.id), CANON_IDS);
  const aliasesOf = name => folded.find(c => c.name === name).aliases;
  assert.deepEqual(aliasesOf('Madame Chou'), ['Chou']);
  assert.deepEqual(aliasesOf('Madame Chou Mei'), ['Mei']);
  assert.deepEqual(aliasesOf('Commander Zhao'), ['Zhao']);
  assert.deepEqual(aliasesOf('SISTER WAN'), ['Wan']);
  assert.deepEqual(aliasesOf('Aide'), ['the aide', "Zhao's aide"]);
  assert.deepEqual(aliasesOf('the house clerk'), ['a house clerk']);
  assert.deepEqual(aliasesOf('clerk'), []);
});

test('foldCharacters keeps the node fields and accepts node-style ids', () => {
  const list = [{ node: 'a', name: 'Ann', kind: 'characters', count: 3 }, { node: 'b', name: 'Annie', kind: 'characters', count: 1 }];
  const folded = foldCharacters(list, { b: ['a'] });
  assert.deepEqual(folded, [{ node: 'a', name: 'Ann', kind: 'characters', count: 3, aliases: ['Annie'] }]);
});

test('foldCharacters ignores parents outside the list and folds a cycle into its earliest member', () => {
  const list = [{ id: 'x', name: 'X' }, { id: 'y', name: 'Y' }, { id: 'z', name: 'Z' }];
  // y -> z -> y is a cycle (y is earlier in the list than z, so y is canonical); x's parent is not a listed character.
  const folded = foldCharacters(list, { x: ['location_9'], y: ['z'], z: ['y'] });
  assert.deepEqual(folded.map(c => [c.id, c.aliases]), [['x', []], ['y', ['Z']]]);
});

test('foldCharacters with no parents map returns every character unfolded', () => {
  const folded = foldCharacters(CAST, undefined);
  assert.equal(folded.length, CAST.length);
  assert.ok(folded.every(c => c.aliases.length === 0));
});

test('the cover gate asks for one identity picture per identity, not per alias', async () => {
  const idle = await allIdentitiesNeeds(fakeCtx(), P);
  assert.equal(idle.ready, false);
  assert.equal(idle.cast.length, 7);
  assert.deepEqual(idle.missing_cast, CANON);
  assert.equal(idle.needs.length, 7);
  assert.ok(!idle.needs.some(n => /^(Chou|Mei|Zhao|Wan|the aide|Zhao's aide|a house clerk)'s/.test(n)), idle.needs.join(' | '));
  assert.ok(idle.needs.includes("Madame Chou's identity picture"));

  // Pictures on the seven identities alone are enough: the aliases never need their own.
  const pictured = CANON_IDS;
  const done = await allIdentitiesNeeds(fakeCtx({ pictured }), P);
  assert.equal(done.ready, true);
  assert.deepEqual(done.missing_cast, []);
});

test('the cover gate keeps the unfolded cast when the graph parents are unavailable', async () => {
  const r = await allIdentitiesNeeds(fakeCtx({ graphFails: true }), P);
  assert.equal(r.cast.length, CAST.length);
});

// Orchid's places as story_atom_node returns them: a room inside another place names it in fields.parent (Nik 2026-10-30: the graph
// shows "not the nested only the parent").
const PLACES = [
  ['lu_xian_pavilion', 'LU XIAN PAVILION', null], ['lu_xian_pavilion_grand_hall', 'Lu Xian Pavilion - Grand Hall', 'location_lu_xian_pavilion'],
  ['grand_hall', 'Grand Hall', 'location_lu_xian_pavilion'], ['lin_s_flower_shop', "Lin's Flower Shop", null],
  ['lin_s_shed', "Lin's shed", 'location_lin_s_flower_shop'], ['quay', 'QUAY', ''],
].map(([id, name, parent]) => ({ id: 'location_' + id, name, kind: 'locations', fields: parent === null ? {} : { parent } }));

test('parentPlaces keeps only the places with no parent, in list order; a failed read keeps the place', () => {
  const kept = parentPlaces(PLACES, p => p);
  assert.deepEqual(kept.map(p => p.name), ['LU XIAN PAVILION', "Lin's Flower Shop", 'QUAY']);
  assert.deepEqual(parentPlaces(PLACES, () => null).length, PLACES.length);
  assert.deepEqual(parentPlaces(undefined, p => p), []);
});

test('the identity gate asks for pictures of the parent places only, never the rooms inside them', async () => {
  const r = await allIdentitiesNeeds(fakeCtx({ nodes: [...CAST, ...PLACES] }), P);
  assert.deepEqual(r.locations.map(l => l.name), ['LU XIAN PAVILION', "Lin's Flower Shop", 'QUAY']);
  assert.deepEqual(r.missing_locations, ['LU XIAN PAVILION', "Lin's Flower Shop", 'QUAY']);
  assert.ok(!r.needs.some(n => /Grand Hall|shed/.test(n)), r.needs.join(' | '));
  const done = await allIdentitiesNeeds(fakeCtx({ nodes: [...CAST, ...PLACES], pictured: [...CANON_IDS, 'location_lu_xian_pavilion', 'location_lin_s_flower_shop', 'location_quay'] }), P);
  assert.equal(done.ready, true);
});

test('the references check asks about the most used top-level place, never a room inside it', async () => {
  const { referencesNeeds } = await import('./chat-tools/create-cover.mjs');
  // The Grand Hall is used most but sits inside the pavilion; the pavilion has no words and no picture.
  const places = PLACES.map(p => ({ ...p, time_points: p.id === 'location_grand_hall' ? 40 : p.id === 'location_lu_xian_pavilion' ? 20 : 1 }));
  const needs = await referencesNeeds(fakeCtx({ nodes: [...CAST, ...places], pictured: CANON_IDS }), P);
  assert.ok(!needs.some(n => /Grand Hall/.test(n)), needs.join(' | '));
  assert.ok(needs.some(n => /LU XIAN PAVILION/.test(n)), needs.join(' | '));
});
