// STATES WIRE (STEP 1 CONFIRM STATES, spec 413:2401): story_atom_states suggest / accept / decline, the maturity gate, DECIDE
// (one model call per cast: SAME | NEW | BACK TO), and the state_evidence flag closing once the person has chosen.
// No live model: callModel is a stub that records its input.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createUser, createProject } from '../../service/sa/projects.mjs';
import { createNode, updateNodeMerged } from '../../service/sa/nodes.mjs';
import { timePointId } from '../../service/sa/ids.mjs';
import { statesAction, listStates } from '../../service/sa/states.mjs';
import { callTool } from '../../service/sa/tools.mjs';

const tp = n => timePointId(n);
const EVAN = 'character_evan';
const STORY = ['Evan waits.', 'Evan comes in soaked.', 'Evan stays.', 'Evan storms out bloody.', 'Evan takes off his shirt.'];

// texts[i] is the source text of time point i+1; mature = the pre-graph is complete (living stage finished)
async function fixture(texts, { mature = true } = {}) {
  const store = createMemoryStore();
  const user = await createUser(store, { name: 'Nik' });
  const project = await createProject(store, { owner_id: user.id, name: 'Julie' });
  for (const [i, text] of texts.entries())
    await store.insert('sa_time_points', { project_id: project.id, id: tp(i + 1), order: i + 1, text, source_span: {} });
  if (mature) await store.update('sa_projects', { id: project.id }, { living_stage_completed_at: '2026-10-23T00:00:00.000Z' });
  return { store, user: user.id, project_id: project.id };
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
}

// Evan: dark suit, wet shirt (t2-t3), bloody shirt (t4), then no stated look at t5 where he takes off his shirt (a B trigger)
async function evanStory(store, project_id) {
  await seeCast(store, project_id, { id: EVAN, name: 'Evan', at: [1, 2, 3, 4, 5],
    looks: { 1: 'age 32, dark suit', 2: 'age 32, wet shirt', 3: 'age 32, wet shirt', 4: 'age 32, bloody shirt' } });
  await createNode(store, { project_id, id: 'action_shirt', kind: 'action', name: 'Evan takes off his shirt',
    fields: { _semantic_relations: [{ relation: 'done_by', target: EVAN, time_points: [tp(5)] }] }, time_points: [tp(5)] });
}

// a stubbed DECIDE model: returns the given decisions and records every request it was sent
function stub(decisions) {
  const calls = [];
  const callModel = async req => { calls.push(req); return { decisions }; };
  return { callModel, calls };
}

const suggest = (store, project_id, user, extra = {}) => statesAction(store, { project_id, user, action: 'suggest', ...extra });
const act = (store, project_id, user, args) => statesAction(store, { project_id, user, ...args });

test('maturity: suggest, accept and decline refuse until the pre-graph is complete (GRAPH_NOT_MATURE)', async () => {
  const { store, user, project_id } = await fixture(STORY, { mature: false });
  await evanStory(store, project_id);
  const { callModel, calls } = stub([]);
  for (const args of [{ action: 'suggest' }, { action: 'accept', suggestions: [1] }, { action: 'decline', suggestions: [1] }])
    await assert.rejects(statesAction(store, { project_id, user, callModel, ...args }), /GRAPH_NOT_MATURE/);
  assert.equal(calls.length, 0);
  assert.deepEqual(await store.list('sa_flags', { project_id }), []);
});

test('suggest returns the possible states as plain fields and raises the state_evidence flag', async () => {
  const { store, user, project_id } = await fixture(STORY);
  await evanStory(store, project_id);
  const { callModel, calls } = stub([
    { time_point: tp(2), answer: 'NEW', look: 'wet shirt' },
    { time_point: tp(4), answer: 'NEW', look: 'bloody shirt' },
    { time_point: tp(5), answer: 'NEW', look: 'shirt off' },
  ]);
  const r = await suggest(store, project_id, user, { callModel });
  assert.equal(calls.length, 1);
  assert.equal(r.suggestions.length, 3);
  const [wet, bloody, off] = r.suggestions;
  assert.deepEqual([wet.index, wet.stated, wet.basis, wet.confidence, wet.flagged], [1, true, 'stated', 0.5, true]);
  assert.equal(wet.summary, 'Evan: age 32, wet shirt (stated, 50% confidence)');
  assert.deepEqual(wet.time_points, [tp(2), tp(3)]);
  assert.equal(bloody.index, 2);
  assert.equal(off.stated, false);
  assert.equal(off.basis, 'inferred');
  assert.equal(off.look, 'shirt off');
  assert.equal(off.flagged, false);
  for (const s of r.suggestions) assert.doesNotMatch(s.summary, /time_point|character_/, 'the chat reads names, not ids');
  assert.deepEqual(r.flags.map(f => [f.cast, f.action]), [[EVAN, 'raised']]);
});

