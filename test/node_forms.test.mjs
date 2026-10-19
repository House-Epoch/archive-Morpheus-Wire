import test from 'node:test';
import assert from 'node:assert/strict';
import { issueNodeForm, compileNodeForm, defaultEntryDescriptors, stageKinds } from '../service/node_forms.mjs';
import { LEVEL_KINDS } from '../service/level_contract.mjs';

const point = 'time_point_0001';
const graph = nodes => ({ revision: 1, nodes, time_points: [{ id: point, text: 'Evan waits inside the room.' }] });
const node = (id, fields = {}, extra = {}) => ({ id, kind: id.split('_')[0], version: 1, fields: { name: id.slice(id.indexOf('_') + 1), ...fields },
  born_from: [], born_from_pending: true, time_points: [point], relations: [], ...extra });
const issue = (stage, snapshot, entries, extra = {}) => issueNodeForm({ form_id: 'form_test', stage, graph: snapshot, time_points: [point], entries, ...extra });
const choose = (form, entry, field, nodeId) => form.entries[entry].choices[field].find(option => option.node_id === nodeId)?.label;
const edit = issued => structuredClone(issued);
const errors = result => result.flags.map(flag => flag.code);
function extraction() {
  const snapshot = graph([]), issued = issue('extract', snapshot, [{ kind: 'location' }, { kind: 'action' }, { kind: 'character' }]);
  const filled = edit(issued);
  filled.entries[0].fields.name = 'Room';
  filled.entries[1].fields.name = 'Evan waits';
  filled.control.completion = 'done';
  return { snapshot, issued, filled };
}

test('forms expose forty canonical kinds across stages without permitting silent L6 authoring', () => {
  const allowed = new Set(['extract', 'cleanup', 'development', 'living', 'rehydrate'].flatMap(stage => stageKinds(stage)));
  for (const { prefix } of LEVEL_KINDS) assert.ok(allowed.has(prefix) || ['color', 'media_style', 'sound', 'ambience', 'camera', 'narrative_voice'].includes(prefix), prefix);
  assert.equal(stageKinds('cleanup').includes('relationship'), false, 'cleanup conflict remains unresolved');
  assert.equal(stageKinds('development').includes('relationship'), true);
  assert.throws(() => issue('extract', graph([]), [{ kind: 'world' }]), /stage/);
  assert.throws(() => issue('living', graph([]), [{ kind: 'sound' }]), /stage/);
  const form = issue('living', graph([]), [{ kind: 'sound' }], { confirmed_kinds: ['sound'] });
  assert.equal(form.entries[0].kind, 'sound');
  assert.equal(form.kind_enum.includes('movement'), false);
  const descriptors = defaultEntryDescriptors({ stage: 'extract', graph: graph([]), time_points: [point] });
  assert.equal(descriptors.length, 7);
});

test('blank entries do not create nodes or optional-field flags; optional fields on actual writes do', () => {
  const { snapshot, issued, filled } = extraction();
  const result = compileNodeForm(issued, filled, snapshot);
  assert.equal(result.accepted, true, JSON.stringify(result.flags));
  assert.equal(result.done, true);
  assert.deepEqual(result.nodes.map(node => node.id), ['location_room', 'action_evan_waits']);
  assert.ok(result.flags.length > 0);
  assert.ok(result.flags.every(flag => flag.kind === 'optional_field_empty'));
  assert.ok(result.flags.every(flag => !flag.target.startsWith('character_')));
  assert.ok(result.nodes.every(node => node.born_from_pending));
  assert.deepEqual(issued.entries[0].fields.name, '', 'compiling never mutates the issued template');
});

test('continue supports unbounded later batches; completeness is checked only on done', () => {
  const snapshot = graph([]), issued = issue('extract', snapshot, [{ kind: 'character' }]), filled = edit(issued);
  filled.entries[0].fields.name = 'Evan Mercer';
  filled.control.completion = 'continue';
  const continued = compileNodeForm(issued, filled, snapshot);
  assert.equal(continued.accepted, true);
  assert.equal(continued.done, false);
  filled.control.completion = 'done';
  const finished = compileNodeForm(issued, filled, snapshot);
  assert.equal(finished.accepted, false);
  assert.ok(errors(finished).includes('extract_location_required'));
  assert.ok(errors(finished).includes('extract_action_required'));
});

