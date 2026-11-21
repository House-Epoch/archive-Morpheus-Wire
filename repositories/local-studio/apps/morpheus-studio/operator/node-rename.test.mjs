import { test } from 'node:test';
import assert from 'node:assert/strict';
import { renameNode, renameOf } from './node-rename.mjs';
import { graphEdit } from './skills/graph-edit/index.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_orchid_rebuild';

// Story Atom as the graph edit reads and writes it: two characters that share a name, so only the pin can tell them apart.
function world({ building = null, refuse = false } = {}) {
  const N = {
    character_mei: { node: 'character_mei', kind: 'characters', name: 'Mei', version: 1, fields: {}, time_point_ids: [] },
    character_mei_2: { node: 'character_mei_2', kind: 'characters', name: 'Mei', version: 1, fields: {}, time_point_ids: [] },
  };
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
      if (name === 'story_atom_change') {
        if (refuse) return { structuredContent: { written: [], rejected: [{ kind: 'invalid_form', message: 'write_conflict' }] } };
        for (const e of args.forms.characters ?? []) N[e.node].name = e.name;
        return { structuredContent: { written: [], rejected: [] } };
      }
      throw new Error('unexpected ' + name);
    },
  };
  return { ctx, store, N, calls, writes: () => calls.filter(c => c.name === 'story_atom_change') };
}
const rename = (w, body) => renameNode({ ctx: w.ctx, store: w.store, user: 'u1', project: P, body, graphEdit });

test('renameOf: a node id and a trimmed name of up to 120 characters; anything else is a 400', () => {
  assert.deepEqual(renameOf({ node: 'character_mei', name: '  Mei   Lin ' }), { node: 'character_mei', name: 'Mei Lin' });
  for (const body of [{ node: 'Character Mei', name: 'x' }, { node: '', name: 'x' }, { node: 'character_mei/../x', name: 'x' }, null]) {
    assert.throws(() => renameOf(body), e => e.status === 400 && e.message === 'invalid_node', JSON.stringify(body));
  }
  for (const name of ['', '   ', 'x'.repeat(121), 'Mei\nLin', 'Mei\u0000', 42]) {
    assert.throws(() => renameOf({ node: 'character_mei', name }), e => e.status === 400 && e.message === 'invalid_name', JSON.stringify(name));
  }
});

test('renameNode: renames exactly the pinned node, even when another node shares its name, and records it in the chat', async () => {
  const w = world();
  const out = await rename(w, { node: 'character_mei_2', name: 'Mei Lin' });
  assert.deepEqual(out, { renamed: true, node: 'character_mei_2', name: 'Mei Lin', tell: 'It is now called Mei Lin.' });
  assert.deepEqual(w.writes().map(c => c.args.forms), [{ characters: [{ node: 'character_mei_2', name: 'Mei Lin' }] }]);
  assert.equal(w.N.character_mei.name, 'Mei');
  const chat = await w.store.readChat('u1', P);
  assert.equal(chat.length, 2);
  assert.equal(chat[0].role, 'user');
  assert.equal(chat[0].content, 'Rename it to Mei Lin.');
  assert.deepEqual({ node: chat[0].node_rename.node, name: chat[0].node_rename.name }, { node: 'character_mei_2', name: 'Mei Lin' });
  assert.equal(chat[1].content, 'It is now called Mei Lin.');
});

test('renameNode: while the story is building nothing is written (409 story_building)', async () => {
  const w = world({ building: { project: P, status: 'running' } });
  await assert.rejects(rename(w, { node: 'character_mei', name: 'Mei Lin' }), e => e.status === 409 && e.message === 'story_building');
  assert.equal(w.writes().length, 0);
  assert.equal((await w.store.readChat('u1', P)).length, 0);
});

test('renameNode: a refused write is a 422 with plain words, and the chat records nothing', async () => {
  const w = world({ refuse: true });
  await assert.rejects(rename(w, { node: 'character_mei', name: 'Mei Lin' }), e => e.status === 422 && e.message === 'rename_refused' && /story changed/.test(e.detail));
  assert.equal(w.N.character_mei.name, 'Mei');
  assert.equal((await w.store.readChat('u1', P)).length, 0);
});

test('renameNode: a node that is gone is never swapped for another by name', async () => {
  const w = world();
  await assert.rejects(rename(w, { node: 'character_gone', name: 'Mei' }), e => e.status === 404 && e.message === 'node_not_found');
  assert.equal(w.writes().length, 0);
  assert.deepEqual([w.N.character_mei.name, w.N.character_mei_2.name], ['Mei', 'Mei']);
});
