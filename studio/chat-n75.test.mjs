// N75: a repeated place description is never answered with the place question again (N72/N74 rulings), an "I already said:" prefix is the same
// answer as the text after it, and a turn that times out twice ends by the deadline plus 1 s, with the canonical pass included.
// Mocked timers and Date: a model call is cut by its abort signal, and every store read takes READ_MS on the mocked clock.
import test, { mock } from 'node:test';
import assert from 'node:assert/strict';
import { DEADLINE_MS, PLACE_QUESTION, answeredTopics, isAnsweredQuestion, oneQuestion, runChatTurn } from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_julie_opening';
const person = { id: 'u1', email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
const DESC = 'Peeling white paint, salt-stained windows, fog pressing in, one warm lamp inside.';
const mkCtx = store => ({
  person, project: P, store,
  sa: async (name) => (name === 'story_atom_projects' ? ok({ projects: [{ project_id: P, name: 'Julie Opening' }], time_points: 0 }) : ok({})),
  activeBuild: async () => null,
  morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_1', project_id: P, status: 'awaiting_approval' }),
  pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
});
const A = content => ({ role: 'assistant', content });
const U = content => ({ role: 'user', content });
// The assistant text a turn stored after its person message (every part, joined as the page shows it).
const replyOf = async store => {
  const all = await store.readChat('u1', P);
  const last = all.findLastIndex(e => e.role === 'user');
  return all.slice(last + 1).filter(e => e.role === 'assistant' && String(e.content ?? '').trim()).map(e => e.content).join('\n\n');
};
// A model that answers with the given text (no tools), as the chat's final call does.
const says = text => async ({ onText }) => { if (onText) onText(text); return { text, calls: [], usage: {} }; };
// One person turn whose model answers with the place question; returns the stored reply.
const placeTurn = async (store, text) => {
  await runChatTurn({ person, project: P, text, store, ctx: mkCtx(store), callModel: says(PLACE_QUESTION), model: 'm', questionGuard: true });
  return { reply: await replyOf(store) };
};
// The N72 echo line ("That is the lighthouse."): said once in a reply, never twice.
const echoes = reply => (reply.match(/That is the lighthouse\./g) ?? []).length;

test('N75 nd-35 sends 7-8: place question -> description -> place question must not come back', async () => {
  const store = createMemoryStore();
  await store.appendChat('u1', P, [A(PLACE_QUESTION)]);
  const { reply } = await placeTurn(store, DESC);
  assert.doesNotMatch(reply, /\bwhich place\b/i, reply);
  assert.equal(oneQuestion(reply), true, reply);
});

test('N75 nd-35 sends 7-8: "I already said: <description>" after the place question gets no place question', async () => {
  const store = createMemoryStore();
  await store.appendChat('u1', P, [A(PLACE_QUESTION), U(DESC), A(PLACE_QUESTION)]);
  const { reply } = await placeTurn(store, `I already said: ${DESC}`);
  assert.doesNotMatch(reply, /\bwhich place\b/i, reply);
  assert.equal(echoes(reply), 1, reply);
  assert.equal(oneQuestion(reply), true, reply);
});

test('N75 nd-35 repeat: the same description sent again after the place question is never answered with the place question', async () => {
  const store = createMemoryStore();
  await store.appendChat('u1', P, [A(PLACE_QUESTION), U(DESC), A(PLACE_QUESTION)]);
  const { reply } = await placeTurn(store, DESC);
  assert.doesNotMatch(reply, /\bwhich place\b/i, reply);
  assert.equal(echoes(reply), 1, reply);
});

test('N75 nd-35 repeat: "I already said: <description>" sent twice gets no place question the second time', async () => {
  const said = `I already said: ${DESC}`;
  const store = createMemoryStore();
  await store.appendChat('u1', P, [A(PLACE_QUESTION), U(said), A(PLACE_QUESTION)]);
  const { reply } = await placeTurn(store, said);
  assert.doesNotMatch(reply, /\bwhich place\b/i, reply);
  assert.equal(echoes(reply), 1, reply);
});

test('N75 ruling 1: "I already said: <text>" is the same place answer as <text>', () => {
  const plain = [A(PLACE_QUESTION), U(DESC)];
  const prefixed = [A(PLACE_QUESTION), U(`I already said: ${DESC}`)];
  assert.equal(isAnsweredQuestion(PLACE_QUESTION, plain, [], ''), true);
  assert.equal(isAnsweredQuestion(PLACE_QUESTION, prefixed, [], ''), true);
  assert.equal(answeredTopics(prefixed, [], '').place, answeredTopics(plain, [], '').place);
});

// Store reads take READ_MS each on the mocked clock: a read after the deadline would move the turn's end past it. The reply's own write
// (the stand-in, and the canonical part when it changes) takes WRITE_MS: it is stored, not a guard read.
const READ_MS = 2000;
const WRITE_MS = 200;
const isWrite = key => key === 'appendChat' || key.startsWith('write') || key.startsWith('put');
const wait = (ms, signal) => new Promise((resolve, reject) => {
  const handle = setTimeout(resolve, ms);
  signal?.addEventListener('abort', () => { clearTimeout(handle); reject(new Error('aborted')); });
});
const flush = async () => { for (let i = 0; i < 5; i++) await new Promise(resolve => setImmediate(resolve)); };

test('N75 deadline: a turn whose model times out twice ends by 41 s, the canonical pass included, with the store slower than the model', async () => {
  mock.timers.enable({ apis: ['setTimeout', 'Date'], now: 0 });
  try {
    const memory = createMemoryStore();
    await memory.appendChat('u1', P, [A('Which place should we picture first?'), U('Yes, go ahead.')]);
    const store = new Proxy(memory, {
      get: (target, key) => (typeof target[key] === 'function' ? async (...args) => { await wait(isWrite(key) ? WRITE_MS : READ_MS); return target[key](...args); } : target[key]),
    });
    // Every model call runs until its abort signal ends it: the loop call at the tool wait, the final call at the deadline.
    const callModel = async ({ signal }) => wait(1e9, signal);
    let endedAt = null;
    const turn = runChatTurn({ person, project: P, text: 'Julie has a sister, Mary.', store, ctx: mkCtx(store), callModel, model: 'm', questionGuard: true })
      .then(() => { endedAt = Date.now(); });
    for (let i = 0; endedAt === null && i < 2000; i++) { mock.timers.tick(100); await flush(); }
    await turn;
    assert.ok(endedAt !== null, 'the turn ended');
    assert.ok(endedAt >= DEADLINE_MS, 'the cut is at the deadline, not earlier: ' + endedAt);
    assert.ok(endedAt <= DEADLINE_MS + 1000, 'stored at ' + endedAt + ' ms after arrival');
    const reply = await replyOf(memory);
    assert.equal(oneQuestion(reply), true, reply);
  } finally {
    mock.timers.reset();
  }
});
