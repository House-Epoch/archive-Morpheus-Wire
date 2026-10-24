// STATE SUGGESTIONS (STEP 1 CONFIRM STATES): hints A-D, scoring, merge/reuse, threshold and the idempotent state_evidence flag.
// In-memory fixture: time points carry their source text, casts and locations get their real version history through
// createNode / updateNodeMerged, and actions link to the cast with the same done_by fact the extract writes.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createUser, createProject } from '../../service/sa/projects.mjs';
import { createNode, updateNodeMerged } from '../../service/sa/nodes.mjs';
import { timePointId } from '../../service/sa/ids.mjs';
import { answerFlag } from '../../service/sa/flags.mjs';
import { splitLook, statedLooks, suggestStates, listStateSuggestions, STATE_THRESHOLD } from '../../service/sa/state-suggest.mjs';

const tp = order => timePointId(order);
const stateFlags = (store, project_id, status) => store.list('sa_flags', { project_id, kind: 'state_evidence', ...(status ? { status } : {}) });

// texts[i] is the source text of time point i+1
async function fixture(texts) {
  const store = createMemoryStore();
  const user = await createUser(store, { name: 'Nik' });
  const project = await createProject(store, { owner_id: user.id, name: 'Julie' });
  for (const [i, text] of texts.entries())
    await store.insert('sa_time_points', { project_id: project.id, id: tp(i + 1), order: i + 1, text, source_span: {} });
  return { store, project_id: project.id };
}

// a cast seen at the given time point orders; looks[order] is the appearance the extract states there ('' = not stated)
async function seeCast(store, project_id, { id, name, at, looks = {} }) {
  const [first, ...rest] = at;
  await createNode(store, { project_id, id, kind: 'characters', name, fields: { appearance: looks[first] ?? '' }, time_points: [tp(first)] });
  for (const order of rest) {
    await updateNodeMerged(store, { project_id, id, build: cur => ({
      time_points: [...cur.time_points, tp(order)],
      fields: { ...cur.fields, appearance: looks[order] ?? '' },
    }) });
  }
  return id;
}

// an action that touches the cast at one time point (the done_by fact the SEMANTIC form writes on the action)
const action = (store, project_id, { id, name, cast, order }) => createNode(store, { project_id, id, kind: 'action', name,
  fields: { _semantic_relations: [{ relation: 'done_by', target: cast, time_points: [tp(order)] }] }, time_points: [tp(order)] });

const EVAN = 'character_evan_mercer';

test('splitLook reads the age and keeps the look comparable without it', () => {
  assert.deepEqual(splitLook('age: 45, grey hair'), { look: 'age: 45, grey hair', key: 'grey hair', age: 45 });
  assert.equal(splitLook('a 28-year-old woman, red coat').age, 28);
  assert.equal(splitLook('dark suit').age, null);
  assert.equal(splitLook('  '), null);
  assert.equal(splitLook(undefined), null);
});

test('statedLooks reads the look a time point introduced, and an empty look is not stated', async () => {
  const { store, project_id } = await fixture(['a', 'b', 'c']);
  await seeCast(store, project_id, { id: EVAN, name: 'Evan', at: [1, 2, 3], looks: { 1: 'dark suit', 2: '', 3: 'wet shirt' } });
  const looks = await statedLooks(store, project_id, EVAN);
  assert.equal(looks.get(tp(1)), 'dark suit');
  assert.equal(looks.has(tp(2)), false);
  assert.equal(looks.get(tp(3)), 'wet shirt');
});

