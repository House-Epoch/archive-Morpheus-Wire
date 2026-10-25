import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { surnameMerges, placeMerges, joinMerges, nameParts, placeKey } from './merge-rules.mjs';
import { runBinding } from './binding.mjs';
import { nameTier } from './names.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
if (!process.env.STAGE2_SA_ROOT) {
  const guess = path.resolve(here, '../../../../storyatom/storyatom-cloud-mcp-commit');
  if (fs.existsSync(guess)) process.env.STAGE2_SA_ROOT = guess;
}
const n = (id, name) => ({ id, name });
const isName = s => nameTier(s) <= 3;
const membersOf = groups => groups.map(g => [...g.members].sort().join('+')).sort();

test('nameParts: titles, suffixes, articles, parentheses', () => {
  assert.deepEqual(nameParts('Dr. Bruce Banner'), { titles: ['dr'], rest: ['bruce', 'banner'] });
  assert.deepEqual(nameParts('TONY STARK (V.O.)'), { titles: [], rest: ['tony', 'stark'] });
  assert.deepEqual(nameParts('Harry Osborn Jr.'), { titles: [], rest: ['harry', 'osborn'] });
  assert.equal(nameParts('the officer'), null);
});

test('C2: a surname or a title + surname joins the only full name that carries it', () => {
  const g = surnameMerges([n('tony', 'Tony Stark'), n('mr', 'Mr. Stark'), n('stark', 'STARK'), n('banner', 'Dr. Bruce Banner'), n('drb', 'Dr. Banner'), n('peter', 'Peter Parker')], isName);
  assert.deepEqual(membersOf(g), ['banner+drb', 'mr+stark+tony']);
});

test('C2: two full names share the surname (father and son) -> no merge, the agents decide', () => {
  const g = surnameMerges([n('tony', 'Tony Stark'), n('howard', 'Howard Stark'), n('mr', 'Mr. Stark')], isName);
  assert.deepEqual(g, []);
});

test('C2: the word is also a first name in the story -> no merge', () => {
  const g = surnameMerges([n('a', 'Grant Ward'), n('b', 'Ward Meachum'), n('c', 'Ward')], isName);
  assert.deepEqual(g, []);
});

test('C2: a bare surname joins the one titled form when no full name exists', () => {
  assert.deepEqual(membersOf(surnameMerges([n('o', 'Officer Barbrady'), n('b', 'Barbrady')], isName)), ['b+o']);
  assert.deepEqual(surnameMerges([n('o', 'Officer Barbrady'), n('m', 'Mayor Barbrady'), n('b', 'Barbrady')], isName), []);
});

test('P3: a named fragment joins the only named place it starts or ends; compounds and vague words never do', () => {
  const places = [n('cp', 'Central Perk'), n('c', 'CENTRAL'), n('lib', 'GOTHAM PUBLIC LIBRARY'), n('l', 'LIBRARY'),
    n('wm', 'Wayne Manor'), n('wmk', 'WAYNE MANOR / KITCHEN'), n('k', 'kitchen'), n('room', 'the room'), n('room2', 'room')];
  const g = placeMerges(places, { isVague: s => /^[a-z]/.test(s) || /^the /i.test(s), isPart: s => /kitchen|room/i.test(s) });
  assert.deepEqual(membersOf(g), ['c+cp', 'l+lib']);
  assert.equal(placeKey('INT. THE LAST STOP - NIGHT'.replace(/ - NIGHT/, '')), 'last stop');
});

test('P3: two possible places -> no merge', () => {
  const g = placeMerges([n('a', 'Stark Tower'), n('b', 'Stark Industries'), n('s', 'STARK')], {});
  assert.deepEqual(g, []);
});

test('joinMerges: merges sharing a member become one', () => {
  const j = joinMerges([{ target: 'a', members: ['a', 'b'], rule: 'x', why: ['1'] }, { target: 'a', members: ['a', 'c'], rule: 'y', why: ['2'] }, { target: 'd', members: ['d', 'e'], rule: 'x', why: [] }]);
  assert.deepEqual(membersOf(j), ['a+b+c', 'd+e']);
  assert.deepEqual(j.find(x => x.members.includes('c')).rules, ['x', 'y']);
});

// ---- runBinding with the switch on: one merge check, a split member goes back on the list, the rest leave it
const tp = i => `time_point_${String(i + 1).padStart(4, '0')}`;
function fakeSA(tps, nodes) {
  const st = { tps: tps.map((text, i) => ({ id: tp(i), order: i + 1, text })), nodes: new Map(), parents: {}, semantic: [] };
  for (const x of nodes) st.nodes.set(x.id, { version: 1, description: '', fields: {}, ...x });
  const snapshot = () => ({ time_points: st.tps.map(t => ({ ...t })), nodes: [...st.nodes.values()].map(x => ({ ...x, fields: { ...x.fields } })), parents: structuredClone(st.parents), semantic: structuredClone(st.semantic), counts: {} });
  return { st, client: { async call(name, args) {
    if (name === 'story_atom_graph') return { structuredContent: snapshot() };
    let written = 0;
    for (const [kind, entries] of Object.entries(args.forms)) for (const e of entries) {
      if (kind === 'semantic_relation') { st.semantic.push({ node: e.node, relation: e.relation, target: e.target }); written++; continue; }
      if (e.node) { const x = st.nodes.get(e.node); if (x) { if (e.born_from) st.parents[e.node] = e.born_from; x.version++; } written++; continue; }
      written++;
    }
    return { structuredContent: { written, rejected: [] } };
  } } };
}

