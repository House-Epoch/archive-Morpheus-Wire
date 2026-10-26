// N88 (loop 44 last rows, live44 L44-A10 and L44-B15): (1) a scene whose frame is done is never offered again as "the next frame"; with no further
// distinct scene the next step is "Which moment should we picture next?" (ruling 1); (2) while the overall look is open or proposed in the reply, no frame
// or production step is asked; the look's confirm question or the look question is asked instead (ruling 2, I5 and the picker).
import test from 'node:test';
import assert from 'node:assert/strict';
import { LOOK_QUESTION, brokenInvariant, nextOpenQuestion, productionSteps, runChatTurn } from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_n88';
const U = 'u88';
const person = { id: U, email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
const at = () => new Date().toISOString();
const A = content => ({ role: 'assistant', content, at: at() });
const Uq = content => ({ role: 'user', content, at: at() });
const NEXT_Q = 'What should the light be like in the lighthouse?';
const PICTURE_Q = 'Shall we picture the next frame with the lighthouse?';
const lighthouse = { id: 'held_88', name: 'the lighthouse', fields: { look: 'peeling white paint, salt-stained windows, fog pressing in, one warm lamp inside' } };
const kitchen = { id: 'held_88k', name: 'the kitchen', fields: { look: 'low ceiling, a cold stove, one chair pulled out' } };
// A place held with no look yet: the overall look is still open for it.
const bareLighthouse = { id: 'held_88b', name: 'the lighthouse', fields: {} };

// A reply turn: the person's text after the stored history, the model's text as given. Returns the stored assistant text of the turn.
async function turn({ history = [], held = [], text, reply }) {
  const store = createMemoryStore();
  await store.writeHeld(U, P, held);
  await store.setProject(U, P, { making: 'storyboard' });
  if (history.length) await store.appendChat(U, P, history);
  await runChatTurn({
    person, project: P, text, store,
    ctx: {
      person, project: P, store,
      sa: async () => ok({ projects: [{ project_id: P, name: 'Lighthouse Keeper' }], time_points: 4, living_stage_complete: true }),
      activeBuild: async () => null, morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_88', project_id: P, status: 'awaiting_approval' }),
      pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
    },
    callModel: async () => ({ text: reply, calls: [], usage: {} }),
    model: 'm', questionGuard: true, retryWaits: [0, 0], toolWaitMs: 200, record: async () => undefined,
  });
  const stored = await store.readChat(U, P);
  return stored.filter(e => e.role === 'assistant' && !e.notice && String(e.content ?? '').trim()).at(-1)?.content ?? '';
}

// ---- L44-A10: the yes to "Shall we picture the next frame with the lighthouse?" marks that frame done.
const afterPictureYes = [A(PICTURE_Q), Uq('Yes, go ahead.')];

test('L44-A10: after the yes to the picture question, the done scene is not the next step; the open moment question is', () => {
  const steps = productionSteps({ making: 'storyboard', held: [lighthouse], entries: afterPictureYes, script: '' });
  assert.equal(steps.length, 1);
  assert.equal(steps[0].question, NEXT_Q);
  assert.equal(nextOpenQuestion(afterPictureYes, [lighthouse], { making: 'storyboard', script: '' }), NEXT_Q);
});

test('L44-A10: the done scene\'s picture question is never offered again (I2, stepDone)', () => {
  assert.equal(brokenInvariant(PICTURE_Q, { history: afterPictureYes, held: [lighthouse], script: '', making: 'storyboard' }), 2);
});

test('L44-A10: a distinct scene that is still open is the next step, the done one is left out', () => {
  const steps = productionSteps({ making: 'storyboard', held: [lighthouse, kitchen], entries: afterPictureYes, script: '' });
  assert.equal(steps.length, 1);
  assert.equal(steps[0].name, 'the kitchen');
  assert.doesNotMatch(steps[0].question, /lighthouse/);
});

test('L44-A10 (turn): the model asks the done picture question again; the stored reply ends with the open moment question', async () => {
  const stored = await turn({
    history: [A(PICTURE_Q), Uq('Yes, go ahead.')], held: [lighthouse], text: 'Yes, go ahead.',
    reply: `Got it, the lighthouse frame is on its way.\n\n${PICTURE_Q}`,
  });
  assert.doesNotMatch(stored, /Shall we picture the next frame with the lighthouse\?/, stored);
  assert.match(stored, /\?\s*$/, stored);
});

// ---- L44-B15: the overall look is open or proposed in the reply: no frame or production question until it is answered.
test('L44-B15: with the look open, the picker asks the look question, never a frame question', () => {
  const history = [A('Got it.')];
  assert.equal(nextOpenQuestion(history, [bareLighthouse], { making: 'storyboard', script: '' }), LOOK_QUESTION);
});

test('L44-B15: with the look open, the scene picture question is held back by I5', () => {
  assert.equal(brokenInvariant(PICTURE_Q, { history: [A('Got it.')], held: [bareLighthouse], script: '', making: 'storyboard' }), 5);
});

test('L44-B15: a reply that puts the look on the table is held back from its frame question (I5), even when the look is answered', () => {
  const reply = 'The look is quiet dread: fog and silence over the lighthouse.\n\nI\'d go with quiet dread. ' + PICTURE_Q;
  assert.equal(brokenInvariant(reply, { history: [A('Got it.'), Uq('Yes, go ahead.')], held: [lighthouse], script: '', making: 'storyboard' }), 5);
});

test('L44-B15: the look proposed in the previous reply leads with its confirm question, not a frame question', () => {
  const history = [A('The look is quiet dread. I\'d go with quiet dread.\n\nWhich look should the pictures have?'), Uq('Yes, go ahead.')];
  assert.equal(nextOpenQuestion(history, [bareLighthouse], { making: 'storyboard', script: '' }), 'Shall we go with quiet dread?');
});

test('L44-B15 (turn): the reply that proposes the look ends with its confirm question, not the frame question', async () => {
  const stored = await turn({
    history: [A('Got it.'), Uq('Yes, go ahead.')], held: [lighthouse], text: 'Yes, go ahead.',
    reply: `The look is quiet dread: fog and silence over the lighthouse.\n\nI'd go with quiet dread. ${PICTURE_Q}`,
  });
  assert.doesNotMatch(stored, /picture the next frame with the lighthouse/i, stored);
  assert.match(stored, /Shall we go with quiet dread\?\s*$/, stored);
});