test('metadata, entry counts, structural IDs and nontext values cannot be supplied by the host', () => {
  const { snapshot, issued, filled } = extraction();
  const attacks = [
    form => form.entries.push(structuredClone(form.entries[0])),
    form => { form.entries[0].kind = 'world'; },
    form => { form.entries[0].fields.id = 'location_intruder'; },
    form => { form.entries[0].fields.name = { id: 'location_intruder' }; },
    form => { form.entries[0].expected_version = 77; },
    form => { form.entries[0].fields.time_points.push('Moment 0001'); }
  ];
  for (const attack of attacks) {
    const malicious = edit(filled); attack(malicious);
    const result = compileNodeForm(issued, malicious, snapshot);
    assert.equal(result.accepted, false);
    assert.ok(errors(result).includes('form_shape_mismatch'));
  }
  const malicious = edit(filled);
  malicious.entries[0].fields.time_points[0] = point;
  const result = compileNodeForm(issued, malicious, snapshot);
  assert.equal(result.accepted, false);
  assert.ok(errors(result).includes('unissued_choice'), 'raw IDs are not choice labels');
});

test('code resolves new-entry selections and preserves exact dialogue text', () => {
  const snapshot = graph([]), issued = issue('extract', snapshot, [{ kind: 'character' }, { kind: 'dialogue' }]), filled = edit(issued);
  filled.entries[0].fields.name = 'Evan Mercer';
  filled.entries[1].fields.name = 'Evan says wait';
  filled.entries[1].fields.text = '  Wait—what? “I said no!”  ';
  filled.entries[1].fields.dialogue_kind = 'speech';
  filled.entries[1].fields.spoken_by = issued.entries[1].choices.spoken_by.find(option => option.entry_id === 'form_entry_0001').label;
  filled.control.completion = 'continue';
  const result = compileNodeForm(issued, filled, snapshot);
  assert.equal(result.accepted, true, JSON.stringify(result.flags));
  const dialogue = result.nodes.find(node => node.kind === 'dialogue');
  assert.equal(dialogue.fields.text, '  Wait—what? “I said no!”  ');
  assert.deepEqual(dialogue.relations, [{ relation: 'spoken_by', target_id: 'character_evan_mercer', time_points: [point] }]);
});

test('known selections reuse issued node versions and retain already known parents', () => {
  const evan = node('character_evan_mercer', { name: 'Evan Mercer' }, { born_from: ['event_meeting'], born_from_pending: false });
  const event = node('event_meeting', {}, { born_from_pending: true });
  const snapshot = graph([evan, event]), issued = issue('extract', snapshot, [{ kind: 'character' }]), filled = edit(issued);
  filled.entries[0].fields.existing = choose(issued, 0, 'existing', evan.id);
  filled.entries[0].fields.appearance_hair = 'black hair';
  const current = structuredClone(snapshot); current.nodes[0].version = 9;
  const result = compileNodeForm(issued, filled, current);
  assert.equal(result.accepted, true, JSON.stringify(result.flags));
  assert.equal(result.nodes[0].expected_version, 1, 'CAS expectations come from issuance, never the fresh graph');
  assert.deepEqual(result.nodes[0].born_from, ['event_meeting']);
  assert.equal(result.nodes[0].fields.appearance_evidence[point].hair, 'black hair');
});

test('parent selectors are exact allowed kinds and complete validation checks the entire graph', () => {
  const character = node('character_evan_mercer');
  const snapshot = graph([character]), issued = issue('living', snapshot, [{ kind: 'goal' }]), filled = edit(issued);
  filled.entries[0].fields.name = 'Evan escapes';
  filled.entries[0].fields.time_points[0] = 'Moment 0001';
  filled.entries[0].fields.born_from[0] = choose(issued, 0, 'born_from', character.id);
  filled.control.completion = 'done';
  const result = compileNodeForm(issued, filled, snapshot, { living_complete: true });
  assert.equal(result.accepted, false);
  assert.ok(result.flags.some(flag => flag.target === character.id && flag.code === 'born_from_required'));
});

