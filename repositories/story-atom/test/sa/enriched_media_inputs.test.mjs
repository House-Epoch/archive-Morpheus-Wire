// An enriched graph (look fields only, no appearance text; wardrobe as nodes or wardrobe_* fields; props with notes only) must yield the complete
// cast_turnaround inputs (character_name, appearance, age, wardrobe) and prop_base inputs (name, look from description/material/details).
// And story_atom_approval approve / confirm must surface Morpheus's preparation, refused items included.
import test from 'node:test';
import assert from 'node:assert/strict';
import { projectWithTimePoints } from '../helpers/project.mjs';
import { graphFields, identityFields, propSlice } from '../../service/sa/media-inputs.mjs';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createUser, createProject } from '../../service/sa/projects.mjs';
import { createWorkspace } from '../../service/sa/workspaces.mjs';
import { conversationApproval } from '../../service/sa/approval-confirmation.mjs';

const tp = n => `time_point_${String(n).padStart(4, '0')}`;
const CAST_REQUIRED = ['character_name', 'appearance', 'age', 'wardrobe'];

async function enriched() {
  const { store, project_id } = await projectWithTimePoints(4);
  const put = (id, kind, level, name, fields = {}, extra = {}) =>
    store.insert('sa_nodes', { project_id, id, kind, level, name, version: 1, fields, time_points: [tp(1)], media: [], description: null, ...extra });
  // Mara: enrichment look fields, age as a word, wardrobe as a wardrobe node worn_by her
  await put('character_mara', 'characters', 4, 'Mara', { species: 'human', skin: 'olive', hair_color: 'black, braided', eyes: 'brown', age: 'adult', provenance: 'evidence', evidence: 'quote' }, { description: 'A ferry pilot.' });
  await put('wardrobe_oilskin_coat', 'wardrobe', 5, 'Oilskin coat', { appearance: 'A long yellow oilskin coat.', worn_by: ['character_mara'], cause: 'storm', provenance: 'evidence' });
  // Tobin: wardrobe as wardrobe_* fields on the cast node, age 'child'
  await put('character_tobin', 'characters', 4, 'Tobin', { species: 'human', hair_color: 'red', age: 'child', wardrobe_coat: 'patched grey wool coat', wardrobe_shoes: 'rubber boots' });
  // Ines: wardrobe node linked only by a born_from edge, age 'middle-aged', a look in words
  await put('character_ines', 'characters', 4, 'Ines', { skin: 'pale', eyes: 'green', age: 'middle-aged' });
  await put('wardrobe_ines_apron', 'wardrobe', 5, 'Work apron', { appearance: 'Stained canvas apron.' });
  await store.insert('sa_edges', { project_id, child_id: 'wardrobe_ines_apron', parent_id: 'character_ines', parent_kind: 'characters', relation: 'born_from', status: 'resolved' });
  // Props: look only in a look field, only in notes, only in appearance, summary plus material
  await put('prop_brass_key', 'props', 5, 'Brass key', { look: 'small tarnished brass key on a cord' });
  await put('prop_ledger', 'props', 5, 'Ledger', { notes: 'summary: a water-stained leather ledger' });
  await put('prop_lantern', 'props', 5, 'Lantern', { appearance: 'Dented tin lantern with a cracked pane.' });
  await put('prop_cup', 'props', 5, 'Cup', { summary: 'A chipped enamel cup.', material: 'enamel' });
  return { store, project_id };
}

test('enriched cast (look fields only) yields complete cast_turnaround inputs: appearance composed, age word kept, wardrobe from nodes, fields and edges', async () => {
  const { store, project_id } = await enriched();
  const mara = (await graphFields(store, { project_id, node: 'character_mara' })).identity;
  for (const k of CAST_REQUIRED) assert.ok(mara[k], 'mara.' + k);
  assert.equal(mara.character_name, 'Mara');
  for (const re of [/human/, /olive/, /black, braided/, /brown/]) assert.match(mara.appearance, re);
  assert.equal(mara.age, 'adult');
  assert.equal(mara.wardrobe, 'Oilskin coat: A long yellow oilskin coat.');

  const tobin = await identityFields(store, project_id, 'character_tobin');
  for (const k of CAST_REQUIRED) assert.ok(tobin[k], 'tobin.' + k);
  assert.equal(tobin.age, 'child');
  assert.equal(tobin.wardrobe, 'coat: patched grey wool coat; shoes: rubber boots');

  const ines = await identityFields(store, project_id, 'character_ines');
  for (const k of CAST_REQUIRED) assert.ok(ines[k], 'ines.' + k);
  assert.equal(ines.age, 'middle-aged');
  assert.equal(ines.wardrobe, 'Work apron: Stained canvas apron.');
});

