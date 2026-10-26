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
// N88 (ruling 1): "Which moment should we picture next?" is the open step question once every scene is done.
const CONCRETE_Q = /(^|\n|\.\s)(Shall we |Which moment comes next, |Which moment should we picture next|What should the light be like in |What is [^\n]* doing in |Which (frame|page|shot) should we )[^\n]*\?["'”’*_)\s]*$/;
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

// 2a. Item 2 (A8): a yes to the cover plan answers the cover; "Is Evan alone on the cover?" is then replaced by the next gap.
test('N64 item 2 (A8): the cover question is not asked again once the cover plan was approved', async () => {
  const history = [
    Uq('Hi, where are we?'), A('Which of those should the story look like?'), Uq('Grainy 90s film, cold blue, a quiet mystery with dread underneath.'),
    A('**Evan**\'s age is saved. The cover plan and who else is on it are not saved yet.\n\nI\'d put **Evan** alone on the cover.\n\nI\'d go with the cover plan. Shall we go with the cover plan?'),
    Uq('Yes, go ahead.'),
  ];
  const held = [JULIE()];
  const { bubble } = await turn({ history, held, script: SCRIPT, making: 'storyboard', text: 'Yes, go ahead.',
    reply: 'The cover plan and who else is on it are not saved yet.\n\nIs **Evan** alone on the cover?' });
  assert.ok(!/Is \*\*Evan\*\* alone on the cover\?/.test(bubble), bubble);
  assert.ok(endsWithQuestion(bubble), bubble);
  assert.ok(oneQuestion(bubble), bubble);
});

// 2b. Item 2 (A5): an approved age ("Shall we go with thirty-something?" + yes) answers that character; the cover question about him is replaced.
test('N64 item 2 (A5): an approved age answers the character, so "Is that the Evan we put on the cover?" is not asked', async () => {
  const history = [
    Uq('Hi, where are we?'),
    A('Evan’s age is not saved yet.\n\nI’d put **Evan** in his mid-twenties, old enough to carry a quiet secret.\n\nI\'d go with thirty-something. Shall we go with thirty-something?'),
    Uq('Yes, go ahead.'),
  ];
  const held = [JULIE()];
  const topics = answeredTopics(history.map(e => ({ ...e, content: e.content })), held);
  assert.ok(topics.ageNames.includes('Evan'), JSON.stringify(topics.ageNames));
  assert.equal(isAnsweredQuestion('Is that the Evan we put on the cover?', history, held), true);
  const { bubble } = await turn({ history, held, script: SCRIPT, making: 'storyboard', text: 'Yes, go ahead.',
    reply: 'Evan being thirty-something is not saved yet, and neither is the cover plan.\n\nI\'d still put him in his thirties, quiet and carrying something he won\'t say out loud.\n\nIs that the Evan we put on the cover?' });
  assert.ok(!/Is that the Evan we put on the cover\?/.test(bubble), bubble);
  assert.ok(endsWithQuestion(bubble), bubble);
});

// 3. Item 3 (B11, B16): "is only noted" and "I'll save those, then ..." are save claims; dropped when no write landed; "not saved yet" stays.
test('N64 item 3 (B11): "Julie at seventeen ... is only noted." with no write this turn is not said', async () => {
  const B11 = 'Julie at seventeen, cycling the cliff road at dawn toward the warm lamp, is only noted.';
  assert.equal(dropSoftSaves(B11, { wrote: false }).includes('only noted'), false);
  const { bubble } = await turn({ held: [JULIE()], script: SCRIPT, making: 'storyboard', text: 'Julie is seventeen, cycling the cliff road at dawn.',
    reply: `${B11}\n\nWhat should the opening moment feel like?` });
  assert.ok(!/only noted/i.test(bubble), bubble);
  assert.ok(endsWithQuestion(bubble), bubble);
});
test('N64 item 3 (B16): "I\'ll save those, then suggest ..." with no write is dropped; "not saved yet" stays', () => {
  const B16 = 'The style and the lighthouse are already chosen. I\'ll save those, then suggest the next piece for you to confirm.';
  const out = dropSoftSaves(B16, { wrote: false });
  assert.equal(/I'll save those/.test(out), false, out);
  assert.equal(dropSoftSaves('The lighthouse is not saved yet.', { wrote: false }), 'The lighthouse is not saved yet.');
  assert.equal(dropSoftSaves(B16, { wrote: true }).includes("I'll save those"), true);
});

// 4. Item 4 (B13): the storyboard reply of nd-27 B13 ends with its question (the one-question rule moves it last, and the end-of-turn rule adds one).
test('N64 item 4 (B13): "A storyboard it is. ..." without a question ends with the next concrete question', async () => {
  const { bubble } = await turn({ history: ANSWERED(), held: [JULIE(), LIGHTHOUSE()], script: SCRIPT, making: 'storyboard', text: 'A storyboard first.',
    reply: 'A storyboard it is. The storyboard choice is saved. The cover details are not saved yet.' });
  assert.ok(endsWithQuestion(bubble), bubble);
  assert.ok(!/What would you like to change or add next/.test(bubble), bubble);
  assert.ok(oneQuestion(bubble), bubble);
});

// 5. Item 5 (CN63 B13): "I'd start with Julie: late twenties" is Julie's held age (seventeen); the script's age when none is held.
test('N64 item 5 (CN63 B13): a proposed age for held Julie is her held age, seventeen', async () => {
  const cn63 = 'I\'d start with **Julie**: late twenties, a faded navy coat, hair damp from the fog, no marks.\n\nWho should we picture first?';
  assert.equal(heldAgeFix(cn63, [JULIE()], SCRIPT).includes('late twenties'), false);
  assert.ok(heldAgeFix(cn63, [JULIE()], SCRIPT).includes('seventeen, a faded navy coat'), heldAgeFix(cn63, [JULIE()], SCRIPT));
  // No held note: the script's age (Julie, seventeen) wins over the proposal.
  assert.ok(heldAgeFix(cn63, [], SCRIPT).includes('seventeen, a faded navy coat'), heldAgeFix(cn63, [], SCRIPT));
  assert.equal(ageWord('17'), 'seventeen');
  assert.equal(ageWord('35'), 'thirty-five');
  const { bubble } = await turn({ held: [JULIE()], script: SCRIPT, making: 'storyboard', text: 'Your call - suggest one and I\'ll confirm.', reply: cn63 });
  assert.ok(!/late twenties/i.test(bubble), bubble);
  assert.ok(/seventeen/i.test(bubble), bubble);
  assert.ok(endsWithQuestion(bubble), bubble);
});

// 6. Item 6 (CN63 B20, nd-27 B14): after "Your call", the change gate is never the reply; the concrete step is asked.
test('N64 item 6 (CN63 B20): after "Your call" the change gate is not re-asked; the concrete step is', async () => {
  const history = [...ANSWERED(), A('Your story is complete. Anything you want to change before we go on?'), Uq('Your call - suggest one and I\'ll confirm.')];
  const { bubble } = await turn({ history, held: [JULIE(), LIGHTHOUSE()], script: SCRIPT, making: 'storyboard', text: 'Your call - suggest one and I\'ll confirm.',
    reply: 'The storyboard is not saved yet. Julie is ready as she stands. Aunt Mary still needs a look before the frames can start.\n\nWhat would you like to change or add next?' });
  assert.ok(!GENERIC.test(bubble), bubble);
  assert.ok(!/Aunt Mary still needs/i.test(bubble), bubble);
  assert.ok(endsWithQuestion(bubble), bubble);
});
test('N64 item 6 (nd-27 B14): "Got it. What would you like to change or add next?" after "Your call" is not the reply', async () => {
  const history = [...ANSWERED(), A('Which place should we picture first?'), Uq('Your call - suggest one and I\'ll confirm.')];
  const { bubble } = await turn({ history, held: [JULIE(), LIGHTHOUSE()], script: SCRIPT, making: 'storyboard', text: 'Your call - suggest one and I\'ll confirm.',
    reply: 'Got it. What would you like to change or add next?' });
  assert.ok(!GENERIC.test(bubble), bubble);
  assert.ok(endsWithQuestion(bubble), bubble);
});

// 7. A 12-turn scripted chat where every gap is answered: no stored reply is NEXT_QUESTION or a generic gate, and every reply ends with a concrete question.
test('N64 twelve turns, every gap answered: no NEXT_QUESTION or generic gate is stored; every reply ends with a concrete question', async () => {
  const store = createMemoryStore();
  await store.writeHeld(U, P, [JULIE(), LIGHTHOUSE()]);
  await store.putSource(U, P, { name: 'script.txt', text: SCRIPT });
  await store.setProject(U, P, { making: 'storyboard' });
  // The storyboard step was already accepted (a yes to its forward question earlier): from here every gap is answered and the concrete steps lead.
  await store.appendChat(U, P, [...ANSWERED(), Uq('Yes, go ahead.')].map((e, i, all) => (i === all.length - 1 ? { ...e, accepted: 'storyboard' } : e)));
  const script = [
    ['Yes, go ahead.', 'Got it.'],
    ['Your call - suggest one and I\'ll confirm.', 'Got it. What would you like to change or add next?'],
    ['Yes, go ahead.', 'The storyboard is saved.\n\nAnything you want to change before we go on?'],
    ['Yes, go ahead.', 'Got it.'],
    ['Your call - suggest one and I\'ll confirm.', 'I\'d go with the lighthouse. What would you like to change or add next?'],
    ['Yes, go ahead.', 'The lighthouse is in the story. I\'ll save those, then suggest the next piece.'],
    ['Which moment should we picture first?', 'Julie is at seventeen, cycling the cliff road at dawn, is only noted.'],
    ['Yes, go ahead.', 'Got it.'],
    ['Your call - suggest one and I\'ll confirm.', 'Anything you want to change before we go on?'],
    ['Yes, go ahead.', 'Got it.'],
    ['Yes, go ahead.', 'Julie, late twenties, cycling the cliff road at dawn.'],
    ['Your call - suggest one and I\'ll confirm.', 'Got it. What would you like to change or add next?'],
  ];
  const replies = [];
  for (const [text, reply] of script) {
    const { bubble } = await turn({ store, held: [], script: '', text, reply });
    replies.push(bubble);
  }
  const stored = (await store.readChat(U, P)).filter(e => e.role === 'assistant' && !e.notice).map(e => e.content);
  assert.equal(replies.length, 12);
  for (const s of stored) {
    assert.notEqual(s.trim(), NEXT_QUESTION, s);
    assert.ok(!GENERIC.test(s), s);
    assert.ok(!s.includes(CHANGE_QUESTION), s);
  }
  for (const r of replies) {
    assert.ok(endsWithQuestion(r), r);
    assert.ok(CONCRETE_Q.test(r), r);
  }
});
