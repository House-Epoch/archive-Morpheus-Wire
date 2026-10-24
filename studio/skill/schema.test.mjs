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
const { loadDefs, tier1Text, identityConflict, personalName, repairForms, prepareWrite, prevalidate, identityNote, deferredForms, IDENTITY_REASON, S } = await import('./schema.mjs');

const defs = exists ? await loadDefs() : null;
const node = (id, kind, name, extra = {}) => ({ id, kind, name, version: 1, time_points: ['time_point_0001', 'time_point_0002'], ...extra });
const read = (extraNodes = []) => ({
  nodes: [node('characters_julie', 'characters', 'Julie'), node('characters_julie_mercer', 'characters', 'Julie Mercer'), node('characters_june', 'characters', 'June', { version: 3 }),
    node('events_dinner', 'events', 'Dinner'), node('dialogue_hello', 'dialogue', 'Hello'), node('characters_reed', 'characters', 'Reed'), node('locations_bar', 'locations', 'The Bar'),
    node('actions_walk', 'action', 'Walk'), ...extraNodes],
  parents: { characters_julie: ['events_dinner'], characters_julie_mercer: [], characters_june: ['events_dinner'] },
  time_points: [{ id: 'time_point_0001' }, { id: 'time_point_0002' }, { id: 'time_point_0003' }],
  semantic: [],
});
// two nodes share the name "Reed" (an ambiguous name); the exact id characters_reed still wins
const readAmbiguous = () => read([node('characters_reed_2', 'characters', 'Reed')]);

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

test('semantic relations: every relation is written as given (target id, all its time points, expected_version); only a target with no node lands as text', { skip: !exists }, () => {
  const input = { semantic_relation: [
    { node: 'dialogue_hello', relation: 'spoken_by', target: 'characters_julie', time_points: ['time_point_0001'], expected_version: 1 },
    { node: 'dialogue_hello', relation: 'spoken_by', target: 'Julie Mercer', time_points: ['time_point_0001', 'time_point_0003'], expected_version: 'x' },
    { node: 'dialogue_hello', relation: 'spoken_by', target: 'Ghost Speaker', time_points: ['time_point_0001'], expected_version: 1 },
    { node: 'missing_node', relation: 'spoken_by', target: 'characters_julie', time_points: [] },
    { node: 'dialogue_hello', relation: 'held_by', target: 'characters_julie', time_points: ['time_point_0002'], expected_version: 1 }] };
  const copy = structuredClone(input);
  const r = repairForms(defs, read(), input);
  assert.deepEqual(input, copy, 'input not mutated');
  const [a, b, d, e] = r.forms.semantic_relation;
  assert.equal(r.forms.semantic_relation.length, 4, 'four relations written; the one with no target node is text');
  assert.deepEqual(a, { node: 'dialogue_hello', relation: 'spoken_by', target: 'characters_julie', time_points: ['time_point_0001'], expected_version: 1 });
  assert.equal(b.target, 'characters_julie_mercer', 'a unique name is written as its id');
  assert.deepEqual(b.time_points, ['time_point_0001', 'time_point_0003'], 'all time points the model gave are written');
  assert.equal(b.expected_version, 1, 'a non-integer version is filled from the node');
  assert.deepEqual(d, { node: 'missing_node', relation: 'spoken_by', target: 'characters_julie', time_points: [] }, 'a source node that is not in the graph is passed through as given');
  assert.equal(e.relation, 'held_by');
  assert.equal(e.target, 'characters_julie', 'a relation outside the rules is written as given (Story Atom decides)');
  assert.deepEqual(e.time_points, ['time_point_0002']);
  assert.equal(r.repairs['relation written as given (kinds outside the relation rules; Story Atom decides)'], 1);
  assert.equal(r.repairs['time_points not on source node written as given'], 1);
  assert.equal(r.repairs['relation kept as text landing (no target)'], 1);
  assert.deepEqual(r.deferred, [{ node: 'dialogue_hello', line: 'spoken_by: Ghost Speaker (kept: text landing, no target)' }]);
  assert.equal(r.notes_written, r.deferred.length);
});

