// N44: a page that leaves mid-turn does not end the turn, and a turn cut with no text stores the stand-in reply, so no assistant message is ever empty.
import test from 'node:test';
import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { TIMEOUT_LEAD, oneQuestion, runChatTurn, streamWriter, transcript } from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_n44_leave';
const person = { id: 'u44', email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
const mkCtx = store => ({
  person, project: P, store,
  sa: async (name) => (name === 'story_atom_projects' ? ok({ projects: [{ project_id: P, name: 'The Lighthouse Keeper\'s Niece' }], time_points: 0 }) : ok({})),
  activeBuild: async () => null,
  morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_1', project_id: P, status: 'awaiting_approval' }),
  pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
});
const SAID = 'Julie climbs the cliff road with the bread, fog coming in off the sea. Shall I sketch the main place of the story first?';
// A response as the server sees it: a stream that can close, and counts of what was written to it.
const fakeRes = () => {
  const res = new EventEmitter();
  res.writes = [];
  res.ends = 0;
  res.writableEnded = false;
  res.write = data => { res.writes.push(data); return true; };
  res.end = () => { res.ends++; res.writableEnded = true; };
  return res;
};
const assistantOf = async store => (await store.readChat('u44', P)).filter(e => e.role === 'assistant');
const turn = (store, extra) => runChatTurn({
  person, project: P, text: 'Here is the opening scene.', store, ctx: mkCtx(store), model: 'test-model', questionGuard: true, retryWaits: [0, 0],
  log: () => undefined, record: async () => undefined, ...extra,
});

// 1. The page closes while the model is still answering: the turn runs to its end and stores the model's reply; no write follows the close.
test('N44 a page that closes mid-turn: the turn completes, the stored reply is the model text with one question, and no write follows the close', async () => {
  const store = createMemoryStore();
  const res = fakeRes();
  const signal = new AbortController().signal;
  const { send, end } = streamWriter(res, signal);
  let writesAtClose = -1;
  const callModel = async ({ onText }) => {
    onText('Julie climbs the cliff road with the bread, fog coming in off the sea. ');
    res.emit('close');
    writesAtClose = res.writes.length;
    onText('Shall I sketch the main place of the story first?');
    return { text: SAID, calls: [], usage: {} };
  };
  const result = await turn(store, { callModel, signal, send });
  end();
  assert.equal(result.status, 'completed');
  assert.equal(result.aborted, false);
  const [stored] = await assistantOf(store);
  assert.equal(stored.content, SAID);
  assert.ok(oneQuestion(stored.content));
  assert.equal(res.writes.length, writesAtClose, 'no SSE write after the close');
  assert.equal(res.ends, 0, 'the closed response is not ended');
});

// 2. A drain (or any abort) with no text streamed: the stand-in reply is stored, the lead and one question.
test('N44 a drain abort with no text: the stored reply is the lead and one question', async () => {
  const store = createMemoryStore();
  const ac = new AbortController();
  const callModel = ({ signal }) => new Promise((_, reject) => {
    signal.addEventListener('abort', () => reject(Object.assign(new Error('aborted'), { name: 'AbortError' })));
    setTimeout(() => ac.abort(), 5);
  });
  const r = await turn(store, { callModel, signal: ac.signal, send: () => undefined });
  assert.equal(r.status, 'interrupted');
  const [stored] = await assistantOf(store);
  assert.ok(stored.content.startsWith(TIMEOUT_LEAD), stored.content);
  assert.ok(oneQuestion(stored.content), stored.content);
  assert.equal(stored.interrupted, undefined, 'the stand-in is a reply, not a cut-off marker');
});

// 3. Every stored shape the transcript can see: an assistant message with only tool chips, and an interrupted empty row, is never shown.
test('N44 transcript() never yields an assistant message with empty content', async () => {
  const store = createMemoryStore();
  const ac = new AbortController();
  // A turn cut after a tool call with no text: the reply is the stand-in, and the chips do not make an empty message.
  const callModel = ({ signal }) => new Promise((_, reject) => {
    signal.addEventListener('abort', () => reject(Object.assign(new Error('aborted'), { name: 'AbortError' })));
    setTimeout(() => ac.abort(), 5);
  });
  await turn(store, { callModel, signal: ac.signal, send: () => undefined });
  const entries = [
    ...(await store.readChat('u44', P)),
    { role: 'user', content: 'Legacy message' },
    { role: 'assistant', content: '', tool_calls: [{ id: 'c1', type: 'function', function: { name: 'graph_find', arguments: '{}' } }], at: new Date().toISOString() },
    { role: 'tool', tool_call_id: 'c1', name: 'graph_find', ok: true, content: '', at: new Date().toISOString() },
    { role: 'assistant', content: '', interrupted: true, at: new Date().toISOString() },
  ];
  const shown = transcript(entries);
  assert.ok(shown.length > 0);
  for (const m of shown) if (m.role === 'assistant') assert.ok(m.content.trim() !== '', JSON.stringify(m));
});