test('accept by index makes a confirmed state pinned to its time points; the list read back drops it', async () => {
  const { store, user, project_id } = await fixture(STORY);
  await evanStory(store, project_id);
  const { callModel } = stub([{ time_point: tp(2), answer: 'NEW', look: 'wet shirt' }, { time_point: tp(4), answer: 'NEW', look: 'bloody shirt' },
    { time_point: tp(5), answer: 'NEW', look: 'shirt off' }]);
  await suggest(store, project_id, user, { callModel });
  const r = await act(store, project_id, user, { action: 'accept', suggestions: [1], callModel });
  assert.equal(r.changed.length, 1);
  assert.equal(r.changed[0].status, 'confirmed');
  const node = await store.get('sa_nodes', { project_id, id: r.changed[0].state });
  assert.equal(node.kind, 'state');
  assert.equal(node.fields.of_node, EVAN);
  assert.equal(node.fields.confirmed, true);
  assert.deepEqual(node.time_points, [tp(2), tp(3)]);
  assert.deepEqual(r.suggestions.map(s => s.look), ['age 32, bloody shirt', 'shirt off']);   // the accepted change is no longer suggested
  const listed = (await listStates(store, project_id)).casts[0].states;
  assert.deepEqual(listed.map(s => s.status), ['confirmed']);
});

test('accept by key, decline by key: the flag closes once every flagged change is chosen; the dropped state is history', async () => {
  const { store, user, project_id } = await fixture(STORY);
  await evanStory(store, project_id);
  const { callModel, calls } = stub([{ time_point: tp(2), answer: 'NEW', look: 'wet shirt' }, { time_point: tp(4), answer: 'NEW', look: 'bloody shirt' },
    { time_point: tp(5), answer: 'NEW', look: 'shirt off' }]);
  const first = await suggest(store, project_id, user, { callModel });
  const [wet, bloody] = first.suggestions;
  assert.equal((await store.list('sa_flags', { project_id, kind: 'state_evidence', status: 'open' })).length, 1);

  const afterAccept = await act(store, project_id, user, { action: 'accept', suggestions: [wet.key], callModel });
  assert.deepEqual(afterAccept.flags.map(f => f.action), ['updated'], 'bloody is still flagged, so the flag stays open');
  assert.equal((await store.list('sa_flags', { project_id, kind: 'state_evidence', status: 'open' })).length, 1);

  const afterDecline = await act(store, project_id, user, { action: 'decline', suggestions: [bloody.key], callModel });
  assert.deepEqual(afterDecline.flags.map(f => [f.cast, f.action]), [[EVAN, 'resolved']]);
  assert.deepEqual(await store.list('sa_flags', { project_id, kind: 'state_evidence', status: 'open' }), []);
  assert.deepEqual((await listStates(store, project_id)).casts[0].states.map(s => s.status), ['confirmed', 'dropped']);
  assert.equal(afterDecline.suggestions.some(s => s.look === 'age 32, bloody shirt'), false, 'a declined change is never suggested again');
  assert.equal(calls.length, 1, 'DECIDE is cached: suggest, accept and decline share one model call');
});

test('DECIDE BACK TO merges the trigger into the earlier look it returns to', async () => {
  const { store, user, project_id } = await fixture(STORY);
  await evanStory(store, project_id);
  const { callModel } = stub([{ time_point: tp(2), answer: 'NEW', look: 'wet shirt' }, { time_point: tp(4), answer: 'NEW', look: 'bloody shirt' },
    { time_point: tp(5), answer: 'BACK TO', back_to: tp(2) }]);
  const r = await suggest(store, project_id, user, { callModel });
  assert.equal(r.suggestions.length, 2);
  const wet = r.suggestions.find(s => s.look === 'age 32, wet shirt');
  assert.deepEqual(wet.time_points, [tp(2), tp(3), tp(5)]);
  assert.equal(wet.decision, 'BACK TO');
  assert.equal(wet.back_to, tp(2));
  assert.deepEqual(wet.hints, ['A', 'B']);
  assert.equal(wet.confidence, 0.9);
});