test('semantic relation: an ambiguous name with no exact id is text (labelled); an exact id wins over the name', { skip: !exists }, () => {
  const r = repairForms(defs, readAmbiguous(), { semantic_relation: [
    { node: 'dialogue_hello', relation: 'spoken_by', target: 'Reed', time_points: ['time_point_0001'], expected_version: 1 },
    { node: 'dialogue_hello', relation: 'spoken_by', target: 'characters_reed_2', time_points: ['time_point_0001'], expected_version: 1 }] });
  assert.equal(r.forms.semantic_relation.length, 1);
  assert.equal(r.forms.semantic_relation[0].target, 'characters_reed_2');
  assert.deepEqual(r.deferred, [{ node: 'dialogue_hello', line: 'spoken_by: Reed (kept: text landing, ambiguous target, 2 matches)' }]);
  assert.equal(r.repairs['relation kept as text landing (ambiguous target)'], 1);
});

test('semantic relation: an unresolved owner (target text) lands on the source node notes, labelled; the deferred form carries it', { skip: !exists }, () => {
  const w = prepareWrite(defs, read(), { semantic_relation: [{ node: 'dialogue_hello', relation: 'spoken_by', target: 'The Tall Stranger', time_points: ['time_point_0001'], expected_version: 1 }] });
  assert.equal(w.forms.semantic_relation.length, 0);
  assert.deepEqual(w.deferred, [{ node: 'dialogue_hello', line: 'spoken_by: The Tall Stranger (kept: text landing, no target)' }]);
  assert.deepEqual(w.skipped, []);
  const f = deferredForms(read(), w.deferred);
  assert.deepEqual(f.dialogue, [{ node: 'dialogue_hello', expected_version: 1, notes: 'spoken_by: The Tall Stranger (kept: text landing, no target)' }]);
});

test('references: a unique name is written as its id; an unknown name is text (labelled); an exact id is written as given', { skip: !exists }, () => {
  const r = repairForms(defs, read(), { wardrobe: [{ name: 'Coat', worn_by: ['characters_julie', 'Julie Mercer', 'Nobody Known'] }] });
  const w = r.forms.wardrobe[0];
  assert.deepEqual(w.worn_by, ['characters_julie', 'Julie Mercer'], 'written values (the name is written as given, Story Atom resolves it)');
  assert.equal(w.notes, 'worn_by: Nobody Known (kept: text landing, no target)');
  assert.equal(r.repairs['reference kept as text landing (no target)'], 1);
});

test('references: an ambiguous name is text (labelled), never a guess; a single ref that is unknown is text and the field is removed', { skip: !exists }, () => {
  const r = repairForms(defs, readAmbiguous(), { wardrobe: [{ name: 'Coat', worn_by: ['Reed', 'characters_reed'] }, { name: 'Scarf', worn_by: ['Reed'] }],
    characters: [{ name: 'Max', identity_of: 'Nobody Known' }] });
  assert.deepEqual(r.forms.wardrobe[0].worn_by, ['characters_reed'], 'the exact id is written; the ambiguous name is text');
  assert.equal(r.forms.wardrobe[0].notes, 'worn_by: Reed (kept: text landing, ambiguous target, 2 matches)');
  assert.equal('worn_by' in r.forms.wardrobe[1], true);
  assert.deepEqual(r.forms.wardrobe[1].worn_by, [], 'a list whose every item is text is written as an empty list');
  assert.equal(r.forms.wardrobe[1].notes, 'worn_by: Reed (kept: text landing, ambiguous target, 2 matches)');
  assert.equal('identity_of' in r.forms.characters[0], false, 'a single ref with no target is removed from the field');
  assert.equal(r.forms.characters[0].notes, 'identity_of: Nobody Known (kept: text landing, no target)');
  assert.equal(r.repairs['reference kept as text landing (ambiguous target)'], 2);
});

test('fields: unknown field, enum miss and out-of-range number are written as given (not deleted, not clamped); a fitting enum case is normalised', { skip: !exists }, () => {
  const r = repairForms(defs, read(), { locations: [{ name: 'Hall', interior_exterior: 'Interior' }, { name: 'Yard', interior_exterior: 'sideways' }],
    characters: [{ name: 'Max', mood: 'tense', confidence: 1.7, marks: 'scar', appearance: ['tall', 'thin'] }] });
  assert.equal(r.forms.locations[0].interior_exterior, 'interior', 'an option in another case is normalised to the option');
  assert.equal(r.forms.locations[1].interior_exterior, 'sideways', 'an enum miss is written as given (Story Atom keeps it as text)');
  assert.equal('notes' in r.forms.locations[1], false, 'no code-side notes line for it');
  const m = r.forms.characters[0];
  assert.equal(m.mood, 'tense', 'an unknown field is written as given');
  assert.equal(m.confidence, 1.7, 'a number is not clamped');
  assert.deepEqual(m.marks, ['scar'], 'a text value is written into its declared list type');
  assert.equal(m.appearance, 'tall; thin', 'a list value into a text field is written as text');
  assert.equal(r.repairs['unknown field written as given (Story Atom keeps it as text)'], 1);
});

