import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import { DEFAULT_SA_ROOT } from '../sa-root.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
if (!process.env.STAGE2_SA_ROOT) {
  const guess = fs.existsSync(DEFAULT_SA_ROOT) ? DEFAULT_SA_ROOT : path.resolve(here, '../../../../storyatom/storyatom-cloud-mcp-commit');
  if (fs.existsSync(guess)) process.env.STAGE2_SA_ROOT = guess;
}
const exists = !!process.env.STAGE2_SA_ROOT && fs.existsSync(path.join(process.env.STAGE2_SA_ROOT, 'config', 'level_dag.json'));
const { loadDefs, tier1Text, identityConflict, personalName, repairForms, prepareWrite, prevalidate, identityNote, deferredForms, IDENTITY_REASON, S } = await import('./schema.mjs');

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

test('repairForms: semantic relations convert shape; a relation that does not fit becomes notes, nothing is removed', { skip: !exists }, () => {
  const input = { semantic_relation: [
    { node: 'dialogue_hello', relation: 'held_by', target: 'characters_julie', time_points: ['time_point_0001'], expected_version: 1 },
    { node: 'dialogue_hello', relation: 'spoken_by', target: 'Julie Mercer', time_points: ['time_point_0001', 'time_point_0003'], expected_version: 'x' },
    { node: 'dialogue_hello', relation: 'spoken_by', target: 'characters_julie', time_points: ['time_point_0003'], expected_version: 1 },
    { node: 'dialogue_hello', relation: 'spoken_by', target: 'Ghost Speaker', time_points: ['time_point_0001'], expected_version: 1 },
    { node: 'missing_node', relation: 'spoken_by', target: 'characters_julie', time_points: [] }] };
  const copy = structuredClone(input);
  const r = repairForms(defs, read(), input);
  assert.deepEqual(input, copy, 'input not mutated');
  assert.equal(r.forms.semantic_relation.length, 3, 'two entries became notes, three are sent');
  assert.equal(r.repairs['relation sent as notes (relation not supported for this source kind)'], 1);
  assert.equal(r.repairs['relation sent as notes (target not found)'], 1);
  assert.equal(r.forms.semantic_relation[0].target, 'characters_julie_mercer');
  assert.deepEqual(r.forms.semantic_relation[0].time_points, ['time_point_0001']);
  assert.equal(r.forms.semantic_relation[0].expected_version, 1);
  assert.deepEqual(r.forms.semantic_relation[1].time_points, ['time_point_0001', 'time_point_0002']);
  assert.equal(r.repairs['target resolved by name'], 1);
  assert.equal(r.repairs['time_points fitted to source node'], 2);
  assert.equal(r.repairs['expected_version filled'], 1);
  assert.equal(r.forms.semantic_relation[2].node, 'missing_node');
  // the notes sit on the source node (no level entry in these forms, so they are deferred to their own change)
  const lines = r.deferred.filter(d => d.node === 'dialogue_hello').map(d => d.line);
  assert.ok(lines.includes('held_by: Julie'), lines.join(' | '));
  assert.ok(lines.includes('spoken_by: Ghost Speaker'), lines.join(' | '));
  assert.ok(lines.some(l => l.startsWith('spoken_by: Julie Mercer (time points not on this node: time_point_0003')));
  assert.equal(r.notes_written, r.deferred.length);
});

test('repairForms: unresolved owner (target text) goes to the source node notes as "<relation>: <target text>"', { skip: !exists }, () => {
  const w = prepareWrite(defs, read(), { semantic_relation: [{ node: 'dialogue_hello', relation: 'spoken_by', target: 'The Tall Stranger', time_points: ['time_point_0001'], expected_version: 1 }] });
  assert.equal(w.forms.semantic_relation.length, 0);
  assert.deepEqual(w.deferred, [{ node: 'dialogue_hello', line: 'spoken_by: The Tall Stranger' }]);
  assert.deepEqual(w.skipped, []);
  const f = deferredForms(read(), w.deferred);
  assert.deepEqual(f.dialogue, [{ node: 'dialogue_hello', expected_version: 1, notes: 'spoken_by: The Tall Stranger' }]);
});

test('repairForms: parents by name, coercion; unknown field, unknown time point and unresolved parent are sent in notes', { skip: !exists }, () => {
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
  assert.equal(a.description, undefined, 'description is left alone');
  assert.deepEqual(a.notes.split('\n'), ['mood: tense', 'time_points: time_point_0099', 'born_from: The Bar (locations_bar)', 'born_from: nobody']);
  assert.deepEqual(b.born_from, ['Max']);
  for (const k of ['parent resolved by name', 'parent of disallowed kind sent as notes', 'unresolvable parent sent as notes', 'unknown time_points sent as notes', 'unknown field sent as notes'])
    assert.ok(r.repairs[k] >= 1, k);
  assert.equal(r.notes_written, 4);
});

test('repairForms: a value outside an enum and a reference that resolves to nothing are text in notes', { skip: !exists }, () => {
  const r = repairForms(defs, read(), { locations: [{ name: 'Hall', interior_exterior: 'Interior' }, { name: 'Yard', interior_exterior: 'sideways' }],
    wardrobe: [{ name: 'Coat', worn_by: ['characters_julie', 'Nobody Known'] }] });
  assert.equal(r.forms.locations[0].interior_exterior, 'interior');
  assert.equal('notes' in r.forms.locations[0], false);
  assert.equal('interior_exterior' in r.forms.locations[1], false);
  assert.equal(r.forms.locations[1].notes, 'interior_exterior: sideways');
  assert.deepEqual(r.forms.wardrobe[0].worn_by, ['characters_julie']);
  assert.equal(r.forms.wardrobe[0].notes, 'worn_by: Nobody Known');
});

