// Regression guard: character identity merges (born_from) written by the binding's identity writer through the REAL
// story_atom_change tool and the commit store persist, read back identically, and collapse the Orchid's Gambit alias set
// to one canonical identity per person. The project is addressed by its opaque identity_id and by its legacy alias.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createCommitStore } from '../../service/sa/store/commit.mjs';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createUser, ownedProject } from '../../service/sa/projects.mjs';
import { callTool } from '../../service/sa/tools.mjs';
import { timePointId } from '../../service/sa/ids.mjs';
import { writeCharacterGroups, canonicalMap, indexGraph, newTally } from '../../pregraph/skill/binding.mjs';

const STORAGE_ID = 'project_6f1c2a9e0b7d4c3a8e5f1d2c3b4a9988';   // the row key Studio created before identities existed
const IDENTITY_ID = 'project_0123456789abcdef0123456789abcdef';  // the opaque public identity
const LEGACY_ID = 'project_orchids_gambit';                      // the name-derived alias

// The 14 character names as the extraction wrote them, grouped by the person they name. The first name of each group is the canonical.
const GROUPS = [
  { canonical: 'Madame Chou Mei', members: ['Madame Chou', 'Madame', 'Chou', 'Mei'] },
  { canonical: 'Commander Zhao', members: ['Zhao'] },
  { canonical: 'SISTER WAN', members: ['Wan'] },
  { canonical: 'the house clerk', members: ['a house clerk', 'The clerk', 'a clerk', 'clerk'] },
];
const ALL_NAMES = GROUPS.flatMap(g => [g.canonical, ...g.members]);

// Byte-for-byte what the binding's engine client does: a graph tool call returns { structuredContent }, and a write runs in a
// store transaction keyed by the storage row (mirrors engineClient in service/sa/pregraph_runs.mjs).
function engineClient(store, owner, project_id) {
  return {
    call: async (name, args) => {
      const invoke = () => callTool({ store }, owner, name, args);
      const write = name === 'story_atom_change' && store.transaction;
      return { structuredContent: write ? await store.transaction(project_id, invoke) : await invoke() };
    },
  };
}

async function fixture() {
  const raw = createMemoryStore();
  const store = createCommitStore({ base: raw });
  const owner = await createUser(store, { name: 'Nik' });
  await store.insert('sa_projects', {
    id: STORAGE_ID, identity_id: IDENTITY_ID, legacy_id: LEGACY_ID, owner_id: owner.id, name: "Orchid's Gambit",
    living_stage_completed_at: null, default_media_style: null, cover_media_id: null, current_workspace_id: null,
  });
  await store.bulkUpsert('sa_time_points', ALL_NAMES.map((_, i) => ({
    project_id: STORAGE_ID, id: timePointId(i + 1), order: i + 1, text: `moment ${i + 1} of the Orchid's Gambit`, source_span: {},
  })));
  return { raw, store, owner };
}