test('notes the model wrote are kept as written; the unknown field stays on the entry', { skip: !exists }, () => {
  const r = repairForms(defs, read(), { locations: [{ name: 'Hall', notes: 'Smells of lilies.', colour: 'green' }] });
  assert.equal(r.forms.locations[0].notes, 'Smells of lilies.');
  assert.equal(r.forms.locations[0].colour, 'green');
});

test('parents: a name resolves to its id; a created-earlier name is kept; a parent of another kind is written as given; an unknown parent is text (labelled)', { skip: !exists }, () => {
  const r = repairForms(defs, read(), { characters: [
    { name: 'Max', born_from: ['Dinner', 'locations_bar', 'nobody'], time_points: ['time_point_0001'], marks: 'scar' },
    { name: 'Max Jr', born_from: ['Max'] }] });
  const [a, b] = r.forms.characters;
  assert.deepEqual(a.born_from, ['events_dinner', 'locations_bar'], 'a parent of another kind is written as given');
  assert.equal(a.notes, 'born_from: nobody (kept: text landing, no target)');
  assert.deepEqual(a.time_points, ['time_point_0001']);
  assert.deepEqual(b.born_from, ['Max'], 'a node created earlier in these forms is referenced by its name');
  assert.equal(r.repairs['parent resolved by name'], 2);
  assert.equal(r.repairs['reference kept as text landing (no target)'], 1);
  assert.equal(r.notes_written, 1);
});

test('time points: every id that is in the graph or written in these forms is kept; an unknown one is text (labelled)', { skip: !exists }, () => {
  const r = repairForms(defs, read(), { time_point: [{ time_point: 'time_point_0004', location: 'The Bar' }],
    characters: [{ name: 'Max', time_points: ['time_point_0001', 'time_point_0099', 'time_point_0004'] }] });
  assert.deepEqual(r.forms.characters[0].time_points, ['time_point_0001', 'time_point_0004']);
  assert.equal(r.forms.characters[0].notes, 'time_points: time_point_0099 (kept: text landing, no target)');
  assert.equal(r.forms.time_point[0].location, 'The Bar', 'a time point is written as given');
});

test('identity: a differently named persona is written as the link the model gave (no hold, no notes line); recorded in the audit', { skip: !exists }, () => {
  const r = repairForms(defs, read(), { characters: [
    { name: 'June Bell', born_from: ['characters_julie', 'events_dinner'], identity_of: 'characters_julie' },
    { name: 'older woman', born_from: ['characters_june'] },
    { node: 'characters_june', expected_version: 3, born_from: ['events_dinner', 'characters_julie'] }] }, { label: 'Binding' });
  const c = r.forms.characters;
  assert.equal(c.length, 3, 'nothing is dropped');
  assert.deepEqual(c[0].born_from, ['characters_julie', 'events_dinner'], 'the held persona link is written');
  assert.equal(c[0].identity_of, 'characters_julie', 'the identity_of link is written');
  assert.equal('notes' in c[0], false, 'no kept-distinct line');
  assert.deepEqual(c[1].born_from, ['characters_june'], 'a descriptor may link');
  assert.deepEqual(c[2].born_from, ['events_dinner', 'characters_julie'], 'an update that adds a persona link is written too');
  assert.equal('notes' in c[2], false);
  assert.deepEqual(r.deferred, [], 'no other node receives a line');
  assert.equal(r.identity.length, 3);
  assert.ok(r.identity.every(x => x.reason === IDENTITY_REASON && x.kind === 'characters' && x.written === true));
  assert.equal(r.identity[2].node, 'characters_june');
  assert.equal(r.repairs[IDENTITY_REASON], 3);
});

