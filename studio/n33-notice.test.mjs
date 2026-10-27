// N33: a build notice's turn is light and fast. One model call, no tools, ends by NOTICE_MS (10 s); its reply is the step's plain line
// (none for the build steps, which are never announced) and one question. A person message queued behind it starts by about 10 s, not after a 20 s model call.
import test, { mock } from 'node:test';
import assert from 'node:assert/strict';
import { MAKING_QUESTION, NOTICE_MS, NOTICE_WAIT_MS, PLACE_QUESTION, noticeOf, oneQuestion, runChatTurn, turnGate } from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_julie_opening';
const person = { id: 'u1', email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
const mkCtx = store => ({
  person, project: P, store,
  sa: async (name) => (name === 'story_atom_projects' ? ok({ projects: [{ project_id: P, name: 'Julie Opening' }], time_points: 0 }) : ok({})),
  activeBuild: async () => null,
  morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_1', project_id: P, status: 'awaiting_approval' }),
  pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
});
// Lets pending store reads finish, so the turn's model-call timer is registered before the fake clock moves (real setImmediate, not faked).
const flush = () => new Promise(resolve => setImmediate(resolve));
// A model that answers after `ms` with `text`; the turn's abort ends the call early, as a real call does.
const slow = (ms, text = 'Which look fits Julie?') => async ({ signal }) => new Promise((resolve, reject) => {
  const handle = setTimeout(() => resolve({ text, calls: [], usage: {} }), ms);
  signal?.addEventListener('abort', () => { clearTimeout(handle); reject(new Error('aborted')); });
});
const toolEntries = async store => (await store.readChat('u1', P)).filter(e => e.role === 'tool' || e.tool_calls);

test('a notice turn with a 20 s model: not done before 10 s, done at 10 s with the step line and the gap question, no tool call', async () => {
  mock.timers.enable({ apis: ['setTimeout', 'Date'] });
  try {
    const store = createMemoryStore();
    const seen = [];
    const callModel = async opts => { seen.push(opts.tools); return slow(20000)(opts); };
    let done = false;
    const run = runChatTurn({ person, project: P, text: '', notice: noticeOf({ run: 'pg_1', step: 'learning' }), store, ctx: mkCtx(store), callModel, model: 'm', questionGuard: true })
      .then(() => { done = true; });
    await flush();
    mock.timers.tick(NOTICE_MS - 1);
    await flush();
    assert.equal(done, false, 'the notice turn is not over before 10 s');
    mock.timers.tick(1);
    await run;
    assert.equal(seen.length, 1, 'one model call');
    assert.deepEqual(seen[0], [], 'no tools offered to the model');
    assert.equal((await toolEntries(store)).length, 0, 'no tool call stored');
    const [last] = (await store.readChat('u1', P)).filter(e => e.role === 'assistant').slice(-1);
    // EJ: the learning step has no line (never announced); the reply is the gap question alone.
    assert.equal(last.content, PLACE_QUESTION, last.content);
    assert.equal(oneQuestion(last.content), true);
  } finally {
    mock.timers.reset();
  }
});

test('a notice turn with a fast model uses the model\'s own question, with no step line', async () => {
  const store = createMemoryStore();
  const callModel = async () => ({ text: 'Learning is done, your story is taking shape. Shall I sketch Julie in her green coat first?', calls: [], usage: {} });
  await runChatTurn({ person, project: P, text: '', notice: noticeOf({ run: 'pg_1', step: 'learning' }), store, ctx: mkCtx(store), callModel, model: 'm', questionGuard: true });
  const [last] = (await store.readChat('u1', P)).filter(e => e.role === 'assistant').slice(-1);
  // The model's step report is left out with the build-progress sentence; no step line is added.
  assert.equal(last.content, 'Shall I sketch Julie in her green coat first?');
  assert.doesNotMatch(last.content, /\b(step|learning)\b[^?]*\bdone\b/i);
  assert.equal((await toolEntries(store)).length, 0);
});

test('a notice turn that answers in time but asks nothing: the gap question follows the step line', async () => {
  const store = createMemoryStore();
  const callModel = async () => ({ text: 'Your story is complete.', calls: [], usage: {} });
  await runChatTurn({ person, project: P, text: '', notice: noticeOf({ run: 'pg_1', step: 'complete' }), store, ctx: mkCtx(store), callModel, model: 'm', questionGuard: true });
  const [last] = (await store.readChat('u1', P)).filter(e => e.role === 'assistant').slice(-1);
  assert.equal(last.content, `Your story is complete. ${MAKING_QUESTION}`);
});

test('a person message queued behind a 20 s notice turn starts by 10 s', async () => {
  mock.timers.enable({ apis: ['setTimeout', 'Date'] });
  try {
    const store = createMemoryStore();
    const gate = turnGate();
    const key = 'u1:' + P;
    gate.start(key, true);
    const t0 = Date.now();
    let startedAt = null;
    // The server releases the gate when the notice turn ends; the person's message waits on the gate for it.
    const notice = runChatTurn({ person, project: P, text: '', notice: noticeOf({ run: 'pg_1', step: 'learning' }), store, ctx: mkCtx(store), callModel: slow(20000), model: 'm', questionGuard: true })
      .finally(() => gate.finish(key));
    const waiting = gate.waitForNotice(key, NOTICE_WAIT_MS).then(() => { startedAt = Date.now() - t0; });
    await flush();
    mock.timers.tick(NOTICE_MS);
    await notice;
    await waiting;
    assert.equal(startedAt, NOTICE_MS, `the person message starts at ${startedAt} ms`);
  } finally {
    mock.timers.reset();
  }
});