test('runBinding with bindingMergeRules: the code merges go to one check; a split member returns to the characters list', async () => {
  const tps = ['TONY STARK enters. Tony smiles.', 'Mr. Stark, said the guard.', 'PEPPER POTTS waves.', 'Pepper laughs.', 'STARK nods.'];
  const sa = fakeSA(tps, [
    { id: 'c_tony', kind: 'characters', name: 'Tony Stark', time_points: [tp(0)] },
    { id: 'c_t', kind: 'characters', name: 'Tony', time_points: [tp(0)] },
    { id: 'c_mr', kind: 'characters', name: 'Mr. Stark', time_points: [tp(1)] },
    { id: 'c_s', kind: 'characters', name: 'STARK', time_points: [tp(4)] },
    { id: 'c_pep', kind: 'characters', name: 'Pepper Potts', time_points: [tp(2)] },
    { id: 'c_p', kind: 'characters', name: 'Pepper', time_points: [tp(3)] },
  ]);
  const seen = { check: [], characters: [] };
  const ask = async ({ messages, cacheKey }) => {
    const type = cacheKey.replace(/_[0-9a-f]{8}_[0-9a-f]{8}$/, '').replace(/^binding_/, '');
    const text = String(messages.at(-1).content);
    let out = {};
    if (type === 'mergecheck_characters') { seen.check.push(text); out = { splits: [{ node: 'c_mr', evidence: 'Mr. Stark, said the guard', why: 'the father' }] }; }
    else if (type === 'characters') { seen.characters.push(text); out = { groups: [], personas: [] }; }
    else if (type.startsWith('mentions')) out = { mentions: [] };
    else if (type === 'time_of_day') out = { changes: [], groups: [] };
    return { text: JSON.stringify(out), input: 1, output: 1, reasoning: 0, cached: 0, format: 'json_schema', cache_key: cacheKey };
  };
  const records = [];
  await runBinding({ client: sa.client, project: 'p1', ask, record: async r => { records.push(r); }, report: () => {},
    config: { provider: 'test', repairModel: 'm', repairEffort: 'low', repairMaxTokens: 1000, bindingPasses: 1, bindingMergeRules: true } });
  assert.equal(seen.check.length, 1);
  const body = JSON.parse(seen.check[0]);
  assert.deepEqual(body.merges.map(m => m.members.map(x => x.node).sort()), [['c_mr', 'c_s', 'c_t', 'c_tony'], ['c_p', 'c_pep']]);
  // the characters call lists the kept identities and the split member, not the merged-away short forms
  const listed = id => new RegExp(`^${id} \\|`, 'm').test(seen.characters[0]);
  assert.ok(listed('c_tony') && listed('c_pep') && listed('c_mr'));
  assert.ok(!listed('c_t') && !listed('c_s') && !listed('c_p'));
  // the kept merges are written as one identity each: Tony + STARK under Tony Stark, Pepper under Pepper Potts; Mr. Stark is not
  assert.deepEqual(sa.st.parents.c_t, ['c_tony']);
  assert.deepEqual(sa.st.parents.c_s, ['c_tony']);
  assert.deepEqual(sa.st.parents.c_p, ['c_pep']);
  assert.equal(sa.st.parents.c_mr, undefined);
  const row = records.find(r => r.kind === 'binding_write' && r.stage === 'binding_1_characters');
  assert.ok(row);
});

test('runBinding with the switch off: no merge check call (today exactly)', async () => {
  const sa = fakeSA(['TONY STARK enters.', 'Tony smiles.'], [
    { id: 'c_tony', kind: 'characters', name: 'Tony Stark', time_points: [tp(0)] }, { id: 'c_t', kind: 'characters', name: 'Tony', time_points: [tp(1)] }]);
  const types = [];
  const ask = async ({ cacheKey }) => { types.push(cacheKey); return { text: JSON.stringify(cacheKey.startsWith('binding_mentions') ? { mentions: [] } : cacheKey.startsWith('binding_time_of_day') ? { changes: [], groups: [] } : { groups: [], personas: [] }), input: 1, output: 1, reasoning: 0, cached: 0, format: 'json_schema', cache_key: cacheKey }; };
  await runBinding({ client: sa.client, project: 'p1', ask, record: async () => {}, report: () => {}, config: { provider: 'test', repairModel: 'm', repairEffort: 'low', repairMaxTokens: 1000, bindingPasses: 1 } });
  assert.ok(!types.some(t => t.startsWith('binding_mergecheck')));
  assert.deepEqual(sa.st.parents.c_t, ['c_tony']);   // today's first-name family still merges in code
});