test('generic age words and numbers: teen, elderly, 34, "34 years old", adult in the appearance; an explicit appearance still wins', async () => {
  const { store, project_id } = await projectWithTimePoints(1);
  const put = (id, fields, description = null) => store.insert('sa_nodes', { project_id, id, kind: 'characters', level: 4, name: id, version: 1, fields, time_points: [], media: [], description });
  await put('character_a', { appearance: 'tall, grey coat', age: 'teen' });
  await put('character_b', { appearance: 'stooped, white beard', age: 'elderly' });
  await put('character_c', { eyes: 'blue', age: 34 });
  await put('character_d', { eyes: 'blue', age: '34 years old' });
  await put('character_e', { appearance: 'a tall adult courier in a black raincoat' });
  const age = async id => (await identityFields(store, project_id, id)).age;
  assert.equal(await age('character_a'), 'teen');
  assert.equal(await age('character_b'), 'elderly');
  assert.equal(await age('character_c'), 34);
  assert.equal(await age('character_d'), 34);
  assert.equal(await age('character_e'), 'adult');
  const a = await identityFields(store, project_id, 'character_a');
  assert.equal(a.appearance, 'tall, grey coat');
  assert.equal(a.wardrobe, 'grey coat', 'with no wardrobe node or field the clothing the appearance names is used');
});

test('props with no description still yield a look: look / summary field, appearance, notes', async () => {
  const { store, project_id } = await enriched();
  const lookOf = s => [s.description, s.material, s.details].filter(Boolean).join(', ');
  assert.equal(lookOf(await propSlice(store, project_id, 'prop_brass_key')), 'small tarnished brass key on a cord');
  assert.match(lookOf(await propSlice(store, project_id, 'prop_ledger')), /water-stained leather ledger/);
  assert.equal(lookOf(await propSlice(store, project_id, 'prop_lantern')), 'Dented tin lantern with a cracked pane.');
  assert.equal(lookOf(await propSlice(store, project_id, 'prop_cup')), 'A chipped enamel cup., enamel');
  assert.equal((await graphFields(store, { project_id, node: 'prop_brass_key' })).prop_slice.name, 'Brass key');
});

// ---- approval surfaces preparation ----
const scopes = ['projects:read', 'projects:write', 'media:read', 'media:write'];
const PREPARATION = {
  complete: true, items: 3, prepared: 1,
  refused: [
    { item: 'character_mara:cast_turnaround', error: 'PRESET_FIELD_MISSING', details: { route: 'cast_turnaround', missing: ['appearance', 'wardrobe'] } },
    { item: 'prop_ledger:prop_base', error: 'PRESET_FIELD_MISSING', message: 'look is missing', missing: ['look'] },
  ],
  results: [],
};
async function approvalFixture() {
  const store = createMemoryStore(), user = await createUser(store, { name: 'Owner' });
  const project = await createProject(store, { owner_id: user.id, name: 'Harbour' });
  const workspace = await createWorkspace(store, { project_id: project.id, name: 'Film', output: 'film' });
  await store.insert('sa_nodes', { project_id: project.id, id: 'character_mara', kind: 'characters', name: 'Mara', level: 4, version: 1, fields: {}, time_points: [] });
  let wave = { project_id: project.id, workspace_id: workspace.id, wave_id: 'wave_' + 'e'.repeat(32), wave: 'all', version: 3, manifest_hash: 'f'.repeat(64), state: 'pending_approval', estimate_credits: '10',
    items: [{ node: 'character_mara', slot: 'cast_turnaround', credits: 10 }], jobs: [] };
  const approved = () => { wave = { ...wave, state: 'approved', version: wave.version + 1 }; return { ...structuredClone(wave), preparation: structuredClone(PREPARATION) }; };
  const morpheus = { reviewWave: async () => structuredClone(wave), confirmWave: async () => approved(), approveWave: async () => approved() };
  const base = { project_id: project.id, workspace_id: workspace.id, wave_id: wave.wave_id };
  return { run: a => conversationApproval({ store, morpheus, scopes }, user.id, { ...base, ...a }) };
}
const checkRefused = p => {
  assert.equal(p.prepared, 1);
  assert.equal(p.refused.length, 2);
  assert.deepEqual([p.refused[0].item, p.refused[0].code], ['character_mara:cast_turnaround', 'PRESET_FIELD_MISSING']);
  assert.deepEqual(p.refused[0].missing, ['appearance', 'wardrobe']);
  assert.equal(p.refused[1].reason, 'look is missing');
  assert.deepEqual(p.refused[1].missing, ['look']);
};

test('approve returns preparation.refused (item, code, reason, missing fields) and says so in the instructions', async () => {
  const x = await approvalFixture();
  const r = await x.run({ action: 'approve', delegated_in_chat: true });
  assert.equal(r.outcome, 'approved');
  checkRefused(r.preparation);
  assert.match(r.instructions, /2 of 3 items were REFUSED/);
});

test('confirm returns preparation.refused too', async () => {
  const x = await approvalFixture();
  const p = await x.run({ action: 'present' });
  const c = await x.run({ action: 'confirm', presentation_id: p.presentation_id, channel: 'chat', person_quote: 'Yes, please', in_reply_to_presented_estimate: true });
  assert.equal(c.outcome, 'approved');
  checkRefused(c.preparation);
  assert.match(c.instructions, /REFUSED/);
});
