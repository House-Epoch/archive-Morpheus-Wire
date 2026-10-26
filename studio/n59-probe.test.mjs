// N59: the CN58 checker's failing scenarios as tests (runs/cn58-probe/probe.mjs, copied here; the probe itself is not edited).
// B2, B11b, B14, B16a, B20b, STALL-B19 (the nd-23 failures, each on its own state), and the over-reach rows O3 and O5 (O4 is a judgement row).
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  runChatTurn, fallbackQuestion, isAnsweredQuestion, answeredTopics, CAST_FORWARD, CHANGE_QUESTION, MAKING_QUESTION, PLACE_QUESTION,
} from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_n59_probe';
const U = 'u_n59';
const person = { id: U, email: 'probe@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
const mkCtx = store => ({
  person, project: P, store,
  sa: async () => ok({ projects: [{ project_id: P, name: 'Julie Opening' }], time_points: 4, living_stage_complete: true }),
  activeBuild: async () => null,
  morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_1', project_id: P, status: 'awaiting_approval' }),
  pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
});
const at = () => new Date().toISOString();
const A = content => ({ role: 'assistant', content, at: at() });
const Uq = content => ({ role: 'user', content, at: at() });
const lastQ = text => [...String(text).matchAll(/[^.!?\n]*\?/g)].at(-1)?.[0].trim() ?? '';
const note = (id, name, fields) => ({ id, name, fields, text: '', at: at() });
const JULIE_LOOK = 'thin, dark hair in a wet ponytail, yellow raincoat over a grey hoodie';
const MARY_LOOK = "grey bun, reading glasses on a cord, heavy fisherman's sweater";
const PROPOSAL = /\b(i'?d go with|i would go with|i'?d suggest|i would suggest|let'?s go with)\b/i;

// One person turn (or build notice) against seeded history and held notes; returns the assistant text stored for it.
async function scenario({ history = [], held = [], text = '', notice = null, model = [] }) {
  const store = createMemoryStore();
  if (history.length) await store.appendChat(U, P, history);
  if (held.length) await store.writeHeld(U, P, held);
  const queue = [...model];
  let skew = 0;
  await runChatTurn({
    person, project: P, text, notice, store, ctx: mkCtx(store), model: 'm', questionGuard: true, retryWaits: [0, 0], toolWaitMs: 200,
    clock: () => Date.now() + skew, log: () => undefined, record: async () => undefined,
    callModel: async () => {
      const r = queue.length ? queue.shift() : { text: '', calls: [] };
      return { text: r.text ?? '', calls: r.calls ?? [], usage: {} };
    },
  });
  const all = await store.readChat(U, P);
  const idx = all.map(e => e.role).lastIndexOf('user');
  return all.slice(idx + 1).filter(e => e.role === 'assistant' && e.content?.trim()).map(e => e.content).join('\n');
}

const HELD = () => [note('held_1', 'Julie', { role: 'lead', age: '17', look: JULIE_LOOK }), note('held_2', 'Aunt Mary', { role: 'aunt', age: 'sixties', look: MARY_LOOK })];
const B10_NOTICE_TEXT = 'The first step is done. Shall I sketch the next scene?';
const UPTO_OPENING = () => [
  A('Your story is being made now. Which of those is closest to the feel you want?'),
  Uq('Grainy 90s film, cold blue, a quiet mystery with dread underneath.'),
  A('Grainy 90s film, cold blue, with quiet dread under it. Julie is seventeen, the one we follow up the cliff. Which of those is closest to Julie?'),
  Uq('Julie is seventeen, thin, dark hair in a wet ponytail, yellow raincoat over a grey hoodie.'),
  A('Julie’s look is noted. **Aunt Mary** is next. Which of those is closest to Aunt Mary?'),
  Uq("Aunt Mary is in her sixties, grey bun, reading glasses on a cord, a heavy fisherman's sweater."),
  A('Aunt Mary’s look is noted with the others. The dog is with her on the rocks. Which of those is closest?'),
  Uq("Your call - suggest one and I'll confirm."),
  A('I’d go with an old black collie, grey muzzle, damp from the fog, lead slack in Mary’s hand.\n\nShall we go with an old black collie?'),
  Uq('Yes, go ahead.'),
  A('The dog’s look did not get saved. I’ll try that again when the story is ready.\n\n**The cliff path** is the first place we see.\n\nShall I sketch the main place of the story first?'),
  Uq('Peeling white paint, salt-stained windows, fog pressing in, one warm lamp inside.'),
  A('Got it.\n\nShall I sketch the opening moment next?'),
  Uq('Grainy 90s film, cold blue, a quiet mystery with dread underneath.'),
  A('Got it.\n\nShall I sketch the first key moment next?'),
];
const UPTO_CAST = () => [
  ...UPTO_OPENING(),
  A(B10_NOTICE_TEXT),
  Uq("Your call - suggest one and I'll confirm."),
  A('The collie and the house still need to be kept with the other look notes. I’ll put those down, then suggest the next scene.\n\nGot it.\n\nShall we pin down how each main character looks next?'),
  Uq('Yes, go ahead.'),
];
const UPTO_B16 = () => [
  ...UPTO_CAST(),
  A('The third step is done. \n\nWhat are we making: a comic, a storyboard or a video?'),
  Uq('A storyboard first.'),
  A('Got it.\n\nShall we picture the main places next?'),
  Uq('Yes, go ahead.'),
];
const UPTO_COMPLETE = () => [
  ...UPTO_B16(),
  A('Got it.\n\nWhat are we making: a comic, a storyboard or a video?'),
  Uq('I already said: A storyboard first.'),
  A('A storyboard it is. Got it.\n\nShall we start the storyboard with the opening scene?'),
];

test('B2: a notice does not repeat the open look question (feel-worded question)', async () => {
  const stored = await scenario({
    history: [A('Your story is being made now. Which of those is closest to the feel you want?')],
    notice: { step: 'started', key: 'n58b2:started' },
    model: [{ text: 'Your story is being made now. Shall I sketch a few looks from the world of the story, so you can pick one?' }],
  });
  assert.doesNotMatch(lastQ(stored), /which look should/i, stored);
});

test('B11b: "Your call" to the scene question gets a concrete proposal', async () => {
  const stored = await scenario({
    history: [...UPTO_OPENING(), A(B10_NOTICE_TEXT)], held: HELD(), text: "Your call - suggest one and I'll confirm.",
    model: [{ text: 'The collie and the house still need to be kept with the other look notes. I’ll put those down, then suggest the next scene.\n\nGot it.\n\nShall we pin down how each main character looks next?' }],
  });
  assert.ok(!stored.includes(CAST_FORWARD), stored);
  assert.match(stored, PROPOSAL, stored);
  assert.match(stored, /I'd go with the opening scene\. Shall we go with the opening scene\?$/, stored);
});

test('B14: no making question while Complete is not seen (model-written question, verifying notice)', async () => {
  const stored = await scenario({
    history: UPTO_CAST(), held: HELD(), notice: { step: 'verifying', key: 'n58b14:verifying' },
    model: [{ text: 'The third step is done. \n\nWhat are we making: a comic, a storyboard or a video?' }],
  });
  assert.ok(!stored.includes(MAKING_QUESTION) && !/what are we making/i.test(stored), stored);
});

test('B16a: the fragment "The storyboard choice is." is dropped from the stored reply', async () => {
  const stored = await scenario({
    history: UPTO_B16(), held: HELD(), text: 'Yes, go ahead.',
    model: [{ text: 'The storyboard choice is.\n\n\n\nWhat are we making: a comic, a storyboard or a video?' }],
  });
  assert.doesNotMatch(stored, /choice is\.?(\s|$)/i, stored);
  assert.doesNotMatch(stored, /what are we making/i, stored);
});

test('B20b: the change gate is not re-asked after the person answered it ("Your call")', async () => {
  const stored = await scenario({
    history: [...UPTO_COMPLETE(), A('Your story is complete. Anything you want to change before we go on?'), Uq("Your call - suggest one and I'll confirm."),
      A('The story can stand as written. I’ll check what’s already locked in, then ask you to confirm that.\n\nGot it.\n\nShall we start the storyboard with the opening scene?'),
      Uq('Yes, go ahead.')],
    held: HELD(), text: 'Yes, go ahead.',
    model: [{ text: 'The storyboard is not saved yet. Julie is ready as she stands. Aunt Mary still needs a look before the frames can start.\n\nAnything you want to change before we go on?' }],
  });
  assert.notEqual(lastQ(stored), CHANGE_QUESTION, stored);
  assert.doesNotMatch(stored, /aunt mary still needs/i, stored);
});

test('STALL-B19: "Your call" to the change question gets a concrete proposal', async () => {
  const stored = await scenario({
    history: [...UPTO_COMPLETE(), A('Your story is complete. Anything you want to change before we go on?')],
    held: HELD(), text: "Your call - suggest one and I'll confirm.",
    model: [{ text: 'The story can stand as written. I’ll check what’s already locked in, then ask you to confirm that.\n\nGot it.\n\nShall we start the storyboard with the opening scene?' }],
  });
  assert.match(stored, PROPOSAL, stored);
  assert.match(stored, /Shall we go with keeping the story as it is\?$/, stored);
});

test('O3: a new cast member named later in a description (no look given) keeps its look question', async () => {
  const entries = [...UPTO_OPENING(), Uq('Tom should be the one who finds her on the cliff road, he is the postman in town.')];
  const held = [...HELD(), note('held_3', 'Tom', { role: 'postman' })];
  assert.equal(isAnsweredQuestion('Shall I sketch how Tom looks?', entries, held), false);
  assert.equal(fallbackQuestion({ finished: true, making: 'storyboard', complete: true, held, entries }), 'Shall I sketch how Tom looks?');
});

test('O3b: a new cast member named with nothing said about him: the look question is asked', async () => {
  const entries = [...UPTO_OPENING(), Uq('Tom?')];
  const held = [...HELD(), note('held_3', 'Tom', { role: 'postman' })];
  assert.equal(fallbackQuestion({ finished: true, making: 'storyboard', complete: true, held, entries }), 'Shall I sketch how Tom looks?');
});

test('O4: a question that names the form does not answer the form; the making question is still asked after Complete', async () => {
  const entries = [...UPTO_OPENING(), Uq('could it be a comic?')];
  assert.equal(answeredTopics(entries, HELD()).form, false);
  const stored = await scenario({ history: entries, held: HELD(), notice: { step: 'complete', key: 'n58o4:complete' }, model: [{ text: 'Your story is complete.' }] });
  assert.match(stored, /what are we making/i, stored);
});

test('O5: a yes to "the main places" starts the step; the place question is asked, not treated as answered', async () => {
  const entries = [
    A('Your story is being made now. Which of those is closest to the feel you want?'), Uq('Grainy 90s film, cold blue, a quiet mystery with dread underneath.'),
    A('Julie’s look is noted. Shall we picture the main places next?'), Uq('Yes, go ahead.'),
  ];
  const held = [note('held_1', 'Julie', { role: 'lead', age: '17', look: JULIE_LOOK })];
  assert.equal(isAnsweredQuestion(PLACE_QUESTION, entries, held), false);
  assert.equal(fallbackQuestion({ finished: true, making: 'storyboard', complete: true, held, entries, after: 'world' }), PLACE_QUESTION);
  const stored = await scenario({ history: entries, held, text: 'Yes, go ahead.', model: [{ text: 'The places are next.\n\nShall I sketch the main place of the story first?' }] });
  assert.match(stored, /Shall I sketch the main place of the story first\?$/, stored);
});