test('DECIDE SAME drops the trigger: no state is made for it', async () => {
  const { store, user, project_id } = await fixture(STORY);
  await evanStory(store, project_id);
  const { callModel } = stub([{ time_point: tp(2), answer: 'NEW', look: 'wet shirt' }, { time_point: tp(4), answer: 'SAME' },
    { time_point: tp(5), answer: 'NEW', look: 'shirt off' }]);
  const r = await suggest(store, project_id, user, { callModel });
  assert.deepEqual(r.suggestions.map(s => s.look), ['age 32, wet shirt', 'shirt off']);
});

test('C-only trigger with no stated look is NEW and INFERRED, even when the model answers SAME', async () => {
  const { store, user, project_id } = await fixture(['Evan sits.', 'The next morning, Evan stays.']);
  await seeCast(store, project_id, { id: EVAN, name: 'Evan', at: [1, 2], looks: { 1: 'age 30, dark suit' } });
  const { callModel } = stub([{ time_point: tp(2), answer: 'SAME', look: 'a fresh shirt, the next morning' }]);
  const r = await suggest(store, project_id, user, { callModel });
  assert.equal(r.suggestions.length, 1);
  const [s] = r.suggestions;
  assert.equal(s.stated, false);
  assert.equal(s.decision, 'NEW');
  assert.equal(s.look, 'a fresh shirt, the next morning');
  assert.equal(s.confidence, 0.2);
  assert.equal(s.flagged, false);
  assert.deepEqual(r.flags, []);
});

test('decide: false is the deterministic path: no model call, no decisions applied', async () => {
  const { store, user, project_id } = await fixture(STORY);
  await evanStory(store, project_id);
  const { callModel, calls } = stub([]);
  const r = await suggest(store, project_id, user, { callModel, decide: false });
  assert.equal(calls.length, 0);
  assert.deepEqual(r.suggestions.map(s => s.look), ['age 32, wet shirt', 'age 32, bloody shirt', null]);
  assert.ok(r.suggestions.every(s => s.decision === null));
});

test('DECIDE without a model client is skipped, not refused: the deterministic first pass is returned and says so', async () => {
  const { store, user, project_id } = await fixture(STORY);
  await evanStory(store, project_id);
  const plain = await suggest(store, project_id, user, { decide: false });
  const r = await suggest(store, project_id, user);
  assert.equal(r.decide, 'skipped_no_model');
  assert.match(r.suggest_how, /first pass/);
  assert.deepEqual(r.suggestions, plain.suggestions, 'no model: the suggestions are exactly the deterministic read');
  assert.equal((await store.get('sa_nodes', { project_id, id: EVAN })).fields.state_decide, undefined, 'nothing decided, nothing cached');
});

test('accept and decline without a model client take the first-pass suggestions and report the skip', async () => {
  const { store, user, project_id } = await fixture(STORY);
  await evanStory(store, project_id);
  const r = await suggest(store, project_id, user);
  const first = r.suggestions.find(s => s.kind === 'state');
  const acc = await act(store, project_id, user, { action: 'accept', suggestions: [first.key] });
  assert.equal(acc.changed.length, 1);
  assert.equal(acc.decide, 'skipped_no_model');
  assert.match(acc.suggest_how, /first pass/);
  const left = acc.suggestions.find(s => s.kind === 'state');
  const dec = await act(store, project_id, user, { action: 'decline', suggestions: [left.key] });
  assert.equal(dec.changed.length, 1);
  assert.equal(dec.decide, 'skipped_no_model');
});

test('with a model client the reply has no skip marker and the normal suggest text', async () => {
  const { store, user, project_id } = await fixture(STORY);
  await evanStory(store, project_id);
  const { callModel } = stub([{ time_point: tp(2), answer: 'NEW', look: 'wet shirt' }, { time_point: tp(4), answer: 'NEW', look: 'bloody shirt' },
    { time_point: tp(5), answer: 'SAME' }]);
  const r = await suggest(store, project_id, user, { callModel });
  assert.equal(r.decide, undefined);
  assert.doesNotMatch(r.suggest_how, /first pass/);
});

test('DECIDE cached answers still apply without a model client (no skip, same suggestions as the model run)', async () => {
  const { store, user, project_id } = await fixture(STORY);
  await evanStory(store, project_id);
  const { callModel } = stub([{ time_point: tp(2), answer: 'NEW', look: 'wet shirt' }, { time_point: tp(4), answer: 'NEW', look: 'bloody shirt' },
    { time_point: tp(5), answer: 'SAME' }]);
  const modelRun = await suggest(store, project_id, user, { callModel });
  const cached = await suggest(store, project_id, user);
  assert.equal(cached.decide, undefined);
  assert.deepEqual(cached.suggestions, modelRun.suggestions);
});