test('cleanup nesting updates parent contents with an issued expected version', () => {
  const parent = node('location_house', { name: 'House', contents: ['stairs'] });
  const child = node('location_room', { name: 'Room' });
  const snapshot = graph([parent, child]), issued = issue('cleanup', snapshot, [{ kind: 'location', target_id: child.id }]), filled = edit(issued);
  filled.entries[0].fields.parent = choose(issued, 0, 'parent', parent.id);
  const result = compileNodeForm(issued, filled, snapshot);
  assert.equal(result.accepted, true, JSON.stringify(result.flags));
  assert.deepEqual(result.nodes.find(node => node.id === parent.id).fields.contents, ['stairs', child.id]);
  assert.deepEqual(result.nodes.find(node => node.id === child.id).relations, [{ relation: 'inside', target_id: parent.id, time_points: [point] }]);
  assert.equal(result.nodes.find(node => node.id === parent.id).expected_version, 1);
});

test('merge unions stated fields, tombstones members and rewrites every canonical dependent reference', () => {
  const full = node('character_officer_reed', { name: 'Officer Reed', appearance: { hair: 'black' } });
  const short = node('character_reed', { name: 'Reed', appearance: { face: 'scar' } });
  const relationship = node('relationship_partner', { from: short.id, to: 'character_other' }, { kind: 'relationship', born_from: [short.id], born_from_pending: false });
  const other = node('character_other');
  const snapshot = graph([full, short, relationship, other]), issued = issue('cleanup', snapshot, [{ kind: 'character', operation: 'merge' }]), filled = edit(issued);
  filled.entries[0].fields.existing = choose(issued, 0, 'existing', full.id);
  filled.entries[0].fields.merge_members[0] = choose(issued, 0, 'merge_members', short.id);
  filled.entries[0].fields.reason = 'The source calls the same officer Reed.';
  filled.entries[0].fields.evidence[0] = 'Moment 0001';
  const result = compileNodeForm(issued, filled, snapshot);
  assert.equal(result.accepted, true, JSON.stringify(result.flags));
  assert.deepEqual(result.removals, [{ id: short.id, expected_version: 1 }]);
  assert.deepEqual(result.nodes.find(node => node.id === full.id).fields.appearance, { hair: 'black', face: 'scar' });
  const dependent = result.nodes.find(node => node.id === relationship.id);
  assert.equal(dependent.fields.from, full.id);
  assert.deepEqual(dependent.born_from, [full.id]);
  assert.equal(dependent.expected_version, 1);
  assert.ok(result.validation_context.structural_rewrites.includes(relationship.id));
  assert.equal(result.nodes.find(node => node.id === full.id).fields.merge_evidence, undefined);
  assert.equal(result.audit[0].operation, 'merge');
});

test('protected locations cannot be merged and splits require a known group plus source evidence', () => {
  const black = node('location_black'), room = node('location_room');
  const snapshot = graph([black, room]), issued = issue('cleanup', snapshot, [{ kind: 'location', operation: 'merge' }]), filled = edit(issued);
  filled.entries[0].fields.existing = choose(issued, 0, 'existing', room.id);
  filled.entries[0].fields.merge_members[0] = choose(issued, 0, 'merge_members', black.id);
  filled.entries[0].fields.reason = 'They look similar.';
  filled.entries[0].fields.evidence[0] = 'Moment 0001';
  assert.ok(errors(compileNodeForm(issued, filled, snapshot)).includes('protected_location_merge'));
  const group = node('character_friends', { cast_kind: 'group', members: ['Evan'] });
  const groupGraph = graph([group]), split = issue('cleanup', groupGraph, [{ kind: 'character', operation: 'split' }]), answer = edit(split);
  answer.entries[0].fields.name = 'Evan Mercer';
  answer.entries[0].fields.group = choose(split, 0, 'group', group.id);
  answer.entries[0].fields.evidence[0] = 'Moment 0001';
  const result = compileNodeForm(split, answer, groupGraph);
  assert.equal(result.accepted, true, JSON.stringify(result.flags));
  assert.equal(result.nodes[0].fields.split_from, undefined);
  assert.equal(result.audit[0].group_id, group.id);
  assert.deepEqual(result.removals, []);
});

