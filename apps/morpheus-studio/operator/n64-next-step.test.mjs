// N64: when every gap is answered, the chat proposes the next concrete step; the cover is a topic; no "only noted" or future-save promise
// without a write; the turn ends with its question; a proposed age is the held age; a deferral is never answered with the change gate.
// Texts are the exact nd-27 replies (A5, A8, B11, B13, B14, B16) and the CN63 probe texts (B13, B20).
import test from 'node:test';
import assert from 'node:assert/strict';
import { NEXT_QUESTION, CHANGE_QUESTION, MAKING_QUESTION, dropSoftSaves, fallbackQuestion, heldAgeFix, ageWord, answeredTopics, isAnsweredQuestion, stepQuestions, runChatTurn, transcript, oneQuestion } from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_n64_next';
const U = 'u64';
const person = { id: U, email: 'x@example.invalid' };
const at = () => new Date().toISOString();
const A = content => ({ role: 'assistant', content, at: at() });
const Uq = content => ({ role: 'user', content, at: at() });
const note = (id, name, fields) => ({ id, name, fields, text: '', at: at() });
const JULIE = () => note('held_1', 'Julie', { role: 'lead', age: '17', look: 'thin, dark hair in a wet ponytail, yellow raincoat over a grey hoodie' });
const LIGHTHOUSE = () => note('held_2', 'Lighthouse', { interior_exterior: 'exterior', lighting: 'fog, one warm lamp' });
const SCRIPT = 'EXT. CLIFF ROAD - DAWN\n\nJulie, seventeen, cycles up the cliff road with a bag of bread.\n\nINT. LIGHTHOUSE - NIGHT\n\nThe lamp burns.';
const ok = data => ({ structuredContent: data, content: [] });
// Words that mark a generic gate or the change question: none of them may be stored as a reply's question.
const GENERIC = /\bwhat would you like to change or add next\b|\banything else\b|\bwhat next\b|\bchange or add\b|\bAnything you want to change before we go on\b/i;
const CONCRETE_Q = /(^|\n|\.\s)(Shall we |Which moment comes next, |Which (frame|page|shot) should we )[^\n]*\?["'”’*_)\s]*$/;
const endsWithQuestion = text => /\?["'”’*_)\s]*$/.test(String(text).trim());

/** One person turn on a store seeded with the history, held notes, the script and (optionally) the form. Returns the turn's visible reply and the store. */
async function turn({ store = createMemoryStore(), history = [], held = [], script = '', making = null, text, reply }) {
  if (history.length) await store.appendChat(U, P, history);
  if (held.length) await store.writeHeld(U, P, held);
  if (script) await store.putSource(U, P, { name: 'script.txt', text: script });
  if (making) await store.setProject(U, P, { making });
  const ctx = {
    person, project: P, store,
    sa: async () => ok({ projects: [{ project_id: P, name: 'Julie Opening' }], time_points: 4, living_stage_complete: true }),
    activeBuild: async () => null, morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_1', project_id: P, status: 'awaiting_approval' }),
    pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
  };
  const queue = [{ text: reply }];
  const callModel = ({ onText }) => {
    const item = queue.length ? queue.shift() : { text: '' };
    if (item.text) onText?.(item.text);
    return Promise.resolve({ text: item.text ?? '', calls: [], usage: {} });
  };
  await runChatTurn({
    person, project: P, text, notice: null, store, ctx, model: 'm', questionGuard: true,
    retryWaits: [0, 0], toolWaitMs: 200, toolBudgetMs: 18000, clock: () => Date.now(),
    log: () => undefined, record: async () => undefined, callModel,
  });
  const all = await store.readChat(U, P);
  const idx = all.map(e => (e.role === 'user' ? e : null)).map((e, i) => (e ? i : -1)).filter(i => i >= 0).at(-1);
  const bubble = transcript(all.slice(idx)).filter(e => e.role === 'assistant').map(e => e.content).join('\n\n');
  return { bubble, store };
}

// The settled history of a finished storyboard whose gaps are all answered: the form, the look, the cast age, the cover and the places.
const ANSWERED = () => [
  Uq('Hi, where are we?'), A('Which of those are we making?'), Uq('A storyboard first.'),
  A('Which of those should the story look like?'), Uq('Grainy 90s film, cold blue, a quiet mystery with dread underneath.'),
  A('I\'d go with the cover plan. Shall we go with the cover plan?'), Uq('Yes, go ahead.'),
  A('Shall we picture the main places next?'), Uq('Yes, go ahead.'),
];

// 1. NEXT_QUESTION is never a reply's question; the question of a finished form is the next concrete step.
test('N64 item 1: the next question for a set form is a concrete step, never NEXT_QUESTION', () => {
  const held = [LIGHTHOUSE(), JULIE()];
  const steps = stepQuestions({ making: 'storyboard', held, script: SCRIPT });
  // N65 (item 1): the scenes come in script order (the script's first scene heading leads), so Cliff Road is the first step.
  assert.equal(steps[0], 'Shall we start the first frame with Cliff Road?');
  // N65: the last scene is picked by its picture question; the first is the start question.
  assert.ok(steps.includes('Shall we picture the next frame with Lighthouse?'), steps.join(' | '));
  assert.deepEqual(stepQuestions({ making: 'comic', held, script: SCRIPT }).slice(0, 1), ['Shall we lay out the first page with Cliff Road?']);
  assert.deepEqual(stepQuestions({ making: 'video', held, script: SCRIPT }).slice(0, 1), ['Shall we start the first shot with Cliff Road?']);
  assert.deepEqual(stepQuestions({ making: null, held, script: SCRIPT }), [MAKING_QUESTION], 'no form yet: the making question');
  for (const making of ['storyboard', 'comic', 'video']) {
    const q = fallbackQuestion({ finished: true, making, held, entries: ANSWERED(), script: SCRIPT, complete: true });
    assert.notEqual(q, NEXT_QUESTION);
    assert.ok(!GENERIC.test(q), q);
    assert.ok(endsWithQuestion(q), q);
  }
});

test('N64 item 3 (B16): "I\'ll save those, then suggest ..." with no write is dropped; "not saved yet" stays', () => {
  const B16 = 'The style and the lighthouse are already chosen. I\'ll save those, then suggest the next piece for you to confirm.';
  const out = dropSoftSaves(B16, { wrote: false });
  assert.equal(/I'll save those/.test(out), false, out);
  assert.equal(dropSoftSaves('The lighthouse is not saved yet.', { wrote: false }), 'The lighthouse is not saved yet.');
  assert.equal(dropSoftSaves(B16, { wrote: true }).includes("I'll save those"), true);
});

