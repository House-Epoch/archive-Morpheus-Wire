import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mergeNodes, mergeOf, unmergeNodes, unmergeOf } from './node-merge.mjs';
import { graphEdit } from './skills/graph-edit/index.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_orchid_rebuild';

// Story Atom as the graph edit reads and writes it: two characters that share a name (only the pin can tell them apart), a third
// character, and a culture node a character's born_from also holds.
function world({ building = null, refuse = false, parents = {} } = {}) {
  const N = {
    character_madi: { node: 'character_madi', kind: 'characters', name: 'Madi Chou', version: 1, fields: {}, time_point_ids: [] },
    character_madame: { node: 'character_madame', kind: 'characters', name: 'Madame Chou', version: 4, fields: {}, time_point_ids: [] },
    character_madame_2: { node: 'character_madame_2', kind: 'characters', name: 'Madame Chou', version: 1, fields: {}, time_point_ids: [] },
    culture_tea: { node: 'culture_tea', kind: 'culture', name: 'Tea House', version: 1, fields: {}, time_point_ids: [] },
  };
  const Pa = structuredClone(parents);
  const calls = [], store = createMemoryStore();
  const ctx = {
    project: P, person: { id: 'u1' }, store, activeBuild: () => building,
    async sa(name, args) {
      calls.push({ name, args });
      if (name === 'story_atom_find') return { structuredContent: { nodes: Object.values(N).filter(n => n.name.toLowerCase().includes(String(args.query).toLowerCase())).map(n => ({ node: n.node, kind: n.kind, name: n.name })) } };
      if (name === 'story_atom_node') {
        const n = N[args.node];
        return n ? { structuredContent: { project_id: P, node: structuredClone(n), semantic_relations: [] } } : { isError: true, content: [{ type: 'text', text: 'That node was not found.' }] };
      }
      if (name === 'story_atom_graph') {
        return { structuredContent: { project_id: P, nodes: Object.values(N).map(n => ({ id: n.node, kind: n.kind, name: n.name, version: n.version, fields: {} })), parents: structuredClone(Pa), semantic: [] } };
      }
      if (name === 'story_atom_change') {
        if (refuse) return { structuredContent: { written: [], rejected: [{ kind: 'invalid_form', message: 'write_conflict' }] } };
        for (const e of args.forms.characters ?? []) if ('born_from' in e) Pa[e.node] = [...e.born_from];
        return { structuredContent: { written: [], rejected: [] } };
      }
      throw new Error('unexpected ' + name);
    },
  };
  return { ctx, store, N, Pa, calls, writes: () => calls.filter(c => c.name === 'story_atom_change') };
}
const merge = (w, body) => mergeNodes({ ctx: w.ctx, store: w.store, user: 'u1', project: P, body, graphEdit });
const unmerge = (w, body) => unmergeNodes({ ctx: w.ctx, store: w.store, user: 'u1', project: P, body, graphEdit });

test('mergeOf / unmergeOf: node ids only, and never the same node twice; anything else is a 400', () => {
  assert.deepEqual(mergeOf({ node: 'character_madi', into: 'character_madame' }), { node: 'character_madi', into: 'character_madame' });
  assert.deepEqual(mergeOf({ keep: 'character_madame', merge: 'character_madi' }), { node: 'character_madi', into: 'character_madame' });
  assert.deepEqual(unmergeOf({ node: 'character_madi' }), { node: 'character_madi' });
  for (const body of [{ node: 'Madi Chou', into: 'character_madame' }, { node: '', into: 'character_madame' }, { node: 'character_madi/../x', into: 'character_madame' }, null]) {
    assert.throws(() => mergeOf(body), e => e.status === 400 && e.message === 'invalid_node', JSON.stringify(body));
  }
  for (const into of ['', 'Madame Chou', undefined]) assert.throws(() => mergeOf({ node: 'character_madi', into }), e => e.status === 400 && e.message === 'invalid_into');
  assert.throws(() => mergeOf({ node: 'character_madi', into: 'character_madi' }), e => e.status === 400 && e.message === 'same_node');
  assert.throws(() => unmergeOf({ node: 'x y' }), e => e.status === 400 && e.message === 'invalid_node');
});

test('mergeNodes: the dragged character comes from exactly the pinned target, other parents stay, and the chat records it', async () => {
  const w = world({ parents: { character_madi: ['culture_tea'] } });
  const out = await merge(w, { node: 'character_madi', into: 'character_madame_2' });
  assert.deepEqual(out, { merged: true, node: 'character_madi', into: 'character_madame_2', tell: 'Madi Chou and Madame Chou are now one person.' });
  assert.deepEqual(w.writes().map(c => c.args.forms), [{ characters: [{ node: 'character_madi', expected_version: 1, born_from: ['culture_tea', 'character_madame_2'] }] }]);
  assert.deepEqual(w.Pa, { character_madi: ['culture_tea', 'character_madame_2'] });
  const chat = await w.store.readChat('u1', P);
  assert.equal(chat.length, 2);
  assert.equal(chat[0].role, 'user');
  assert.equal(chat[0].content, 'Madi Chou and Madame Chou are the same person.');
  assert.deepEqual({ node: chat[0].node_merge.node, into: chat[0].node_merge.into }, { node: 'character_madi', into: 'character_madame_2' });
  assert.equal(chat[1].role, 'assistant');
  assert.equal(chat[1].content, 'Madi Chou and Madame Chou are now one person.');
});

