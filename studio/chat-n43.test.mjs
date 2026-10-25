// N43: a model call that fails with a provider error is retried; when the model still gives no reply, the turn stores one (never silent).
import test from 'node:test';
import assert from 'node:assert/strict';
import { CAST_FORWARD, CHANGE_QUESTION, DEADLINE_MS, FORWARD_QUESTION, NOTICE_LEAD, SLOW_LEAD, WORLD_FORWARD, fallbackQuestion, oneQuestion, runChatTurn } from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_n43_capacity';
const person = { id: 'u43', email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
// A fresh project: the story has no time points yet (the STORY phase).
const mkCtx = store => ({
  person, project: P, store,
  sa: async (name) => (name === 'story_atom_projects' ? ok({ projects: [{ project_id: P, name: 'The Lighthouse Keeper\'s Niece' }], time_points: 0 }) : ok({})),
  activeBuild: async () => null,
  morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_1', project_id: P, status: 'awaiting_approval' }),
  pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
});
const SCRIPT = 'Here\'s my script, build it: The Lighthouse Keeper\'s Niece. EXT. CLIFF ROAD - DAWN. Julie, seventeen, cycles up the cliff road with a bag of bread.';
const SAID = 'Julie climbs the cliff road with the bread, fog coming in off the sea. Which place should we picture first?';
// The provider error the xAI caller throws for a capacity error on a 200 event stream (N42).
const capacity = () => new Error('xAI resource-exhausted: The model is currently at capacity due to high demand.');
const failing = () => async () => { throw capacity(); };
const assistantTexts = async store => (await store.readChat('u43', P)).filter(e => e.role === 'assistant' && e.content.trim()).map(e => e.content);
// The last sentence of a reply that ends with a question.
const endingOf = text => String(text).split(/(?<=[.!?])\s+/).filter(s => s.endsWith('?')).pop() ?? '';
// One turn with the retry waits at zero (the waits are tested as data, not as time), and its log kept.
const turn = (store, logs, extra) => runChatTurn({
  person, project: P, text: SCRIPT, store, ctx: mkCtx(store), model: 'test-model', questionGuard: true, retryWaits: [0, 0],
  log: event => logs.push(event), ...extra,
});

// 1. A capacity error on call 1, then a reply on call 2: the model's reply is stored, and one retry is logged.
test('N43 capacity error on call 1, reply on call 2: the reply is stored and one retry is logged', async () => {
  const store = createMemoryStore();
  const logs = [];
  let calls = 0;
  const callModel = async () => { calls++; if (calls === 1) throw capacity(); return { text: SAID, calls: [], usage: {} }; };
  const result = await turn(store, logs, { callModel });
  assert.equal(calls, 2);
  assert.equal(result.status, 'completed');
  assert.deepEqual(await assistantTexts(store), [SAID]);
  const retries = logs.filter(e => e.event === 'model_call' && e.status === 'retry');
  assert.equal(retries.length, 1);
  assert.equal(retries[0].code, 'resource-exhausted');
});

// 2. A capacity error on every call: a stored reply, the slow line with one question, failed status, inside the deadline.
test('N43 capacity error on every call: a stored reply with the slow line and one question, inside the deadline', async () => {
  const store = createMemoryStore();
  const logs = [];
  const started = Date.now();
  const result = await turn(store, logs, { callModel: failing() });
  assert.ok(Date.now() - started < DEADLINE_MS, 'the turn ends inside the deadline');
  assert.equal(result.status, 'failed');
  const [stored] = await assistantTexts(store);
  assert.ok(stored.startsWith(SLOW_LEAD), stored);
  assert.ok(oneQuestion(stored), stored);
  // The loop call is retried twice, then the stand-in is stored with no further model call: two retries, one failed call.
  assert.equal(logs.filter(e => e.event === 'model_call' && e.status === 'retry').length, 2);
  assert.equal(logs.filter(e => e.event === 'model_call' && e.status === 'failed').length, 1);
});

// 3. A notice turn with every call failing: its step line and one question are stored.
test('N43 notice turn with every call failing: the step line and one question are stored', async () => {
  const store = createMemoryStore();
  const logs = [];
  const result = await turn(store, logs, { text: '', notice: { key: 'pg_43:started', step: 'started' }, callModel: failing() });
  assert.equal(result.status, 'failed');
  const [stored] = await assistantTexts(store);
  assert.ok(stored.startsWith(NOTICE_LEAD.started), stored);
  assert.ok(oneQuestion(stored), stored);
  assert.equal(stored.includes(SLOW_LEAD), false, 'a notice says its step, not the slow line');
});

// 4. Six turns with every call failing: no two stored replies in a row end with the same question.
test('N43 six turns with every call failing: no two stored replies in a row end with the same question', async () => {
  const store = createMemoryStore();
  for (let i = 1; i <= 6; i++) await turn(store, [], { text: `Message ${i}: keep going with the story.`, callModel: failing() });
  const replies = await assistantTexts(store);
  assert.equal(replies.length, 6);
  for (const reply of replies) assert.ok(oneQuestion(reply), reply);
  const endings = replies.map(endingOf);
  for (let i = 1; i < endings.length; i++) assert.notEqual(endings[i], endings[i - 1], `replies ${i} and ${i + 1} end the same way`);
});

// 5. The fallback rotation: once the ladder is used up, the questions go on from the one the last reply ended with, and never repeat it.
test('N43 fallbackQuestion: after the ladder, the rotation is cast looks, places, storyboard, then the change question', () => {
  let entries = [];
  const seen = [];
  for (let i = 0; i < 10; i++) {
    const q = fallbackQuestion({ entries });
    seen.push(q);
    entries = [...entries, { role: 'assistant', content: `Noted. ${q}` }];
  }
  for (let i = 1; i < seen.length; i++) assert.notEqual(seen[i], seen[i - 1]);
  assert.deepEqual(seen.slice(5), [CAST_FORWARD, WORLD_FORWARD, FORWARD_QUESTION.storyboard, CHANGE_QUESTION, CAST_FORWARD]);
});