test('identity merges written through story_atom_change persist and collapse 14 character aliases to 4 identities under an opaque project id', async () => {
  const { raw, store, owner } = await fixture();
  // Same project, reached three ways: the storage row, the opaque identity, and the legacy alias. All must resolve to one row.
  assert.equal((await ownedProject(store, owner.id, IDENTITY_ID)).id, STORAGE_ID);
  assert.equal((await ownedProject(store, owner.id, LEGACY_ID)).id, STORAGE_ID);

  const ctx0 = { store };
  // Seed the 14 character nodes through the real tool, addressed by the opaque identity. One time point each.
  const seeded = await callTool(ctx0, owner.id, 'story_atom_change', { project_id: IDENTITY_ID, forms: {
    characters: ALL_NAMES.map((name, i) => ({ name, description: `Orchid's Gambit character: ${name}.`, time_points: [timePointId(i + 1)] })),
  } });
  assert.deepEqual(seeded.rejected, [], 'the 14 seed nodes are all accepted');
  assert.equal(seeded.written, 14);

  const before = await callTool(ctx0, owner.id, 'story_atom_graph', { project_id: IDENTITY_ID });
  const idOf = new Map(before.nodes.filter(n => n.kind === 'characters').map(n => [n.name, n.id]));
  assert.equal(idOf.size, 14, 'fourteen distinct character names before the merges');
  assert.equal(before.counts.born_from, 0, 'no identity links before the merges');
  const namesBefore = before.nodes.filter(n => n.kind === 'characters').map(n => n.name).sort();
  console.log('BEFORE merges (14 character canonical names):', JSON.stringify(namesBefore));

  // The binding's identity writer, driven with the same groups the extraction produced.
  const groups = GROUPS.map(g => ({ canonical: g.canonical, members: [g.canonical, ...g.members].map(name => idOf.get(name)) }));
  const tally = newTally('identity');
  const ctx = { client: engineClient(store, owner.id, STORAGE_ID), project: IDENTITY_ID, config: {}, record: async () => {}, report: () => {} };
  await writeCharacterGroups(ctx, tally, groups);
  assert.deepEqual(tally.errors, [], 'no store error during the identity writes');
  assert.equal(tally.rejected, 0, 'structuredContent.rejected is empty for every identity write');
  assert.equal(tally.written, 10, 'ten non-canonical members (4 + 1 + 1 + 4) were linked');

  // Read back through the real tool under each alias: all three must agree, and every member must point at its canonical.
  const byIdentity = await callTool(ctx0, owner.id, 'story_atom_graph', { project_id: IDENTITY_ID });
  const byLegacy = await callTool(ctx0, owner.id, 'story_atom_graph', { project_id: LEGACY_ID });
  const byStorage = await callTool(ctx0, owner.id, 'story_atom_graph', { project_id: STORAGE_ID });
  assert.deepEqual(byLegacy, byIdentity, 'the legacy alias reads the same graph as the identity');
  assert.deepEqual(byStorage, byIdentity, 'the storage id reads the same graph as the identity');
  assert.equal(byIdentity.project_id, STORAGE_ID, 'tool output carries the project_id convention: the storage row id');
  assert.equal(byIdentity.identity_id, IDENTITY_ID, 'tool output also carries the stable identity_id');
  assert.equal(byIdentity.counts.born_from, 10);

  const g = indexGraph(byIdentity);
  const canon = canonicalMap(g);
  for (const grp of GROUPS) {
    const want = idOf.get(grp.canonical);
    assert.ok(want, grp.canonical + ' exists');
    for (const m of grp.members) {
      assert.deepEqual(byIdentity.parents[idOf.get(m)], [want], `${m} is born_from ${grp.canonical}`);
      assert.equal(canon(idOf.get(m)), want, `${m} resolves to ${grp.canonical}`);
    }
    assert.equal(canon(want), want, `${grp.canonical} is its own canonical`);
  }
  const charIds = [...idOf.values()];
  const identities = new Set(charIds.map(canon));
  assert.equal(identities.size, 4, 'exactly four distinct identities across the 14 character nodes');
  for (const grp of GROUPS) assert.equal(new Set([grp.canonical, ...grp.members].map(n => canon(idOf.get(n)))).size, 1, `${grp.canonical}: one identity`);
  const namesAfter = [...identities].map(id => g.nodes.get(id).name).sort();
  console.log('AFTER merges (4 canonical identities):', JSON.stringify(namesAfter));
  assert.deepEqual(namesAfter, ['Commander Zhao', 'Madame Chou Mei', 'SISTER WAN', 'the house clerk']);

  // Direct store readback: the born_from edges are durable rows, not only a view of the write path.
  await store.flush();
  const edges = await raw.list('sa_edges', { project_id: STORAGE_ID });
  const bornFrom = edges.filter(e => e.status !== 'retired').map(e => `${e.child_id}->${e.parent_id}`).sort();
  const expected = GROUPS.flatMap(grp => grp.members.map(m => `${idOf.get(m)}->${idOf.get(grp.canonical)}`)).sort();
  assert.deepEqual(bornFrom, expected, 'the stored edges are exactly the ten member -> canonical links');
});