test('A: a stated look that differs from the look in effect is a state (score 0.5, flagged), STATED', async () => {
  const { store, project_id } = await fixture(['Evan waits.', 'Evan comes in soaked.', 'Evan stays soaked.']);
  await seeCast(store, project_id, { id: EVAN, name: 'Evan', at: [1, 2, 3],
    looks: { 1: 'age 32, dark suit', 2: 'age 32, wet shirt, soaked', 3: 'age 32, wet shirt, soaked' } });
  const { suggestions } = await suggestStates(store, project_id);
  assert.equal(suggestions.length, 1);
  const [s] = suggestions;
  assert.equal(s.kind, 'state');
  assert.equal(s.stated, true);
  assert.equal(s.look, 'age 32, wet shirt, soaked');
  assert.equal(s.from_time_point, tp(2));
  assert.equal(s.to_time_point, tp(3));
  assert.deepEqual(s.time_points, [tp(2), tp(3)]);
  assert.deepEqual(s.hints.map(h => h.type), ['A']);
  assert.equal(s.score, 0.5);
  assert.equal(s.flagged, true);
});

test('B: an action touching the body without a stated look is INFERRED (stated false), score 0.4, not flagged', async () => {
  const { store, project_id } = await fixture(['Evan sits.', 'Evan takes off his jacket.', 'Evan talks.']);
  await seeCast(store, project_id, { id: EVAN, name: 'Evan', at: [1, 2, 3], looks: { 1: 'age 30, dark suit' } });
  await action(store, project_id, { id: 'action_jacket_off', name: 'Evan takes off his jacket', cast: EVAN, order: 2 });
  const [s] = await listStateSuggestions(store, project_id);
  assert.equal(s.kind, 'state');
  assert.equal(s.stated, false);
  assert.equal(s.look, null);
  assert.deepEqual(s.hints.map(h => h.type), ['B']);
  assert.equal(s.hints[0].detail, 'Evan takes off his jacket');
  assert.equal(s.score, 0.4);
  assert.equal(s.flagged, false);
  const r = await suggestStates(store, project_id);
  assert.deepEqual(r.flags, []);
});

test('B needs a body or clothing word and a link to this cast at that time point', async () => {
  const { store, project_id } = await fixture(['Evan sits.', 'Evan talks.']);
  await seeCast(store, project_id, { id: EVAN, name: 'Evan', at: [1, 2], looks: { 1: 'age 30, dark suit' } });
  await action(store, project_id, { id: 'action_talks', name: 'Evan talks', cast: EVAN, order: 2 });   // no body word
  await action(store, project_id, { id: 'action_wave', name: 'Evan wears a hat', cast: 'character_other', order: 2 });   // other cast
  assert.deepEqual(await listStateSuggestions(store, project_id), []);
});

test('C: time-skip words in the time point start an inferred state (score 0.2, not flagged)', async () => {
  const { store, project_id } = await fixture(['Evan sits.', 'The next morning, Evan sits again.']);
  await seeCast(store, project_id, { id: EVAN, name: 'Evan', at: [1, 2], looks: { 1: 'age 30, dark suit', 2: '' } });
  const [s] = await listStateSuggestions(store, project_id);
  assert.equal(s.stated, false);
  assert.deepEqual(s.hints.map(h => h.type), ['C']);
  assert.equal(s.score, 0.2);
  assert.equal(s.flagged, false);
});

test('C: a new location after a gap of 3 or more time points starts an inferred state; a gap of 2 does not', async () => {
  const far = await fixture(['Evan sits.', 'x', 'x', 'x', 'Evan walks in.']);
  await seeCast(far.store, far.project_id, { id: EVAN, name: 'Evan', at: [1, 5], looks: { 1: 'age 30, dark suit', 5: '' } });
  await createNode(far.store, { project_id: far.project_id, id: 'location_house', kind: 'locations', name: 'House', time_points: [tp(1)] });
  await createNode(far.store, { project_id: far.project_id, id: 'location_cafe', kind: 'locations', name: 'Cafe', time_points: [tp(5)] });
  const [s] = await listStateSuggestions(far.store, far.project_id);
  assert.deepEqual(s.hints.map(h => h.type), ['C']);
  assert.equal(s.from_time_point, tp(5));

  const near = await fixture(['Evan sits.', 'x', 'Evan walks in.']);
  await seeCast(near.store, near.project_id, { id: EVAN, name: 'Evan', at: [1, 3], looks: { 1: 'age 30, dark suit', 3: '' } });
  await createNode(near.store, { project_id: near.project_id, id: 'location_house', kind: 'locations', name: 'House', time_points: [tp(1)] });
  await createNode(near.store, { project_id: near.project_id, id: 'location_cafe', kind: 'locations', name: 'Cafe', time_points: [tp(3)] });
  assert.deepEqual(await listStateSuggestions(near.store, near.project_id), []);
});

