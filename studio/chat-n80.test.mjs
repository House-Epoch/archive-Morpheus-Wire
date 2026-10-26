// N80 (loop 39, nd-39 texts): (1) a yes to a production step marks it done, and the next question is the next step, never the start question again,
// and "has not started" is not said after that yes (Part A turn 10); (2) the making question is asked only after Complete (I6, Part B turns 4 and 7);
// (3) "<X>, noted." with no landed save says "<X> is not saved yet" (Part B turn 8); (4) script facts: a "still needs" sentence about a scripted age
// is dropped and a proposed age is the script's age (Part B turns 13 and 14); (5) an answered cast-looks forward question is not asked again (Part B turn 14).
import test from 'node:test';
import assert from 'node:assert/strict';
import { PLACE_QUESTION, brokenInvariant, heldAgeFix, localBareNoted, nextOpenQuestion, productionSteps, runChatTurn } from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_n80';
const U = 'u80';
const person = { id: U, email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
const at = () => new Date().toISOString();
const A = content => ({ role: 'assistant', content, at: at() });
const Uq = content => ({ role: 'user', content, at: at() });
const START_Q = 'Shall we start the first frame with the lighthouse?';
const CAST = 'Shall we pin down how each main character looks next?';
const SCRIPT = "The Lighthouse Keeper's Niece.\n\nEXT. CLIFF ROAD - DAWN\n\nJulie, seventeen, cycles up the cliff road with a bag of bread for her Aunt Mary.";
const lighthouse = { id: 'held_80', name: 'the lighthouse', fields: { look: 'peeling white paint, salt-stained windows, fog pressing in, one warm lamp inside' } };

// A reply turn: the person's text after the stored history, the model's text as given. Returns the stored assistant text of the turn.
async function turn({ history = [], held = [], script = '', text, reply, build = null }) {
  const store = createMemoryStore();
  await store.writeHeld(U, P, held);
  if (script) await store.putSource(U, P, { name: 'script.txt', text: script });
  await store.setProject(U, P, { making: 'storyboard' });
  if (history.length) await store.appendChat(U, P, history);
  await runChatTurn({
    person, project: P, text, store,
    ctx: {
      person, project: P, store,
      sa: async () => ok({ projects: [{ project_id: P, name: 'Lighthouse Keeper' }], time_points: 4, living_stage_complete: true }),
      activeBuild: async () => build, morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_80', project_id: P, status: 'awaiting_approval' }),
      pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
    },
    callModel: async () => ({ text: reply, calls: [], usage: {} }),
    model: 'm', questionGuard: true, retryWaits: [0, 0], toolWaitMs: 200, record: async () => undefined,
  });
  const stored = await store.readChat(U, P);
  return stored.filter(e => e.role === 'assistant' && !e.notice && String(e.content ?? '').trim()).at(-1)?.content ?? '';
}

test('N80 ruling 1 (nd-39 Part A turn 10): the yes to "start the first frame" marks that step done; the start question is not asked again', () => {
  const entries = [A(START_Q), Uq('Yes, go ahead.')];
  const steps = productionSteps({ making: 'storyboard', held: [lighthouse], entries, script: '' });
  assert.equal(steps.length, 1);
  assert.notEqual(steps[0].question, START_Q);
  // N88 (ruling 1, A10): the done lighthouse is never offered again; the open question about the moment is the next step.
  assert.equal(steps[0].question, 'What should the light be like in the lighthouse?');
  const q = nextOpenQuestion(entries, [lighthouse], { making: 'storyboard', script: '' });
  assert.notEqual(q, START_Q);
  assert.notEqual(q, 'Shall we picture the next frame with the lighthouse?');
});

test('N80 ruling 1 (nd-39 Part A turn 10): the reply after the yes does not say "has not started" and does not re-ask the start question', async () => {
  const reply = "I'll note it.\n\nJulie's look is not saved yet. The storyboard has not started.\n\nShall we start the first frame with the lighthouse?";
  const stored = await turn({ held: [lighthouse], history: [A(START_Q), Uq('Yes, go ahead.')], text: 'Yes, go ahead.', reply });
  assert.doesNotMatch(stored, /has not started/i, stored);
  assert.doesNotMatch(stored, /Shall we start the first frame with the lighthouse\?/, stored);
  assert.match(stored, /\?\s*$/, stored);
});

test('N80 ruling 2 (nd-39 Part B turns 4 and 7): the making question is not asked before Complete; I6 breaks it and Complete lifts it', () => {
  const making = 'What are we making: a comic, a storyboard or a video?';
  assert.equal(brokenInvariant(making, { history: [], complete: false, building: true }), 6);
  assert.equal(brokenInvariant(making, { history: [], complete: true, building: true }), 0);
  assert.equal(brokenInvariant(`The third step is done. ${making}`, { history: [], notice: true, complete: false, building: true }), 6);
  // No build under way (no Complete is ever due): the making question is not held back (as before N80).
  assert.equal(brokenInvariant(making, { history: [], complete: false, building: false }), 0);
  const q = nextOpenQuestion([A('Got it.')], [lighthouse], { making: null, script: '', complete: false, building: true });
  assert.ok(q, 'a candidate passes');
  assert.doesNotMatch(q, /what are we making/i);
});

test('N80 ruling 2 (nd-39 Part B turn 4): the stored reply during the build asks the earliest gap, not the making question', async () => {
  const reply = "That picture of the lighthouse, with the peeling white paint, salt-stained windows, fog, and one warm lamp, is not saved yet.\n\nWhat are we making: a comic, a storyboard or a video?";
  // The build is running (Verifying, no Complete yet): the making question waits.
  const build = { run_id: 'pg_80', project: P, status: 'running' };
  const stored = await turn({ held: [], build, history: [A('Read your story.'), Uq('Peeling white paint, salt-stained windows, fog pressing in, one warm lamp inside.')], text: 'Peeling white paint, salt-stained windows, fog pressing in, one warm lamp inside.', reply });
  assert.doesNotMatch(stored, /what are we making/i, stored);
});

test('N80 ruling 3 (nd-39 Part B turn 8): "A storyboard first, noted." with only a cover hold is "not saved yet"; a landed save keeps it', () => {
  assert.equal(localBareNoted('A storyboard first, noted.\n\nWhich of those should the pictures have?'), 'A storyboard first is not saved yet.\n\nWhich of those should the pictures have?');
  assert.equal(localBareNoted('A storyboard first, noted.', { saved: true }), 'A storyboard first, noted.');
  assert.equal(localBareNoted('The lighthouse look is noted for your story, not saved yet.'), 'The lighthouse look is noted for your story, not saved yet.');
});

test('N80 ruling 4 (nd-39 Part B turn 13): "still need ages" about a scripted character is dropped', async () => {
  const reply = "I'll pull the cast and the picture steps first.\n\nAunt Mary, Julie, and Rosa still need ages, outfits, and any marks before we can picture them.\n\nAnything you want to change before we go on?";
  const stored = await turn({ held: [], script: SCRIPT, history: [A('Who should we picture first?'), Uq('Your call - suggest one and I\'ll confirm.')], text: 'Yes, go ahead.', reply });
  assert.doesNotMatch(stored, /Julie, and Rosa still need/, stored);
  assert.doesNotMatch(stored, /Julie[^.]*\bstill need/, stored);
});

test('N80 ruling 4 (nd-39 Part B turn 14): a proposed age for a scripted character is the script age ("Julie, seventeen")', () => {
  const sentence = "I'd put **Julie** in her late twenties: windblown dark hair, a worn navy coat, and no marks.";
  assert.equal(heldAgeFix(sentence, [], SCRIPT), "I'd put **Julie** at seventeen: windblown dark hair, a worn navy coat, and no marks.");
  // A held age does not override the script's age for a name the script states.
  const held = [{ id: 'h_j', name: 'Julie', fields: { age: 'late twenties' } }];
  assert.equal(heldAgeFix(sentence, held, SCRIPT), "I'd put **Julie** at seventeen: windblown dark hair, a worn navy coat, and no marks.");
});

test('N80 ruling 5 (nd-39 Part B turn 14): an answered cast-looks forward question is not asked again', () => {
  const history = [A(CAST), Uq('Yes, go ahead.'), A("I'll pull the cast first. Aunt Mary still needs an age?")];
  assert.equal(brokenInvariant(`Got it.\n\n${CAST}`, { history }), 2);
  // Not answered yet: the same question is allowed by this rule (the repeat rules still apply).
  assert.notEqual(brokenInvariant(`Got it.\n\n${CAST}`, { history: [A(CAST)] }), 2);
});

test('N80 ruling 4 (nd-39 Part B turn 14): the age option bullets under a scripted character are the script age', () => {
  const reply = "I'd put **Julie** in her late twenties: windblown dark hair, a worn navy coat, and no marks.\n\n- yes, late twenties\n- mid-thirties instead I'd go with the lighthouse.\n\nShall we pin down how each main character looks next?";
  const fixed = heldAgeFix(reply, [], SCRIPT);
  assert.doesNotMatch(fixed, /late twenties|mid-thirties/, fixed);
  assert.match(fixed, /^- yes, seventeen$/m, fixed);
});

test('N80 I4 (live36 L36-B): "the opening at lighthouse" is the lighthouse option the person already accepted', () => {
  const history = [A('Shall we go with the lighthouse?'), Uq('Yes, go ahead.')];
  assert.equal(brokenInvariant("Got it. I'd go with the opening at lighthouse. Shall we go with the opening at lighthouse?", { history, held: [], making: null }), 4);
});
