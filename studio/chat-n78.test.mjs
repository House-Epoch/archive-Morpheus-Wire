// N78: (1) with no scene heading, a step names the answered place (the lighthouse, or "the place you described"), never the place question;
// (2) a future-save promise ("I'll keep X until ...", "I'll save X and Y, then ...", "I'll lock X in") with no landed save write is dropped;
// (3) once a build is under way (a started notice, or a build write landed), a stale Approve or card-ready line is dropped.
import test from 'node:test';
import assert from 'node:assert/strict';
import { PLACE_QUESTION, brokenInvariant, dropSoftSaves, nextOpenQuestion, productionSteps, runChatTurn } from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_n78';
const U = 'u78';
const person = { id: U, email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
const DESC = 'Peeling white paint, salt-stained windows, fog pressing in, one warm lamp inside.';
const DEFER = "Your call - suggest one and I'll confirm.";
const at = () => new Date().toISOString();
const A = content => ({ role: 'assistant', content, at: at() });
const Uq = content => ({ role: 'user', content, at: at() });
// A held cast note with a look: the cast looks are answered, so the places and the steps are the open gaps.
const julie = { id: 'held_1', name: 'Julie', fields: { role: 'lead', age: '17', look: 'thin, dark hair in a wet ponytail' } };
const mkCtx = (store, { building = null } = {}) => ({
  person, project: P, store,
  // A finished graph (the making is read only then), as in the N65 harness.
  sa: async () => ok({ projects: [{ project_id: P, name: 'Julie Opening' }], time_points: 4, living_stage_complete: true }),
  activeBuild: async () => building,
  morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_1', project_id: P, status: 'awaiting_approval' }),
  pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
});
// The place is answered by the person's description (no held place, no script scene heading).
const described = [A(PLACE_QUESTION), Uq(DESC), A('Noted. The place is set for the picture.')];

test('N78 A10: a place answered with no scene heading: the step names the lighthouse, not the place question', () => {
  const steps = productionSteps({ making: 'storyboard', held: [julie], entries: described, script: '' });
  assert.equal(steps.length, 1);
  assert.equal(steps[0].question, 'Shall we start the first frame with the lighthouse?', JSON.stringify(steps));
  assert.notEqual(steps[0].question, PLACE_QUESTION);
});

// N93 (ruling 3, A6): a yes to the place names no place, so the step is not "the place you described"; the places question is asked.
test('N93 A6: with no place described (a yes to the place), the places question is asked, never "the place you described"', () => {
  const steps = productionSteps({ making: 'storyboard', held: [julie], entries: [A(PLACE_QUESTION), Uq('Yes.')], script: '' });
  assert.equal(steps[0].question, PLACE_QUESTION);
});

test('N78 A10: with no place answered the places gap is still the question', () => {
  const steps = productionSteps({ making: 'storyboard', held: [julie], entries: [A('Got it.')], script: '' });
  assert.equal(steps[0].question, PLACE_QUESTION);
});

test('N78 A10: nextOpenQuestion finds the named step after the place question was asked and answered', () => {
  const history = [...described, A('Shall we start the first frame with the lighthouse?'), Uq('Hmm, not sure yet.')];
  const q = nextOpenQuestion(history, [julie], { making: 'storyboard', script: '' });
  assert.ok(q, 'a candidate passes');
  assert.doesNotMatch(q, /which place/i);
});

test('N78 A10 turn: "your call" after the answered place proposes the lighthouse, and no place question is stored', async () => {
  const store = createMemoryStore();
  await store.setProject(U, P, { making: 'storyboard' });
  await store.writeHeld(U, P, [julie]);
  await store.appendChat(U, P, [...described, A('Got it. Which look should the pictures have?'), Uq('Grainy 90s film.')]);
  await runChatTurn({
    person, project: P, text: DEFER, store, ctx: mkCtx(store), model: 'm', questionGuard: true, retryWaits: [0, 0], toolWaitMs: 200, record: async () => undefined,
    callModel: async ({ onText }) => { const text = 'I\'d start with the person inside, the one by the warm lamp. Which place should we picture first?'; onText?.(text); return { text, calls: [], usage: {} }; },
  });
  const stored = (await store.readChat(U, P)).filter(e => e.role === 'assistant').at(-1).content;
  assert.doesNotMatch(stored, /which place should we picture first/i, stored);
  assert.match(stored, /lighthouse\?/, stored);
});

test('N78 A10 turn: the place answered in the chat is not asked again after a reload of the stored chat', async () => {
  const store = createMemoryStore();
  await store.setProject(U, P, { making: 'storyboard' });
  await store.writeHeld(U, P, [julie]);
  await store.appendChat(U, P, [...described]);
  const stored = await store.readChat(U, P);
  const q = nextOpenQuestion(stored, [julie], { making: 'storyboard', script: '' });
  assert.notEqual(q, PLACE_QUESTION);
});

test('N78 B14: "I\'ll save the storyboard choice and the lighthouse look, then pick one person" with no save write is dropped', () => {
  const text = 'I\'ll save the storyboard choice and the lighthouse look, then pick one person to picture first.';
  assert.equal(dropSoftSaves(text, { wrote: false }).trim(), '');
  assert.equal(dropSoftSaves(`${text} Which one should it be?`, { wrote: false }).trim(), 'Which one should it be?');
});

test('N78 B14: the same promise is kept once a save write landed in the turn', () => {
  const text = 'I\'ll save the storyboard choice and the lighthouse look, then pick one person to picture first.';
  assert.equal(dropSoftSaves(text, { wrote: true }), text);
});

test('N78 B9: "I\'ll keep ... until the story is ready" with no hold landed is dropped', () => {
  const text = 'I\'ll keep the storyboard choice with the lighthouse look until the story is ready, then ask how the pictures should feel.';
  assert.equal(dropSoftSaves(text, { wrote: false }).trim(), '');
});

test('N78: "I\'ll lock the look in." with no save write is dropped; "I\'ll keep asking until you pick." is not a save and stays', () => {
  assert.equal(dropSoftSaves('I\'ll lock the lighthouse look in.', { wrote: false }).trim(), '');
  assert.equal(dropSoftSaves('I\'ll keep asking until you pick.', { wrote: false }), 'I\'ll keep asking until you pick.');
});

test('N78: a "not saved yet" line is kept', () => {
  const text = 'The storyboard choice is not saved yet.';
  assert.equal(dropSoftSaves(text, { wrote: false }), text);
});

test('N78 B1: a card-ready and nothing-saved line is dropped once the build started (started notice), the question stays', async () => {
  const store = createMemoryStore();
  await store.setProject(U, P, { making: 'storyboard' });
  await store.writeHeld(U, P, [julie]);
  const at2 = at();
  await store.appendChat(U, P, [
    Uq('Yes, go ahead.'),
    { role: 'user', notice: true, notice_key: 'r78:started', content: 'The build has started.', at: at2 },
    A('Your story is being made now.'),
  ]);
  const reply = 'The Lighthouse Keeper\'s Niece is on a card, ready to build from your script. Until you do, nothing is saved. Which look should the pictures have?';
  await runChatTurn({
    person, project: P, text: 'Where are we?', store, ctx: mkCtx(store, { building: null }), model: 'm', questionGuard: true, retryWaits: [0, 0], toolWaitMs: 200, record: async () => undefined,
    callModel: async ({ onText }) => { onText?.(reply); return { text: reply, calls: [], usage: {} }; },
  });
  const stored = (await store.readChat(U, P)).filter(e => e.role === 'assistant').at(-1).content;
  assert.doesNotMatch(stored, /on a card|ready to build|nothing is saved/i, stored);
  assert.match(stored, /Which look should the pictures have\?$/, stored);
});

test('N78: a bold line that starts a paragraph is not a bullet, so the question after it is still the reply\'s last question (I1 holds)', () => {
  const text = 'The storyboard is the plan.\n\n**Julie** still needs a face for the cover. Who should we picture first?';
  assert.equal(brokenInvariant(text, { history: [], held: [], script: '', making: 'storyboard' }), 0);
});
