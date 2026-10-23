import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
if (!process.env.STAGE2_SA_ROOT) {
  const guess = path.resolve(here, '../../../../storyatom/storyatom-cloud-mcp-commit');
  if (fs.existsSync(guess)) process.env.STAGE2_SA_ROOT = guess;
}
const exists = !!process.env.STAGE2_SA_ROOT && fs.existsSync(path.join(process.env.STAGE2_SA_ROOT, 'config', 'level_dag.json'));
const { loadDefs, tier1Text, identityConflict, personalName, repairForms, prepareWrite, IDENTITY_REASON, S } = await import('./schema.mjs');

const defs = exists ? await loadDefs() : null;
const node = (id, kind, name, extra = {}) => ({ id, kind, name, version: 1, time_points: ['time_point_0001', 'time_point_0002'], ...extra });
const read = () => ({
  nodes: [node('characters_julie', 'characters', 'Julie'), node('characters_julie_mercer', 'characters', 'Julie Mercer'), node('characters_june', 'characters', 'June', { version: 3 }),
    node('events_dinner', 'events', 'Dinner'), node('dialogue_hello', 'dialogue', 'Hello'), node('characters_reed', 'characters', 'Reed'), node('locations_bar', 'locations', 'The Bar'),
    node('actions_walk', 'action', 'Walk')],
  parents: { characters_julie: ['events_dinner'], characters_julie_mercer: [], characters_june: ['events_dinner'] },
  time_points: [{ id: 'time_point_0001' }, { id: 'time_point_0002' }, { id: 'time_point_0003' }],
  semantic: [],
});

test('tier1Text is deterministic, schema first, form line last', () => {
  const format = S.obj({ a: S.str('x'), b: S.arr(S.str()) });
  const a = tier1Text({ schema: 'SCHEMA', prompt: 'PROMPT', format }), b = tier1Text({ schema: 'SCHEMA', prompt: 'PROMPT', format });
  assert.equal(a, b);
  assert.ok(a.startsWith('SCHEMA\n\nPROMPT\n\nANSWER FORM (one JSON object, enforced by the API): '));
  assert.equal(tier1Text({ schema: 'S', prompt: 'P', format: null }), 'S\n\nP');
});

test('identityConflict required cases', () => {
  const cases = [['Julie', 'June', true], ['Julie', 'June Bell', true], ['Julie', 'Officer Reed', true], ['Julie', 'Reed', true], ['Julie', 'Julie Mercer', false],
    ['JULIE', 'JULIE (V.O.)', false], ['Officer Reed', 'Reed', false], ['older woman', 'June Bell', false], ['June', 'June Bell', false], ['Dr. Shah', 'Dr. Leena Shah', false],
    ['JUL', 'JULIE', false], ['Evan Mercer', 'Julie Mercer', true], ['The Bartender', 'Julie', false]];
  for (const [a, b, want] of cases) { assert.equal(identityConflict(a, b), want, `${a} vs ${b}`); assert.equal(identityConflict(b, a), want, `${b} vs ${a}`); }
  assert.deepEqual(personalName('Dr. Leena Shah (O.S.)'), { descriptor: false, tokens: ['leena', 'shah'] });
  assert.equal(personalName('Officer').descriptor, true);
});

test('repairForms: semantic relations', { skip: !exists }, () => {
  const input = { semantic_relation: [
    { node: 'dialogue_hello', relation: 'held_by', target: 'characters_julie', time_points: ['time_point_0001'], expected_version: 1 },
    { node: 'dialogue_hello', relation: 'spoken_by', target: 'Julie Mercer', time_points: ['time_point_0001', 'time_point_0003'], expected_version: 'x' },
    { node: 'dialogue_hello', relation: 'spoken_by', target: 'characters_julie', time_points: ['time_point_0003'], expected_version: 1 },
    { node: 'missing_node', relation: 'spoken_by', target: 'characters_julie', time_points: [] }] };
  const copy = structuredClone(input);
  const r = repairForms(defs, read(), input);
  assert.deepEqual(input, copy, 'input not mutated');
  assert.equal(r.forms.semantic_relation.length, 3);
  assert.equal(r.repairs['relation not supported for source/target kind'], 1);
  assert.equal(r.forms.semantic_relation[0].target, 'characters_julie_mercer');
  assert.deepEqual(r.forms.semantic_relation[0].time_points, ['time_point_0001']);
  assert.equal(r.forms.semantic_relation[0].expected_version, 1);
  assert.deepEqual(r.forms.semantic_relation[1].time_points, ['time_point_0001', 'time_point_0002']);
  assert.equal(r.repairs['target resolved by name'], 1);
  assert.equal(r.repairs['time_points intersected with source node'], 2);
  assert.equal(r.repairs['expected_version filled'], 1);
  assert.equal(r.forms.semantic_relation[2].node, 'missing_node');
});