test('unmergeNodes: both directions of the character link go, the culture parent stays, and the chat records it', async () => {
  const w = world({ parents: { character_madi: ['culture_tea', 'character_madame'], character_madame_2: ['character_madi'] } });
  const out = await unmerge(w, { node: 'character_madi' });
  assert.deepEqual(out, { unmerged: true, node: 'character_madi', tell: 'Madi Chou is its own person again.' });
  assert.deepEqual(w.Pa, { character_madi: ['culture_tea'], character_madame_2: [] });
  const chat = await w.store.readChat('u1', P);
  assert.deepEqual(chat.map(e => [e.role, e.content]), [['user', 'Madi Chou is a different person.'], ['assistant', 'Madi Chou is its own person again.']]);
  assert.equal(chat[0].node_unmerge.node, 'character_madi');
});

test('mergeNodes / unmergeNodes: while the story is building nothing is written (409 story_building)', async () => {
  const w = world({ building: { project: P, status: 'running' } });
  await assert.rejects(merge(w, { node: 'character_madi', into: 'character_madame' }), e => e.status === 409 && e.message === 'story_building');
  await assert.rejects(unmerge(w, { node: 'character_madi' }), e => e.status === 409 && e.message === 'story_building');
  assert.equal(w.writes().length, 0);
  assert.equal((await w.store.readChat('u1', P)).length, 0);
});

test('mergeNodes: a cycle is a 422 with plain words, and the chat records nothing', async () => {
  const w = world({ parents: { character_madame: ['character_madi'] } });
  await assert.rejects(merge(w, { node: 'character_madi', into: 'character_madame' }),
    e => e.status === 422 && e.message === 'merge_refused' && /Madame Chou already comes from Madi Chou/.test(e.detail));
  assert.equal(w.writes().length, 0);
  assert.equal((await w.store.readChat('u1', P)).length, 0);
});

test('mergeNodes / unmergeNodes: a refused write is a 422 with plain words', async () => {
  const w = world({ refuse: true, parents: { character_madame_2: ['character_madi'] } });
  await assert.rejects(merge(w, { node: 'character_madi', into: 'character_madame' }), e => e.status === 422 && e.message === 'merge_refused' && /story changed/.test(e.detail));
  await assert.rejects(unmerge(w, { node: 'character_madi' }), e => e.status === 422 && e.message === 'unmerge_refused' && /story changed/.test(e.detail));
  assert.equal((await w.store.readChat('u1', P)).length, 0);
});

test('mergeNodes / unmergeNodes: a node that is gone is a 404, never swapped for another by name', async () => {
  const w = world();
  await assert.rejects(merge(w, { node: 'character_gone', into: 'character_madame' }), e => e.status === 404 && e.message === 'node_not_found');
  await assert.rejects(merge(w, { node: 'character_madi', into: 'character_gone' }), e => e.status === 404 && e.message === 'node_not_found');
  await assert.rejects(unmerge(w, { node: 'character_gone' }), e => e.status === 404 && e.message === 'node_not_found');
  w.N.character_madame.retired = true;
  await assert.rejects(merge(w, { node: 'character_madi', into: 'character_madame' }), e => e.status === 404 && e.message === 'node_not_found');
  assert.equal(w.writes().length, 0);
});

test('external graphEdit fold: accepts keep/merge aliases, skips chat turn gate, and disambiguates cross-kind same-named nodes', async () => {
  const w = world();
  w.N.location_bus_number_42 = { node: 'location_bus_number_42', kind: 'locations', name: 'Bus number 42', version: 1, fields: {}, time_point_ids: ['time_point_0001'] };
  w.N.prop_bus_number_42 = { node: 'prop_bus_number_42', kind: 'props', name: 'Bus number 42', version: 1, fields: {}, time_point_ids: ['time_point_0001', 'time_point_0002'] };
  w.N.location_bus_42 = { node: 'location_bus_42', kind: 'locations', name: 'BUS 42', version: 1, fields: {}, time_point_ids: ['time_point_0002'] };
  const origSa = w.ctx.sa;
  w.ctx.external = true;
  w.ctx.sa = async (name, args) => {
    if (name === 'story_atom_node' && args.node?.startsWith('time_point_')) {
      return { structuredContent: { time_points: [{ time_point: args.node, location: 'location_bus_number_42', cast: [], props: [] }] } };
    }
    if (name === 'story_atom_change') {
      for (const loc of args.forms.locations ?? []) {
        if (w.N[loc.node] && loc.time_points) w.N[loc.node].time_point_ids = loc.time_points;
      }
      for (const ret of args.forms.node_retire ?? []) {
        if (w.N[ret.node]) w.N[ret.node].retired = true;
      }
      return { structuredContent: { written: [], rejected: [] } };
    }
    if (name === 'story_atom_find') {
      const q = String(args.query).toLowerCase();
      const nodes = Object.values(w.N).filter(n => !n.retired && n.name.toLowerCase().includes(q)).map(n => ({ node: n.node, kind: n.kind, name: n.name, time_points: n.time_point_ids.length }));
      return { structuredContent: { nodes } };
    }
    return origSa(name, args);
  };
  const out = await graphEdit({ ctx: w.ctx, op: 'merge', merge: 'Bus number 42', keep: 'BUS 42', confirm: true });
  assert.equal(out.ask, undefined, 'external fold does not stop on cross-kind ambiguity or which-one-stays');
  assert.equal(w.N.location_bus_number_42.retired, true);
  assert.equal(w.N.prop_bus_number_42.retired, undefined, 'prop with same name is untouched');
});
