// N62: a "?" inside quoted story dialogue is not the reply's question; empty quote pairs and doubled spaces do not survive a drop; a question
// about the form is answered (T20, T21, T16 of the CN61 sweep).
import test from 'node:test';
import assert from 'node:assert/strict';
import { oneQuestion, runChatTurn, transcript } from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_n62_quotes_comic';
const U = 'u62';
const person = { id: U, email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
const at = () => new Date().toISOString();
const A = content => ({ role: 'assistant', content, at: at() });
const Uq = content => ({ role: 'user', content, at: at() });
const note = (id, name, fields) => ({ id, name, fields, text: '', at: at() });
const FEEL_Q = 'Your story is being made now. Which of those is closest to the feel you want?';
const FEEL_ANS = 'Grainy 90s film, cold blue, a quiet mystery with dread underneath.';
const JULIE = () => note('held_1', 'Julie', { role: 'lead', age: '17', look: 'thin, dark hair in a wet ponytail, yellow raincoat over a grey hoodie' });
const HIST_PLACE = () => [A(FEEL_Q), Uq(FEEL_ANS), A('Got it.\n\nShall I sketch the main place of the story first?')];

// One person turn on a store seeded with the history and held notes; returns the bubble of the turn (what the page shows for it).
async function turn({ history = [], held = [], text, reply, making = null }) {
  const store = createMemoryStore();
  if (history.length) await store.appendChat(U, P, history);
  if (held.length) await store.writeHeld(U, P, held);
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
  const last = transcript(all.slice(idx)).at(-1);
  return last?.role === 'assistant' ? last.content : '';
}
const questionMarks = text => (String(text).match(/\?/g) ?? []).length;
// The text with its quoted spans taken out: only the reply's own "?" are left in it.
const outsideQuotes = text => String(text).replace(/"[^"\n]*"/g, '');

test('N62 T20: a quoted question inside a statement stays, and the reply question after it stays', async () => {
  // The previous reply did not ask the place question, so the repeat guard (N58) does not touch the reply's last question.
  const bubble = await turn({ history: [A(FEEL_Q), Uq(FEEL_ANS), A('Got it.')], held: [JULIE()], text: 'Julie is seventeen.', reply: 'Julie asked, "who are you?" Shall I sketch the main place of the story first?' });
  assert.equal(bubble, 'Julie asked, "who are you?" Shall I sketch the main place of the story first?');
  assert.ok(oneQuestion(bubble));
});

test('N62 T20 (CN61 probe history): the quoted question stays a statement; the turn ends with its one own question', async () => {
  // The previous reply asked the place question, so the repeat guard swaps the repeated question for the next gap question.
  const bubble = await turn({ history: HIST_PLACE(), held: [JULIE()], text: 'Julie is seventeen.', reply: 'Julie asked, "who are you?" Shall I sketch the main place of the story first?' });
  assert.ok(bubble.startsWith('Julie asked, "who are you?"'), bubble);
  assert.equal(outsideQuotes(bubble).match(/\?/g)?.length ?? 0, 1, bubble);
  assert.ok(/\?["'”’*_)\s]*$/.test(bubble.trim()), bubble);
});