test('repairForms: parents by name, coercion, unknown fields', { skip: !exists }, () => {
  const r = repairForms(defs, read(), { characters: [
    { name: 'Max', born_from: ['Dinner', 'locations_bar', 'nobody'], time_points: ['time_point_0001', 'time_point_0099'], marks: 'scar', appearance: ['tall', 'thin'], confidence: '1.7', mood: 'tense' },
    { name: 'Max Jr', born_from: ['Max'] }] });
  const [a, b] = r.forms.characters;
  assert.deepEqual(a.born_from, ['events_dinner']);
  assert.deepEqual(a.time_points, ['time_point_0001']);
  assert.deepEqual(a.marks, ['scar']);
  assert.equal(a.appearance, 'tall; thin');
  assert.equal(a.confidence, 1);
  assert.equal(a.mood, undefined);
  assert.equal(a.description, 'mood: tense');
  assert.deepEqual(b.born_from, ['Max']);
  for (const k of ['parent resolved by name', 'parent of disallowed kind dropped', 'unresolvable parent dropped', 'unknown time_points dropped', 'unknown field folded into description'])
    assert.ok(r.repairs[k] >= 1, k);
});

test('repairForms: enum fields normalised or deleted', { skip: !exists }, () => {
  const r = repairForms(defs, read(), { locations: [{ name: 'Hall', interior_exterior: 'Interior' }, { name: 'Yard', interior_exterior: 'sideways' }] });
  assert.equal(r.forms.locations[0].interior_exterior, 'interior');
  assert.equal('interior_exterior' in r.forms.locations[1], false);
});

test('repairForms: identity filter', { skip: !exists }, () => {
  const r = repairForms(defs, read(), { characters: [
    { name: 'June Bell', born_from: ['characters_julie', 'events_dinner'] },
    { name: 'Julie', born_from: ['characters_julie_mercer'] },
    { name: 'older woman', born_from: ['characters_june'] },
    { node: 'characters_june', expected_version: 3, born_from: ['events_dinner', 'characters_julie'] },
    { name: 'Officer Reed', born_from: ['characters_julie'] }] });
  const c = r.forms.characters;
  assert.deepEqual(c[0].born_from, ['events_dinner']);
  assert.deepEqual(c[1].born_from, ['characters_julie_mercer']);
  assert.deepEqual(c[2].born_from, ['characters_june']);
  assert.equal(c.some(e => e.node === 'characters_june'), false, 'update left with only its current parents is dropped');
  assert.deepEqual(c[3].born_from, []);
  assert.equal(r.identity.length, 3);
  assert.equal(r.repairs[IDENTITY_REASON], 3);
  assert.ok(r.identity.every(x => x.reason === IDENTITY_REASON && x.kind === 'characters'));
  assert.equal(r.identity[1].node, 'characters_june');
});

test('repairForms: identity_of and created-earlier parent', { skip: !exists }, () => {
  const r = repairForms(defs, read(), { characters: [{ name: 'Ann' }, { name: 'Zed', born_from: ['Ann'], identity_of: 'characters_julie' }] });
  assert.deepEqual(r.forms.characters[1].born_from, []);
  assert.equal('identity_of' in r.forms.characters[1], false);
  assert.equal(r.identity.length, 2);
});

test('prepareWrite counts the identity reason', { skip: !exists }, () => {
  const w = prepareWrite(defs, read(), { characters: [{ name: 'June Bell', born_from: ['characters_julie', 'events_dinner'], time_points: ['time_point_0001'] }] });
  assert.equal(w.reasons[IDENTITY_REASON], 1);
  assert.equal(w.repairs[IDENTITY_REASON], 1);
  assert.equal(w.skipped[0].reasons[0], IDENTITY_REASON);
  assert.equal(w.skipped[0].parent, 'characters_julie');
});