test('C never fires on the first appearance (no earlier appearance to be away from)', async () => {
  const { store, project_id } = await fixture(['Evan walks in.', 'x', 'x', 'x']);
  await seeCast(store, project_id, { id: EVAN, name: 'Evan', at: [1], looks: { 1: 'age 30, dark suit' } });
  await createNode(store, { project_id, id: 'location_cafe', kind: 'locations', name: 'Cafe', time_points: [tp(1)] });
  assert.deepEqual(await listStateSuggestions(store, project_id), []);
});

test('D: an age change is an identity candidate, never a state, and raises no state flag', async () => {
  const { store, project_id } = await fixture(['Evan at 30.', 'Evan at 40.', 'Evan at 40 again.']);
  await seeCast(store, project_id, { id: EVAN, name: 'Evan', at: [1, 2, 3],
    looks: { 1: 'age 30, dark suit', 2: 'age 40, dark suit', 3: 'age 40, dark suit' } });
  const suggestions = await listStateSuggestions(store, project_id);
  assert.equal(suggestions.length, 1);
  const [s] = suggestions;
  assert.equal(s.kind, 'identity');
  assert.equal(s.look, 'age 40');
  assert.deepEqual(s.time_points, [tp(2), tp(3)]);
  assert.deepEqual(s.hints.map(h => h.type), ['D', 'D']);
  assert.equal(s.flagged, false);
  assert.deepEqual((await suggestStates(store, project_id)).flags, []);
});

test('merge and reuse: a look that returns after the base look is one suggestion with every time point it shows', async () => {
  const { store, project_id } = await fixture(['a', 'b', 'c', 'd']);
  await seeCast(store, project_id, { id: EVAN, name: 'Evan', at: [1, 2, 3, 4],
    looks: { 1: 'age 30, dark suit', 2: 'age 30, wet shirt', 3: 'age 30, dark suit', 4: 'age 30, wet shirt' } });
  const suggestions = await listStateSuggestions(store, project_id);
  assert.equal(suggestions.length, 1, 'the base look (time points 1 and 3) needs no state; wet shirt is one state');
  assert.deepEqual(suggestions[0].time_points, [tp(2), tp(4)]);
  assert.equal(suggestions[0].from_time_point, tp(2));
  assert.equal(suggestions[0].to_time_point, tp(4));
  assert.deepEqual(suggestions[0].hints.map(h => h.type), ['A', 'A']);
  assert.equal(suggestions[0].score, 0.5);
});

test('scores add per distinct hint type (A + B = 0.9) and cap at 1; the threshold is 0.5', async () => {
  const { store, project_id } = await fixture(['Evan sits.', 'Evan strips to his vest and bleeds.', 'Evan sits.']);
  await seeCast(store, project_id, { id: EVAN, name: 'Evan', at: [1, 2, 3],
    looks: { 1: 'age 30, dark suit', 2: 'age 30, vest, bloody', 3: 'age 30, vest, bloody' } });
  await action(store, project_id, { id: 'action_bleeds', name: 'Evan bleeds from a cut', cast: EVAN, order: 2 });
  const [s] = await listStateSuggestions(store, project_id);
  assert.deepEqual(s.hints.map(h => h.type), ['A', 'B']);
  assert.equal(s.score, 0.9);
  assert.equal(STATE_THRESHOLD, 0.5);
  assert.equal(s.flagged, true);
});