test('a malformed DECIDE answer is refused and nothing is cached', async () => {
  const { store, user, project_id } = await fixture(STORY);
  await evanStory(store, project_id);

  const bad = stub([{ time_point: tp(2), answer: 'MAYBE' }]);
  await assert.rejects(suggest(store, project_id, user, { callModel: bad.callModel }), /DECIDE_BAD_OUTPUT/);
  assert.equal((await store.get('sa_nodes', { project_id, id: EVAN })).fields.state_decide, undefined);
});

test('the DECIDE cache is keyed by the evidence: a new stated change asks the model again', async () => {
  const { store, user, project_id } = await fixture([...STORY, 'Evan leaves.']);
  await evanStory(store, project_id);
  const { callModel, calls } = stub([{ time_point: tp(2), answer: 'NEW', look: 'wet shirt' }, { time_point: tp(4), answer: 'NEW', look: 'bloody shirt' },
    { time_point: tp(5), answer: 'NEW', look: 'shirt off' }]);
  await suggest(store, project_id, user, { callModel });
  await suggest(store, project_id, user, { callModel });
  assert.equal(calls.length, 1);
  await updateNodeMerged(store, { project_id, id: EVAN, build: cur => ({ time_points: [...cur.time_points, tp(6)],
    fields: { ...cur.fields, appearance: 'age 32, bloody shirt' } }) });
  await suggest(store, project_id, user, { callModel });
  assert.equal(calls.length, 2);
});

test('DECIDE sees only the cast evidence and trigger points, not the script', async () => {
  const { store, user, project_id } = await fixture(STORY);
  await evanStory(store, project_id);
  const { callModel, calls } = stub([{ time_point: tp(2), answer: 'NEW', look: 'wet shirt' }, { time_point: tp(4), answer: 'NEW', look: 'bloody shirt' },
    { time_point: tp(5), answer: 'NEW', look: 'shirt off' }]);
  await suggest(store, project_id, user, { callModel });
  const sent = JSON.stringify(calls[0].input);
  assert.doesNotMatch(sent, /comes in soaked/, 'no source text from the script');
  assert.equal(calls[0].task, 'decide_states');
  assert.match(calls[0].system, /SAME · NEW · BACK TO earlier state/);
  assert.deepEqual(calls[0].input.trigger_points.map(t => t.time_point), [tp(2), tp(4), tp(5)]);
});

test('a D age variant is never a state: accept refuses it, and a cast with no triggers makes no model call', async () => {
  const { store, user, project_id } = await fixture(['Evan sits.', 'Evan stands.', 'Evan leaves.']);
  await seeCast(store, project_id, { id: EVAN, name: 'Evan', at: [1, 2, 3], looks: { 1: 'age 32, dark suit', 3: 'age 45, dark suit' } });
  const { callModel, calls } = stub([]);
  const r = await suggest(store, project_id, user, { callModel });
  assert.equal(calls.length, 0);
  assert.deepEqual(r.suggestions.map(s => [s.kind, s.look]), [['identity', 'age 45']]);
  await assert.rejects(act(store, project_id, user, { action: 'accept', suggestions: [r.suggestions[0].key], callModel }), /NOT_A_STATE/);
  await assert.rejects(act(store, project_id, user, { action: 'accept', suggestions: [1], callModel }), /NOT_A_STATE/);
  await assert.rejects(act(store, project_id, user, { action: 'accept', suggestions: [9], callModel }), /NO_SUCH_SUGGESTION/);
  assert.deepEqual(await store.list('sa_nodes', { project_id, kind: 'state' }), []);
});

test('the served tool round trip: suggest, then accept by index, with the model seam in the tool deps', async () => {
  const { store, user, project_id } = await fixture(STORY);
  await evanStory(store, project_id);
  const { callModel, calls } = stub([{ time_point: tp(2), answer: 'NEW', look: 'wet shirt' }, { time_point: tp(4), answer: 'NEW', look: 'bloody shirt' },
    { time_point: tp(5), answer: 'NEW', look: 'shirt off' }]);
  const ctx = { store, deps: { callModel } };
  const listed = await callTool(ctx, user, 'story_atom_states', { project_id, action: 'suggest' });
  assert.equal(listed.suggestions.length, 3);
  const accepted = await callTool(ctx, user, 'story_atom_states', { project_id, action: 'accept', suggestions: [1] });
  assert.equal(accepted.changed[0].status, 'confirmed');
  assert.equal(calls.length, 1);
  await assert.rejects(callTool(ctx, 'user_someone_else', 'story_atom_states', { project_id, action: 'suggest' }), /NO_SUCH_PROJECT/);
});