test('identity: a created persona that is a differently named parent is written; the audit names both', { skip: !exists }, () => {
  const r = repairForms(defs, read(), { characters: [{ name: 'Ann' }, { name: 'Zed', born_from: ['Ann'], identity_of: 'characters_julie' }] });
  assert.deepEqual(r.forms.characters[1].born_from, ['Ann']);
  assert.equal(r.forms.characters[1].identity_of, 'characters_julie');
  assert.equal(r.identity.length, 2, 'Zed differs from Ann (a created parent) and from Julie: both are audited, both are written');
  assert.deepEqual(r.identity.map(x => x.parent), ['characters_julie', 'Ann']);
  assert.ok(r.identity.every(x => x.written === true));
  assert.deepEqual(r.deferred, []);
  assert.equal(r.forms.characters.length, 2);
});

test('prepareWrite: nothing is skipped; the held link is written and counted; no line is deferred to the other node', { skip: !exists }, () => {
  const w = prepareWrite(defs, read(), { characters: [{ name: 'June Bell', born_from: ['characters_julie', 'events_dinner'], time_points: ['time_point_0001'] }] });
  assert.equal(w.reasons[IDENTITY_REASON], 1);
  assert.equal(w.repairs[IDENTITY_REASON], 1);
  assert.deepEqual(w.skipped, []);
  assert.equal(w.identity[0].parent, 'characters_julie');
  assert.equal(w.forms.characters.length, 1);
  assert.deepEqual(w.forms.characters[0].born_from, ['characters_julie', 'events_dinner']);
  assert.equal(w.notes_written, 0);
  assert.deepEqual(w.deferred, []);
});

test('prevalidate never removes or changes a form: every entry is returned untouched (checked against a snapshot)', { skip: !exists }, () => {
  const forms = {
    characters: [{ name: 'Bad Parent', born_from: ['nobody_at_all'] }, { node: 'characters_julie', expected_version: 99, bogus_field: 1 }, {}],
    nonsense_kind: [{ name: 'X' }],
    semantic_relation: [{ node: 'dialogue_hello', relation: 'held_by', target: 'nothing', time_points: ['time_point_0042'] }, { node: 'nowhere', relation: 'x' }],
    time_point: [{ time_point: 'time_point_0777', location: 'Nowhere', time_of_day: 'teatime', surprise: true }],
  };
  const snapshot = structuredClone(forms);
  const p = prevalidate(defs, read(), forms);
  assert.deepEqual(forms, snapshot, 'the input forms were not changed');
  assert.deepEqual(p.forms, snapshot, 'every entry is returned untouched');
  assert.deepEqual(p.skipped, []);
  assert.deepEqual(p.reasons, {});
  assert.ok(Array.isArray(p.advisory) && p.advisory.length > 0, 'the checks are reported as advisory');
});

test('prepareWrite: a write with misfits keeps every entry; only no-target values are text', { skip: !exists }, () => {
  const forms = {
    characters: [{ name: 'Bad Parent', born_from: ['nobody_at_all'] }, { node: 'characters_julie', expected_version: 99, bogus_field: 1 }, {}],
    nonsense_kind: [{ name: 'X' }],
    semantic_relation: [{ node: 'dialogue_hello', relation: 'held_by', target: 'nothing', time_points: ['time_point_0042'] }, { node: 'nowhere', relation: 'x' }],
    time_point: [{ time_point: 'time_point_0777', location: 'Nowhere', time_of_day: 'teatime', surprise: true }],
  };
  const w = prepareWrite(defs, read(), forms);
  assert.deepEqual(w.skipped, []);
  assert.equal(w.forms.nonsense_kind.length, 1);
  assert.equal(w.forms.characters.length, 3);
  assert.equal(w.forms.characters[0].notes, 'born_from: nobody_at_all (kept: text landing, no target)');
  assert.equal(w.forms.characters[1].bogus_field, 1, 'an unknown field is written as given');
  assert.equal(w.forms.semantic_relation.length, 1, 'the relation with an unknown target is text on its source node');
  assert.equal(w.forms.semantic_relation[0].node, 'nowhere');
  assert.equal(w.forms.time_point.length, 1);
  assert.equal(w.forms.time_point[0].surprise, true, 'a time point keeps its fields; Story Atom notes what does not fit');
  assert.equal(w.forms.time_point[0].time_of_day, 'teatime');
});
