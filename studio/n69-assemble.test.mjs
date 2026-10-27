// N69 (assemble): a turn's visible text is guarded once as a whole; the stored canonical part is what a reload shows (transcript), with its earlier
// parts kept in the store and their tool chips kept on the message. A production step question names its scene, with no scene it is the places
// question, and a bare step question is not asked while a look is open. Each reply runs through runChatTurn, as it does live.
import test from 'node:test';
import assert from 'node:assert/strict';
import { PLACE_QUESTION, productionSteps, runChatTurn, transcript } from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_n69_assemble';
const U = 'u69';
const person = { id: U, email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
const at = () => new Date().toISOString();
const A = content => ({ role: 'assistant', content, at: at() });
const note = (id, name, fields) => ({ id, name, fields, text: '', at: at() });
const endsQ = t => /\?["'”’*_)\s]*$/.test(String(t).trim());
const qCount = t => (String(t).match(/\?/g) ?? []).length;
const lastSent = t => String(t).trim().split(/\n+|(?<=[.!?])\s+/).filter(s => s.trim()).at(-1)?.trim() ?? '';
const mkCtx = store => ({
  person, project: P, store,
  sa: async () => ok({ projects: [{ project_id: P, name: 'Loop 69' }], time_points: 4, living_stage_complete: true }),
  activeBuild: async () => null, morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_1', project_id: P, status: 'awaiting_approval' }),
  pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
});

// One person turn. The model answers each call in order: its text, its tool calls, and the clock advance of the call (a call past the tool
// budget has its tools stored as skipped). Returns the whole stored chat and the index of the person's message.
async function turn(store, { text, steps }) {
  let now = 0;
  const queue = steps.map(s => ({ ...s }));
  await runChatTurn({
    person, project: P, text, notice: null, store, ctx: mkCtx(store), model: 'm', questionGuard: true, retryWaits: [0, 0],
    toolBudgetMs: 1000, toolWaitMs: 1000, clock: () => now, log: () => undefined, record: async () => undefined,
    callModel: ({ onText }) => {
      const it = queue.shift() ?? { text: '' };
      now += it.advance ?? 0;
      if (it.text) onText?.(it.text);
      const calls = (it.calls ?? []).map((name, k) => ({ id: `call_${k}`, name, args: '{}' }));
      return Promise.resolve({ text: it.text ?? '', calls, usage: {} });
    },
  });
  const all = await store.readChat(U, P);
  return { all, idx: all.findLastIndex(e => e.role === 'user') };
}

test('a reload shows the canonical text of the turn: one question, last; the earlier parts are kept; the tool chip stays', async () => {
  const store = createMemoryStore();
  await store.writeHeld(U, P, [note('held_1', 'Evan', { role: 'lead', age: '34' })]);
  await store.setProject(U, P, { making: 'storyboard' });
  await store.appendChat(U, P, [A('Got it.\n\nShall we picture the main places next?')]);
  const { all, idx } = await turn(store, {
    text: 'Yes, go ahead.',
    steps: [
      { text: "I'll start on the main places now.", calls: ['graph_find'], advance: 2000 },
      { text: 'Shall I sketch the main place of the story first?\n\nThe places are not saved yet.' },
    ],
  });
  const shown = transcript(all.slice(idx)).filter(m => m.role === 'assistant');
  assert.equal(shown.length, 1, 'one assistant message for the turn');
  const canon = all.find(e => Array.isArray(e.supersedes));
  assert.ok(canon, 'a canonical part is stored');
  assert.equal(shown[0].content, canon.content, 'the reload shows the canonical text');
  assert.ok(canon.supersedes.length >= 2, 'the canonical part supersedes the turn\'s parts');
  assert.ok(endsQ(shown[0].content), 'the text ends with its question');
  assert.equal(qCount(shown[0].content), 1, 'one question');
  assert.equal(lastSent(shown[0].content), 'Shall I sketch the main place of the story first?');
  assert.ok(canon.supersedes.every(id => all.some(e => e.id === id && e.role === 'assistant' && String(e.content).trim())), 'the superseded parts are still stored');
  assert.ok(shown[0].tools.some(t => t.name === 'graph_find'), 'the tool chip stays on the message');
});

test('transcript shows a turn with no canonical part as its parts joined', () => {
  const entries = [{ role: 'user', content: 'Hi' }, { role: 'assistant', id: 'p1', content: 'One.' }, { role: 'assistant', id: 'p2', content: 'Two?' }];
  const [m] = transcript(entries).filter(x => x.role === 'assistant');
  assert.equal(m.content, 'One.\n\nTwo?');
});

test('a production step question names its scene; with no scene known it is the places question', () => {
  const noScene = productionSteps({ making: 'storyboard', held: [note('h1', 'Evan', { role: 'lead', age: '34' })], entries: [], script: '' });
  assert.equal(noScene[0].question, PLACE_QUESTION);
  const scened = productionSteps({ making: 'storyboard', held: [note('h2', 'Lighthouse', { lighting: 'fog' })], entries: [], script: '' });
  assert.equal(scened[0].question, 'Shall we start the first frame with Lighthouse?');
});

test('a bare step question is not asked while a look is open: the open cast question is asked', async () => {
  const store = createMemoryStore();
  await store.writeHeld(U, P, [note('held_2', 'Julie', { role: 'lead' }), note('held_4', 'Lighthouse', { interior_exterior: 'exterior', lighting: 'fog' })]);
  await store.setProject(U, P, { making: 'storyboard' });
  await store.appendChat(U, P, [A('What are we making: a comic, a storyboard or a video?')]);
  const { all, idx } = await turn(store, { text: 'A storyboard first.', steps: [{ text: 'A storyboard it is. Got it.\n\nShall we start the first frame?' }] });
  const [m] = transcript(all.slice(idx)).filter(x => x.role === 'assistant');
  const last = lastSent(m.content);
  assert.ok(!/\bstart the\b/i.test(last), `not a bare step: ${last}`);
  assert.equal(last, 'Shall I sketch the lead character first?');
});
