// N79: (1) a picked person settles "who first" (topic first_subject); (2) I4 holds for an accepted option in any case, article or markup form, and
// with an open production scene (the nd-38 Part A case: the place answered names "the lighthouse", whose yes was never re-proposed); (3) no make or
// approve question while a build_graph write landed in the turn (the nd-38 Part B turn 1 case).
import test from 'node:test';
import assert from 'node:assert/strict';
import { BUILD_ASK_RE, PLACE_QUESTION, brokenInvariant, isAnsweredQuestion, nextOpenQuestion, productionSteps, runChatTurn } from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_n79';
const U = 'u79';
const person = { id: U, email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
const at = () => new Date().toISOString();
const A = content => ({ role: 'assistant', content, at: at() });
const Uq = content => ({ role: 'user', content, at: at() });
const DESC = 'Peeling white paint, salt-stained windows, fog pressing in, one warm lamp inside.';
const DEFER = "Your call - suggest one and I'll confirm.";
const WHO = 'Who should we picture first?';
const LIGHTHOUSE_Q = 'Shall we go with the lighthouse?';
const julie = { id: 'held_1', name: 'Julie', fields: { role: 'lead', age: '17', look: 'thin, dark hair in a wet ponytail' } };

// The nd-38 Part A chat up to Turn 9: the place described, "Who should we picture first?" deferred, the lighthouse proposed and accepted,
// the storyboard yes, then the who-first question again after "I already said: Your call".
const partA = [
  A(PLACE_QUESTION), Uq(DESC),
  A('The look and that place still need saving before we go further.\n\nWho should we picture first?'), Uq(DEFER),
  A("I'll pick one person from the story and check the names so the suggestion is real.\n\n**Evan** is the one to start with. The story look is not saved yet. I'd go with the lighthouse. Shall we go with the lighthouse?"),
  Uq('Yes, go ahead.'),
  A('Got it.\n\nShall we start the storyboard with the opening scene?'), Uq('Yes, go ahead.'),
  A('Got it.\n\nWho should we picture first?'), Uq(`I already said: ${DEFER}`),
];
// Turn 9 of nd-38 Part A: the re-proposal of the accepted lighthouse (exact text).
const PART_A_TURN_9 = "Saving what you already confirmed, then I’ll name one person to picture first. I'd go with the lighthouse. Shall we go with the lighthouse?";

test('N79 I4 (nd-38 Part A, turn 9): the accepted lighthouse is not re-proposed, with the place answered (the open scene is no exemption)', () => {
  assert.equal(brokenInvariant(PART_A_TURN_9, { history: partA, held: [], script: '', making: 'storyboard' }), 4);
});

test('N79 I4: the same option in other forms (a lighthouse, bold, capitals) is one option and is not re-proposed', () => {
  assert.equal(brokenInvariant('Shall we go with a lighthouse?', { history: partA, held: [], script: '', making: 'storyboard' }), 4);
  assert.equal(brokenInvariant('Shall we go with **the lighthouse**?', { history: partA, held: [], script: '', making: 'storyboard' }), 4);
  assert.equal(brokenInvariant('Shall we go with Lighthouse?', { history: partA, held: [], script: '', making: 'storyboard' }), 4);
});

test('N79 I4: an option the person did not accept is not caught by I4 (the rule is the accepted or declined option only)', () => {
  assert.equal(brokenInvariant('Shall we go with the kitchen?', { history: partA, held: [], script: '', making: 'storyboard' }), 0);
});

test('N79 I4 cause: the production step names the lighthouse once the place is answered (why an open-scene exemption let it through)', () => {
  const steps = productionSteps({ making: 'storyboard', held: [], entries: partA, script: '' });
  // N80 (ruling 1): the lighthouse yes marked its start step done. N88 (ruling 1, A10): a done scene is never offered again, so the next step is the open
  // question about the moment, not its picture question.
  assert.equal(steps[0].name, null);
  assert.equal(steps[0].question, 'What should the light be like in the lighthouse?');
});

test('N79 ruling 1 (nd-38 Part A, turn 8): the who-first question is answered by the yes to the person proposed ("**Evan**")', () => {
  // The deferral chain of Part A: the Evan proposal's yes settles the first subject, so "Who should we picture first?" is not asked again.
  const history = partA.slice(0, 5).concat([Uq('Yes, go ahead.')]);
  assert.equal(isAnsweredQuestion(WHO, history, [], ''), true);
  assert.equal(brokenInvariant(WHO, { history, held: [], script: '', making: 'storyboard' }), 2);
});

test('N79 ruling 1: a picked name settles "who first"; the next question is not that question', () => {
  const history = [A(WHO), Uq('Julie is seventeen, thin, dark hair in a wet ponytail.'), A('Got it. Which look should the pictures have?')];
  assert.equal(isAnsweredQuestion(WHO, history, [julie], ''), true);
  const q = nextOpenQuestion([...history, Uq('Grey, with a yellow raincoat.')], [julie], { making: 'storyboard', script: '' });
  assert.ok(q, 'a candidate passes');
  assert.doesNotMatch(q, /who should we picture/i);
});

test('N79 ruling 1 (live38 L38-B-cast): "your call" hands the pick over, so the who-first question is not asked again', () => {
  const history = [A(WHO), Uq(DEFER), A('The fog and the cold blue already sit on her.\n\nWhat are we making: a comic, a storyboard or a video?')];
  assert.equal(isAnsweredQuestion(WHO, history, [julie], ''), true);
  assert.equal(brokenInvariant('The second step is done. Who should we picture first?', { history, held: [julie], script: '', making: null, notice: true }), 2);
});

test('N79 ruling 3 (nd-38 Part B turn 1): the make or change choice is an approval question during a build', () => {
  assert.equal(BUILD_ASK_RE.test('Shall I make it, or change something first?'), true);
  assert.equal(BUILD_ASK_RE.test('Shall I build it?'), true);
  assert.equal(BUILD_ASK_RE.test('Ready to build?'), true);
  assert.equal(BUILD_ASK_RE.test('Which look should the pictures have?'), false);
});

test('N79 ruling 3 (nd-38 Part B turn 1): a build_graph write that landed this turn replaces the make-or-change question', async () => {
  const store = createMemoryStore();
  const reply = "I'll build the story from your script now.\n\nGot it.\n\nShall I make it, or change something first?";
  const build = [{ id: 'c1', name: 'build_graph', args: '{"name":"The Lighthouse Keeper\'s Niece","text":"EXT. CLIFF ROAD - DAWN.","from_message":true}' }];
  let n = 0;
  await runChatTurn({
    person, project: P, text: "Here's my script, build it: The Lighthouse Keeper's Niece. EXT. CLIFF ROAD - DAWN.", store,
    ctx: {
      person, project: P, store,
      sa: async () => ok({ projects: [{ project_id: P, name: 'Lighthouse Keeper' }], time_points: 4, living_stage_complete: true }),
      activeBuild: async () => null, morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_79', project_id: P, status: 'awaiting_approval' }),
      pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
    },
    callModel: async ({ onText }) => {
      n += 1;
      if (n === 1) { onText?.(reply); return { text: reply, calls: build, usage: {} }; }
      return { text: '', calls: [], usage: {} };
    },
    model: 'm', questionGuard: true, retryWaits: [0, 0], toolWaitMs: 200, record: async () => undefined,
  });
  const stored = await store.readChat(U, P);
  const built = stored.some(e => e.role === 'tool' && e.name === 'build_graph' && e.ok);
  assert.equal(built, true, 'the build_graph write landed (else the case is not exercised)');
  const visible = stored.filter(e => e.role === 'assistant').map(e => e.content).join('\n');
  assert.doesNotMatch(visible, /make it, or change something first/i, visible);
  assert.doesNotMatch(visible, /shall i make it/i, visible);
});
