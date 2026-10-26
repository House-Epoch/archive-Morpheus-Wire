// N63: a deferral's option answers the open topic (age, look, place, form, or the first option listed), never a greeting, filler word or
// a word of the person's opener; generic change gates are replaced by the next named gap; more save phrasings are dropped unless a write
// landed; tech words are dropped; the turn ends with its question; curly single quotes ‘…’ and ’…’ are dialogue for the question checks.
// Texts are the exact nd-26 replies (A4, A8, A10, B5, B7, B9, B12, B15) and the CN62 T20f case.
import test from 'node:test';
import assert from 'node:assert/strict';
import { oneQuestion, lastQuestionOnly, deferralOption, dropSoftSaves, runChatTurn, transcript } from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_n63_options';
const U = 'u63';
const person = { id: U, email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
const at = () => new Date().toISOString();
const A = content => ({ role: 'assistant', content, at: at() });
const Uq = content => ({ role: 'user', content, at: at() });
const note = (id, name, fields) => ({ id, name, fields, text: '', at: at() });
const FEEL_Q = 'Your story is being made now. Which of those is closest to the feel you want?';
const FEEL_ANS = 'Grainy 90s film, cold blue, a quiet mystery with dread underneath.';
const JULIE = () => note('held_1', 'Julie', { role: 'lead', age: '17', look: 'thin, dark hair in a wet ponytail, yellow raincoat over a grey hoodie' });
const OPENER = 'Hi, where are we?';

// One person turn on a store seeded with the history and held notes; returns the bubble of the turn (what the page shows for it).
async function turn({ history = [], held = [], text, reply, script = '' }) {
  const store = createMemoryStore();
  if (history.length) await store.appendChat(U, P, history);
  if (held.length) await store.writeHeld(U, P, held);
  if (script) await store.putSource(U, P, { name: "script.txt", text: script });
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
  const last = transcript(all.slice(idx)).at(-1);
  return last?.role === 'assistant' ? last.content : '';
}
const endsWithQuestion = text => /\?["'”’*_)\s]*$/.test(String(text).trim());

test('N63 A4: "How old is Evan?" is answered with an age, not the name Evan', async () => {
  const reply = 'The cover details from just now are not saved yet either.\n\nI\'d put him at 38: old enough to carry a quiet mystery, still young enough that the dread feels close.\n\nI\'d go with Evan. Shall we go with Evan?';
  const bubble = await turn({ history: [Uq(OPENER), A('How old is **Evan**?')], text: 'Your call - suggest one and I\'ll confirm.', reply });
  assert.ok(!/Evan\?/.test(bubble), bubble);
  assert.ok(/Shall we go with 38\?/.test(bubble), bubble);
  assert.ok(oneQuestion(bubble) && endsWithQuestion(bubble), bubble);
});

test('N63 A8: a sentence with "the save goes through" is dropped and the question stays', async () => {
  const reply = 'The place description did not land, and the cover details are still not saved.\n\nPeeling white paint, salt-stained windows, fog pressing in, one warm lamp inside. I\'ll treat that as the house we picture first once the save goes through.\n\nShall we start the storyboard with the opening scene?';
  const bubble = await turn({ history: [A('What are we making: a comic, a storyboard or a video?'), Uq('A storyboard first.'), A('Shall I sketch the main place of the story first?')], text: 'Peeling white paint, salt-stained windows, fog pressing in, one warm lamp inside.', reply });
  assert.ok(!/save goes through/i.test(bubble), bubble);
  assert.ok(endsWithQuestion(bubble), bubble);
  assert.ok(oneQuestion(bubble), bubble);
});

test('N63 A10: "I\'d go with Hi" is not an option (a greeting from the opener); the option answers the frame shape', async () => {
  const reply = 'The house look, the cover details, and the storyboard start all timed out.\n\nFor the frames, I would use **16:9** wide. It fits a grainy 90s film look better than a tall or square frame.\n\nI\'d go with Hi. Shall we go with Hi?';
  const bubble = await turn({ history: [Uq(OPENER), A('Which shape should the frames be?')], text: 'Your call - suggest one and I\'ll confirm.', reply });
  assert.ok(!/timed out/i.test(bubble), bubble);
  assert.ok(!/\bHi\b/.test(bubble), bubble);
  assert.ok(/Shall we go with 16:9\?/.test(bubble), bubble);
  assert.ok(oneQuestion(bubble) && endsWithQuestion(bubble), bubble);
});

test('N63 B5: "stays with the story" is a save claim; with no write in the turn it is dropped', async () => {
  const reply = 'That cold, grainy look stays with the story. **Julie** is seventeen and cycling up the cliff with bread, but her face and clothes are still open.\n\n- Dark hair, a too-big coat, scuffed shoes\n- Fair and windburned, a red knit hat, a school bag\n- Something else you picture\n\nHow does **Julie** look on that road?';
  const bubble = await turn({ history: [A('Shall I sketch a few looks from the world of the story, so you can pick one?'), Uq('Grainy 90s film, cold blue, a quiet mystery with dread underneath.')], text: 'Grainy 90s film, cold blue, a quiet mystery with dread underneath.', reply });
  assert.ok(!/stays with the story/i.test(bubble), bubble);
  assert.ok(endsWithQuestion(bubble) && oneQuestion(bubble), bubble);
});

test('N63 B7: a reply whose question sits mid-message ends with its question', async () => {
  const reply = 'Shall I sketch the lead character first?\n\n**Julie** still needs a face, an age, clothes, and any marks. The script already puts her at seventeen, so we can start with her face.';
  const bubble = await turn({ history: [A(FEEL_Q), Uq(FEEL_ANS), A('Got it.\n\nShall we pin down how each main character looks next?')], held: [JULIE()], text: 'Yes, go ahead.', reply });
  assert.ok(endsWithQuestion(bubble), bubble);
  assert.ok(oneQuestion(bubble), bubble);
});

test('N63 B9: "I\'m saving that" with no write is dropped; the reply ends with its question', async () => {
  const reply = 'We\'ll start with the places. I\'m saving that and pulling up the main ones.\n\nShall I sketch the main place of the story first?\n\nThat yes isn\'t saved yet. I haven\'t pulled the places either.';
  const bubble = await turn({ history: [A('Shall we picture the main places next?')], held: [JULIE()], text: 'Yes, go ahead.', reply });
  assert.ok(!/saving that/i.test(bubble), bubble);
  assert.ok(/isn't saved yet/.test(bubble), bubble);
  assert.ok(oneQuestion(bubble) && endsWithQuestion(bubble), bubble);
  assert.ok(/Shall I sketch the main place of the story first\?$/.test(bubble.trim()), bubble);
});

test('N63 B12: the generic "What would you like to change or add next?" is replaced by a named gap', async () => {
  const reply = 'We\'re making a storyboard. The house look — peeling white paint, salt-stained windows, fog, one warm lamp — is saved. The cover plan isn\'t saved yet.\n\nWhat would you like to change or add next?';
  const bubble = await turn({ history: [A('What are we making: a comic, a storyboard or a video?'), Uq('A storyboard first.')], held: [JULIE()], text: 'A storyboard first.', reply });
  assert.ok(!/change or add next/i.test(bubble), bubble);
  assert.ok(oneQuestion(bubble) && endsWithQuestion(bubble), bubble);
  assert.ok(/\b(cover|look|place|opening|storyboard|comic|video)\b/i.test(bubble.split('\n').at(-1)), bubble);
});

test('N63 B15: a second generic gate is replaced by the next named gap (Rosa\'s look or a place)', async () => {
  const reply = '**Aunt Mary** is saved: early sixties, thick grey cardigan over a dark dress, silver hair pinned back, no marks. The picture look is noted.\n\n**Rosa** is next. I\'d put her in her forties, a dark wool coat, hair pulled tight, no marks.\n\nWhat would you like to change or add next?';
  const bubble = await turn({ history: [A('Shall we go with that?'), Uq('Yes, go ahead.')], held: [JULIE()], text: 'Yes, go ahead.', reply });
  assert.ok(!/change or add next/i.test(bubble), bubble);
  assert.ok(oneQuestion(bubble) && endsWithQuestion(bubble), bubble);
});

test('N63 T20f: a reply whose only "?" is inside curly single quotes gets its question', async () => {
  assert.equal(oneQuestion('Julie asked, ‘who are you?’'), false);
  assert.equal(oneQuestion('Julie asked, ‘who are you?’ Shall I sketch the main place of the story first?'), true);
  assert.equal(lastQuestionOnly('Julie asked, ‘who are you?’'), 'Julie asked, ‘who are you?’');
  const bubble = await turn({ history: [A(FEEL_Q), Uq(FEEL_ANS), A('Got it.')], held: [JULIE()], text: 'Julie is seventeen.', reply: 'Julie asked, ‘who are you?’' });
  assert.ok(bubble.startsWith('Julie asked, ‘who are you?’'), bubble);
  assert.ok(endsWithQuestion(bubble.replace(/‘[^’]*’/g, '')) || /\?["'”’*_)\s]*$/.test(bubble.trim()), bubble);
  assert.ok(oneQuestion(bubble), bubble);
});

test('N63 unit: the option of an age question is the age (script, held note, the reply, or a range), never a name', () => {
  assert.equal(deferralOption('How old is **Evan**?', { reply: 'I\'d put him at 38: old enough.' }), '38');
  assert.equal(deferralOption('How old is Julie?', { script: 'EXT. CLIFF ROAD - DAWN\nJulie, seventeen, cycles up the road.' }), 'seventeen');
  assert.equal(deferralOption('How old is **Evan**?', { reply: 'I\'d go with Evan.' }).match(/Evan/), null);
});

test('N63 unit: a filler word or a word of the opener is not the option', () => {
  const said = [OPENER];
  const opt = deferralOption('Which shape should the frames be?', { said, reply: 'I\'d go with Hi.' });
  assert.ok(!opt || !/^(hi|hello|hey|thanks|ok|yes|no)$/i.test(opt), String(opt));
  assert.notEqual(opt, 'Hi');
  assert.equal(deferralOption('Which shape should the frames be?', { said, reply: 'For the frames, I would use **16:9** wide.' }), '16:9');
});

test('N63 unit: a save phrasing with no write is dropped; a negated one stays', () => {
  for (const s of ['That look stays with the story.', 'The look is with the story.', 'I\'m saving that now.', 'I\'ll save that now.', 'It goes into the story.', 'The age is kept.']) {
    assert.equal(dropSoftSaves(s), '', s);
  }
  assert.equal(dropSoftSaves('That yes isn\'t saved yet.'), 'That yes isn\'t saved yet.');
});