test('repairForms: a notes value the model wrote is kept and extended', { skip: !exists }, () => {
  const r = repairForms(defs, read(), { locations: [{ name: 'Hall', notes: 'Smells of lilies.', colour: 'green' }] });
  assert.equal(r.forms.locations[0].notes, 'Smells of lilies.\ncolour: green');
});

test('repairForms: identity — no link to a differently named persona, a notes line on BOTH nodes, no entry removed', { skip: !exists }, () => {
  const r = repairForms(defs, read(), { characters: [
    { name: 'June Bell', born_from: ['characters_julie', 'events_dinner'] },
    { name: 'Julie', born_from: ['characters_julie_mercer'] },
    { name: 'older woman', born_from: ['characters_june'] },
    { node: 'characters_june', expected_version: 3, born_from: ['events_dinner', 'characters_julie'] },
    { name: 'Officer Reed', born_from: ['characters_julie'] }] }, { label: 'Binding' });
  const c = r.forms.characters;
  assert.equal(c.length, 5, 'nothing is dropped, not even the update that only held the refused link');
  assert.deepEqual(c[0].born_from, ['events_dinner']);
  assert.deepEqual(c[1].born_from, ['characters_julie_mercer']);
  assert.deepEqual(c[2].born_from, ['characters_june']);
  assert.deepEqual(c[3].born_from, ['events_dinner']);
  assert.deepEqual(c[4].born_from, []);
  assert.equal(c[0].notes, 'Binding grouped with Julie (characters_julie); kept distinct: differently named persona');
  assert.equal(c[0].notes, identityNote('Binding', 'Julie', 'characters_julie'));
  assert.equal(c[3].notes, identityNote('Binding', 'Julie', 'characters_julie'));
  assert.equal('notes' in c[1], false);
  assert.equal(r.identity.length, 3);
  assert.equal(r.repairs[IDENTITY_REASON], 3);
  assert.ok(r.identity.every(x => x.reason === IDENTITY_REASON && x.kind === 'characters'));
  assert.equal(r.identity[1].node, 'characters_june');
  // the other node of each pair: Julie has no entry in these forms, so her three lines are deferred (their own change)
  assert.deepEqual(r.deferred.map(d => d.node), ['characters_julie', 'characters_julie', 'characters_julie']);
  assert.ok(r.deferred.some(d => d.line === 'Binding grouped with June Bell; kept distinct: differently named persona'));
  assert.ok(r.deferred.some(d => d.line === identityNote('Binding', 'June', 'characters_june')));
});

test('repairForms: identity_of and created-earlier parent — notes on both entries, nothing removed', { skip: !exists }, () => {
  const r = repairForms(defs, read(), { characters: [{ name: 'Ann' }, { name: 'Zed', born_from: ['Ann'], identity_of: 'characters_julie' }] });
  assert.deepEqual(r.forms.characters[1].born_from, []);
  assert.equal('identity_of' in r.forms.characters[1], false);
  assert.equal(r.identity.length, 2);
  assert.equal(r.forms.characters.length, 2);
  assert.equal(r.forms.characters[0].notes, identityNote('Write', 'Zed'), 'the created-earlier parent carries the line itself');
  assert.equal(r.forms.characters[1].notes, [identityNote('Write', 'Julie', 'characters_julie'), identityNote('Write', 'Ann')].join('\n'));
  assert.deepEqual(r.deferred, [{ node: 'characters_julie', line: identityNote('Write', 'Zed') }]);
});

test('prepareWrite: nothing is skipped; identity counted; notes counted; the other node is deferred', { skip: !exists }, () => {
  const w = prepareWrite(defs, read(), { characters: [{ name: 'June Bell', born_from: ['characters_julie', 'events_dinner'], time_points: ['time_point_0001'] }] });
  assert.equal(w.reasons[IDENTITY_REASON], 1);
  assert.equal(w.repairs[IDENTITY_REASON], 1);
  assert.deepEqual(w.skipped, []);
  assert.equal(w.identity[0].parent, 'characters_julie');
  assert.equal(w.forms.characters.length, 1);
  assert.deepEqual(w.forms.characters[0].born_from, ['events_dinner']);
  assert.equal(w.notes_written, 2);
  assert.deepEqual(w.deferred, [{ node: 'characters_julie', line: identityNote('Write', 'June Bell') }]);
});

test('prevalidate sends everything: entries Story Atom might refuse are advisory only', { skip: !exists }, () => {
  const forms = {
    characters: [{ name: 'Bad Parent', born_from: ['nobody_at_all'] }, { node: 'characters_julie', expected_version: 99, bogus_field: 1 }, {}],
    nonsense_kind: [{ name: 'X' }],
    semantic_relation: [{ node: 'dialogue_hello', relation: 'held_by', target: 'nothing', time_points: ['time_point_0042'] }, { node: 'nowhere', relation: 'x' }],
    time_point: [{ time_point: 'time_point_0777', location: 'Nowhere', time_of_day: 'teatime', surprise: true }],
  };
  const p = prevalidate(defs, read(), forms);
  assert.deepEqual(p.forms, forms, 'every entry is returned untouched');
  assert.deepEqual(p.skipped, []);
  assert.deepEqual(p.reasons, {});
  assert.ok(Array.isArray(p.advisory));
  const w = prepareWrite(defs, read(), forms);
  assert.deepEqual(w.skipped, []);
  assert.equal(w.forms.nonsense_kind.length, 1);
  assert.equal(w.forms.characters.length, 3);
  assert.equal(w.forms.time_point.length, 1);
  assert.equal(w.forms.time_point[0].surprise, true, 'a time point keeps its fields; Story Atom notes what does not fit');
  assert.equal(w.forms.time_point[0].time_of_day, 'teatime');
});