test('removal is an issued operation and retains every affected version expectation', () => {
  const character = node('character_evan'), goal = node('goal_escape', {}, { born_from: [character.id], born_from_pending: false });
  const snapshot = graph([character, goal]), issued = issue('living', snapshot, [{ kind: 'goal', operation: 'remove', target_id: goal.id }]), filled = edit(issued);
  filled.entries[0].fields.confirmation = 'remove';
  const result = compileNodeForm(issued, filled, snapshot);
  assert.equal(result.accepted, true, JSON.stringify(result.flags));
  assert.deepEqual(result.nodes, []);
  assert.deepEqual(result.removals, [{ id: goal.id, expected_version: 1 }]);
});

test('location parent and optional content corrections replace active truth, with audit outside fields', () => {
  const oldParent = node('location_old_house', { name: 'Old house', contents: ['location_room'] });
  const nextParent = node('location_new_house', { name: 'New house' });
  const child = node('location_room', { name: 'Room', description: 'Incorrect old description' }, {
    relations: [{ relation: 'inside', target_id: oldParent.id, time_points: [point] }]
  });
  const snapshot = graph([oldParent, nextParent, child]), issued = issue('cleanup', snapshot, [{ kind: 'location', target_id: child.id }]), filled = edit(issued);
  filled.entries[0].fields.parent = choose(issued, 0, 'parent', nextParent.id);
  filled.entries[0].fields.description = '';
  const result = compileNodeForm(issued, filled, snapshot);
  assert.equal(result.accepted, true, JSON.stringify(result.flags));
  const changed = result.nodes.find(node => node.id === child.id);
  assert.deepEqual(changed.relations.map(edge => edge.target_id), [nextParent.id]);
  assert.equal(changed.fields.description, undefined);
  assert.ok(result.flags.some(flag => flag.kind === 'optional_field_empty' && flag.target === child.id));
  assert.ok(result.audit.some(item => item.operation === 'clear' && item.fields.includes('description')));
  const current = graph(snapshot.nodes.map(original => ({ ...original, ...(result.nodes.find(changed => changed.id === original.id) || {}) })));
  const none = issue('cleanup', current, [{ kind: 'location', target_id: child.id }]), cleared = edit(none);
  cleared.entries[0].fields.parent = 'none';
  const clearedResult = compileNodeForm(none, cleared, current);
  assert.equal(clearedResult.accepted, true, JSON.stringify(clearedResult.flags));
  assert.deepEqual(clearedResult.nodes.find(node => node.id === child.id).relations, []);
});

test('correcting a speaker replaces the prior scoped spoken_by link', () => {
  const first = node('character_first'), second = node('character_second');
  const line = node('dialogue_greeting', { text: 'Hello.', dialogue_kind: 'speech' }, {
    relations: [{ relation: 'spoken_by', target_id: first.id, time_points: [point] }]
  });
  const snapshot = graph([first, second, line]), issued = issue('cleanup', snapshot, [{ kind: 'dialogue', target_id: line.id }]), filled = edit(issued);
  filled.entries[0].fields.spoken_by = choose(issued, 0, 'spoken_by', second.id);
  const result = compileNodeForm(issued, filled, snapshot);
  assert.equal(result.accepted, true, JSON.stringify(result.flags));
  assert.deepEqual(result.nodes.find(node => node.id === line.id).relations.map(relation => relation.target_id), [second.id]);
});

