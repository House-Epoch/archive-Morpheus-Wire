// N63: a deferral's option answers the open topic (age, look, place, form, or the first option listed), never a greeting, filler word or
// a word of the person's opener; generic change gates are replaced by the next named gap; more save phrasings are dropped unless a write
// landed; tech words are dropped; the turn ends with its question; curly single quotes ‘…’ and ’…’ are dialogue for the question checks.
// Texts are the exact nd-26 replies (A4, A8, A10, B5, B7, B9, B12, B15) and the CN62 T20f case.
import test from 'node:test';
import assert from 'node:assert/strict';
import { oneQuestion, deferralOption, dropSoftSaves, runChatTurn, transcript } from './chat.mjs';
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