test('suggestions are ordered: states first, stated before inferred, and a cast filter limits the list', async () => {
  const { store, project_id } = await fixture(['Evan sits.', 'Evan changes.', 'Mei sits.', 'Mei takes off her coat.']);
  await seeCast(store, project_id, { id: EVAN, name: 'Evan', at: [1, 2], looks: { 1: 'age 30, dark suit', 2: 'age 30, wet shirt' } });
  await seeCast(store, project_id, { id: 'character_mei_lin', name: 'Mei', at: [3, 4], looks: { 3: 'age 25, red coat' } });
  await createNode(store, { project_id, id: 'action_mei_coat', kind: 'action', name: 'Mei takes off her coat',
    fields: { _semantic_relations: [{ relation: 'involves', target: 'character_mei_lin', time_points: [tp(4)] }] }, time_points: [tp(4)] });
  const all = await listStateSuggestions(store, project_id);
  assert.deepEqual(all.map(s => [s.cast, s.stated]), [[EVAN, true], ['character_mei_lin', false]]);
  const only = await suggestStates(store, project_id, { cast: 'character_mei_lin' });
  assert.deepEqual(only.suggestions.map(s => s.cast), ['character_mei_lin']);
});

test('state_evidence: one open flag per cast, refreshed in place, never stacked, and NO is final', async () => {
  const { store, project_id } = await fixture(['Evan waits.', 'Evan comes in soaked.', 'Evan stays.', 'Evan comes back.']);
  await seeCast(store, project_id, { id: EVAN, name: 'Evan', at: [1, 2, 3],
    looks: { 1: 'age 32, dark suit', 2: 'age 32, wet shirt, soaked', 3: 'age 32, wet shirt, soaked' } });

  const first = await suggestStates(store, project_id);
  assert.deepEqual(first.flags, [{ cast: EVAN, action: 'raised', flag: 'flag_000001' }]);
  const open = await stateFlags(store, project_id, 'open');
  assert.equal(open.length, 1);
  assert.equal(open[0].node, EVAN);
  assert.equal(open[0].source, 'system');
  assert.match(open[0].message, /wet shirt, soaked/);

  const again = await suggestStates(store, project_id);
  assert.deepEqual(again.flags, [{ cast: EVAN, action: 'unchanged', flag: 'flag_000001' }]);

  // a new stated change refreshes the same open flag instead of raising a second one
  await updateNodeMerged(store, { project_id, id: EVAN, build: cur => ({ time_points: [...cur.time_points, tp(4)],
    fields: { ...cur.fields, appearance: 'age 32, bloody shirt' } }) });
  const changed = await suggestStates(store, project_id);
  assert.equal(changed.flags[0].action, 'updated');
  assert.equal((await stateFlags(store, project_id)).length, 1);
  assert.match((await stateFlags(store, project_id, 'open'))[0].message, /bloody shirt/);

  // NO dismisses the flag; the same message does not come back
  await answerFlag(store, project_id, 'flag_000001', 'no');
  const after = await suggestStates(store, project_id);
  assert.deepEqual(after.flags, [{ cast: EVAN, action: 'dismissed', flag: null }]);
  assert.equal((await stateFlags(store, project_id)).length, 1);
});

test('no flag when nothing reaches the threshold; listing never raises a flag', async () => {
  const { store, project_id } = await fixture(['Evan sits.', 'Evan talks.']);
  await seeCast(store, project_id, { id: EVAN, name: 'Evan', at: [1, 2], looks: { 1: 'age 30, dark suit' } });
  await action(store, project_id, { id: 'action_talks', name: 'Evan talks', cast: EVAN, order: 2 });
  assert.deepEqual(await listStateSuggestions(store, project_id), []);
  assert.deepEqual((await suggestStates(store, project_id)).flags, []);
  assert.equal((await stateFlags(store, project_id)).length, 0);
});

test('a time point with no stated look and no hint yields no suggestion (the state carries forward)', async () => {
  const { store, project_id } = await fixture(['Evan sits.', 'Evan talks.', 'Evan leaves.']);
  await seeCast(store, project_id, { id: EVAN, name: 'Evan', at: [1, 2, 3], looks: { 1: 'age 30, dark suit' } });
  assert.deepEqual(await listStateSuggestions(store, project_id), []);
});