test('merge refuses a newly invented target even when its name looks fuller', () => {
  const snapshot = graph([node('character_reed'), node('character_officer')]);
  const issued = issue('cleanup', snapshot, [{ kind: 'character', operation: 'merge' }]), filled = edit(issued);
  filled.entries[0].fields.merge_members[0] = choose(issued, 0, 'merge_members', 'character_reed');
  filled.entries[0].fields.merge_members[1] = choose(issued, 0, 'merge_members', 'character_officer');
  filled.entries[0].fields.reason = 'The officer is called Reed.';
  filled.entries[0].fields.evidence[0] = 'Moment 0001';
  const result = compileNodeForm(issued, filled, snapshot);
  assert.equal(result.accepted, false);
  assert.ok(errors(result).includes('merge_target_required'));
});

test('living forms complete pending extraction parents through L1-L4 foundations', () => {
  const initial = [
    node('character_evan'), node('location_room'), node('action_wait'),
    node('wardrobe_coat'), node('prop_chair')
  ];
  const additions = [
    ['time', 'Main', ['time_point']], ['space', 'Story', ['time_point']],
    ['genre', 'Drama', []], ['theme', 'Belonging', []],
    ['setting', 'City', ['space', 'time']], ['world', 'City', ['setting']],
    ['culture', 'City', ['world']], ['story_time', 'Present', ['time']]
  ];
  const snapshot = graph(initial), descriptors = [
    ...additions.map(([kind]) => ({ kind })), ...initial.map(node => ({ kind: node.kind, target_id: node.id }))
  ];
  const issued = issue('living', snapshot, descriptors), filled = edit(issued);
  for (let index = 0; index < additions.length; index++) {
    const [kind, name, parents] = additions[index];
    filled.entries[index].fields.name = name;
    filled.entries[index].fields.time_points[0] = 'Moment 0001';
    parents.forEach((parent, slot) => {
      const option = parent === 'time_point'
        ? issued.entries[index].choices.born_from.find(option => option.node_id === point)
        : issued.entries[index].choices.born_from.find(option => option.entry_id &&
            issued.entries.find(entry => entry.entry_id === option.entry_id)?.kind === parent);
      filled.entries[index].fields.born_from[slot] = option.label;
    });
  }
  const parentKinds = { character: 'culture', location: 'setting', action: 'character', wardrobe: 'character', prop: 'culture' };
  for (let offset = 0; offset < initial.length; offset++) {
    const index = additions.length + offset, parent = parentKinds[initial[offset].kind];
    const option = issued.entries[index].choices.born_from.find(option => option.node_id
      ? initial.find(node => node.id === option.node_id)?.kind === parent
      : issued.entries.find(entry => entry.entry_id === option.entry_id)?.kind === parent);
    filled.entries[index].fields.born_from[0] = option.label;
  }
  filled.control.completion = 'done';
  const result = compileNodeForm(issued, filled, snapshot, { living_complete: true });
  assert.equal(result.accepted, true, JSON.stringify(result.flags));
  assert.equal(result.done, true);
  assert.ok(result.nodes.every(node => !node.born_from_pending));
});

test('explicit graph changes expose all forty kinds without adding a new confirmation gate', () => {
  assert.equal(stageKinds('graph_change').length, 40);
  const issued = issue('graph_change', graph([]), [{ kind: 'sound' }]);
  assert.equal(issued.entries[0].kind, 'sound');
  assert.throws(() => issue('graph_change', graph([]), [{ kind: 'state' }]), /stage/);
});

test('multi-moment speaker corrections stay on their selected source moment', () => {
  const secondPoint = 'time_point_0002';
  const first = node('character_first', {}, { time_points: [point, secondPoint] });
  const second = node('character_second', {}, { time_points: [point, secondPoint] });
  const line = node('dialogue_greeting', { text: 'Hello.', dialogue_kind: 'speech' }, {
    time_points: [point, secondPoint],
    relations: [{ relation: 'spoken_by', target_id: first.id, time_points: [point, secondPoint] }]
  });
  const snapshot = graph([first, second, line]); snapshot.time_points.push({ id: secondPoint, text: 'Hello again.' });
  const issued = issueNodeForm({ form_id: 'form_multi', stage: 'cleanup', graph: snapshot, time_points: [point, secondPoint],
    entries: [{ kind: 'dialogue', target_id: line.id }] });
  const filled = edit(issued), entry = filled.entries[0];
  entry.fields.spoken_by = entry.fields.spoken_by.map(() => '');
  const firstChoice = entry.choices.spoken_by.find(option => option.node_id === first.id && option.time_point_id === point);
  const secondChoice = entry.choices.spoken_by.find(option => option.node_id === second.id && option.time_point_id === secondPoint);
  entry.fields.spoken_by[0] = firstChoice.label;
  entry.fields.spoken_by[1] = secondChoice.label;
  const result = compileNodeForm(issued, filled, snapshot);
  assert.equal(result.accepted, true, JSON.stringify(result.flags));
  const relations = result.nodes.find(node => node.id === line.id).relations;
  assert.deepEqual(relations, [
    { relation: 'spoken_by', target_id: first.id, time_points: [point] },
    { relation: 'spoken_by', target_id: second.id, time_points: [secondPoint] }
  ]);
  const duplicate = edit(filled);
  duplicate.entries[0].fields.spoken_by[2] = entry.choices.spoken_by.find(option => option.node_id === first.id && option.time_point_id === secondPoint).label;
  assert.ok(errors(compileNodeForm(issued, duplicate, snapshot)).includes('multiple_relation_targets'));
});

test('a content-only update preserves existing relation time scopes exactly', () => {
  const secondPoint = 'time_point_0002', cast = node('character_evan', {}, { time_points: [point, secondPoint] });
  const line = node('dialogue_greeting', { text: 'Hello.', dialogue_kind: 'speech' }, {
    time_points: [point, secondPoint], relations: [{ relation: 'spoken_by', target_id: cast.id, time_points: [point] }]
  });
  const snapshot = graph([cast, line]); snapshot.time_points.push({ id: secondPoint, text: 'No speech.' });
  const issued = issueNodeForm({ form_id: 'form_scoped', stage: 'cleanup', graph: snapshot, time_points: [point, secondPoint],
    entries: [{ kind: 'dialogue', target_id: line.id }] }), filled = edit(issued);
  filled.entries[0].fields.description = 'An opening greeting.';
  const result = compileNodeForm(issued, filled, snapshot);
  assert.equal(result.accepted, true, JSON.stringify(result.flags));
  assert.deepEqual(result.nodes.find(node => node.id === line.id).relations, line.relations);
});

test('multi-moment on-screen text accepts empty speaker slots and rejects selected speakers', () => {
  const secondPoint = 'time_point_0002';
  const cast = node('character_evan', {}, { time_points: [point, secondPoint] });
  const title = node('dialogue_title', { text: 'THE END', dialogue_kind: 'on_screen_text' }, {
    time_points: [point, secondPoint]
  });
  const snapshot = graph([cast, title]); snapshot.time_points.push({ id: secondPoint, text: 'The title remains.' });
  const issued = issueNodeForm({ form_id: 'form_screen_text', stage: 'cleanup', graph: snapshot,
    time_points: [point, secondPoint], entries: [{ kind: 'dialogue', target_id: title.id }] });
  const filled = edit(issued);
  assert.ok(Array.isArray(filled.entries[0].fields.spoken_by));
  assert.ok(filled.entries[0].fields.spoken_by.every(value => value === ''));
  filled.entries[0].fields.description = 'Closing title.';
  const result = compileNodeForm(issued, filled, snapshot);
  assert.equal(result.accepted, true, JSON.stringify(result.flags));
  assert.deepEqual(result.nodes.find(node => node.id === title.id).relations, []);
  const invalid = edit(filled);
  invalid.entries[0].fields.spoken_by[0] = issued.entries[0].choices.spoken_by[0].label;
  const rejected = compileNodeForm(issued, invalid, snapshot);
  assert.equal(rejected.accepted, false);
  assert.ok(errors(rejected).includes('on_screen_text_speaker'));
});

test('making a line on-screen text preserves spoken-by links outside the issued moments', () => {
  const secondPoint = 'time_point_0002', cast = node('character_evan', {}, { time_points: [point, secondPoint] });
  const line = node('dialogue_greeting', { text: 'Hello.', dialogue_kind: 'speech' }, {
    time_points: [point, secondPoint], relations: [{ relation: 'spoken_by', target_id: cast.id, time_points: [point] }]
  });
  const snapshot = graph([cast, line]); snapshot.time_points.push({ id: secondPoint, text: 'Hello appears as text.' });
  const issued = issueNodeForm({ form_id: 'form_screen_change', stage: 'cleanup', graph: snapshot,
    time_points: [secondPoint], entries: [{ kind: 'dialogue', target_id: line.id }] }), filled = edit(issued);
  filled.entries[0].fields.dialogue_kind = 'on_screen_text';
  const result = compileNodeForm(issued, filled, snapshot);
  assert.equal(result.accepted, true, JSON.stringify(result.flags));
  assert.deepEqual(result.nodes.find(node => node.id === line.id).relations, line.relations);
});

test('ordinary list corrections remove individual wrong items while extraction accumulates stated evidence', () => {
  const cast = node('character_friends', { cast_kind: 'group', marks: ['scar', 'wrong tattoo'], members: ['Evan', 'Wrong person'] });
  const location = node('location_room', { contents: ['chair', 'wrong television'] });
  const snapshot = graph([cast, location]), issued = issue('graph_change', snapshot, [
    { kind: 'character', target_id: cast.id }, { kind: 'location', target_id: location.id }
  ]), filled = edit(issued);
  filled.entries[0].fields.marks = 'scar';
  filled.entries[0].fields.members = 'Evan';
  filled.entries[1].fields.contents = 'chair';
  const result = compileNodeForm(issued, filled, snapshot);
  assert.equal(result.accepted, true, JSON.stringify(result.flags));
  const changedCast = result.nodes.find(node => node.id === cast.id);
  assert.deepEqual(changedCast.fields.marks, ['scar']);
  assert.deepEqual(changedCast.fields.members, ['Evan']);
  assert.deepEqual(result.nodes.find(node => node.id === location.id).fields.contents, ['chair']);

  const extract = issue('extract', snapshot, [{ kind: 'location' }]), extraction = edit(extract);
  extraction.entries[0].fields.existing = choose(extract, 0, 'existing', location.id);
  extraction.entries[0].fields.contents = 'table';
  const accumulated = compileNodeForm(extract, extraction, snapshot);
  assert.equal(accumulated.accepted, true, JSON.stringify(accumulated.flags));
  assert.deepEqual(accumulated.nodes[0].fields.contents, ['chair', 'wrong television', 'table']);
});

test('description-only edits do not refile unchanged appearance or condition evidence into other moments', () => {
  const secondPoint = 'time_point_0002';
  const cast = node('character_evan', {
    appearance: { hair: 'black hair', condition: 'wet coat' },
    appearance_evidence: { [point]: { hair: 'black hair', condition: 'wet coat' } }
  }, { time_points: [point, secondPoint] });
  const prop = node('prop_cup', {
    condition: 'cracked', condition_evidence: { [point]: 'cracked' }
  }, { time_points: [point, secondPoint] });
  const snapshot = graph([cast, prop]); snapshot.time_points.push({ id: secondPoint, text: 'They wait.' });
  const before = structuredClone(snapshot);
  const issued = issueNodeForm({ form_id: 'form_evidence_scope', stage: 'cleanup', graph: snapshot,
    time_points: [point, secondPoint], entries: [
      { kind: 'character', target_id: cast.id }, { kind: 'prop', target_id: prop.id }
    ] }), filled = edit(issued);
  filled.entries[0].fields.description = 'The character waits.';
  filled.entries[1].fields.description = 'A drinking cup.';
  const result = compileNodeForm(issued, filled, snapshot);
  assert.equal(result.accepted, true, JSON.stringify(result.flags));
  assert.deepEqual(result.nodes.find(node => node.id === cast.id).fields.appearance_evidence, cast.fields.appearance_evidence);
  assert.deepEqual(result.nodes.find(node => node.id === prop.id).fields.condition_evidence, prop.fields.condition_evidence);
  assert.deepEqual(snapshot, before, 'compilation must not mutate the source evidence snapshot');
});
