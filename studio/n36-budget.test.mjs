// N36: the person turn's deadline counts from the person's arrival, so a message that waited behind a notice turn still gets its reply
// by about 40 s after it was sent (stored by 42 s at the latest). A notice turn ends by 10 s. Mocked timers and Date: the model and the
// projects lookup take 10 s each, and a model call is cut by its abort signal, as a real call is.
import test, { mock } from 'node:test';
import assert from 'node:assert/strict';
import { DEADLINE_MS, NOTICE_MS, TOOL_BUDGET_MS, noticeOf, oneQuestion, runChatTurn } from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_julie_opening';
const person = { id: 'u1', email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
const toolCall = (id, name, args) => ({ id, name, args: JSON.stringify(args) });
const mkCtx = store => ({
  person, project: P, store,
  sa: async (name) => (name === 'story_atom_projects' ? ok({ projects: [{ project_id: P, name: 'Julie Opening' }], time_points: 0 }) : ok({})),
  activeBuild: async () => null,
  morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_1', project_id: P, status: 'awaiting_approval' }),
  pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
});
// Lets pending promise work finish after each tick (setImmediate is not mocked).
const flush = async () => { for (let i = 0; i < 5; i++) await new Promise(resolve => setImmediate(resolve)); };
// Takes ms on the mocked clock; an abort ends the wait early with an error, as a real model call does.
const wait = (ms, signal) => new Promise((resolve, reject) => {
  const handle = setTimeout(resolve, ms);
  signal?.addEventListener('abort', () => { clearTimeout(handle); reject(new Error('aborted')); });
});

// A person turn that arrived at 0 and starts at startMs (the time a notice turn took before it). Returns when it was stored.
async function turnFrom({ startMs, arrivedAt = 0, finalMs = 10000, finalText = 'The story is noted. Which look fits Julie?' }) {
  mock.timers.enable({ apis: ['setTimeout', 'Date'], now: 0 });
  try {
    const store = createMemoryStore();
    const base = mkCtx(store);
    const ctx = { ...base, sa: async (name, args) => { if (args?.action !== 'list') return base.sa(name, args); await wait(10000); return ok({ projects: [] }); } };
    const callModel = async ({ tools, signal }) => {
      await wait(tools?.length ? 10000 : finalMs, signal);
      if (tools?.length) return { text: '', calls: [toolCall('c' + Date.now(), 'projects', { action: 'list' })], usage: {} };
      return { text: finalText, calls: [], usage: {} };
    };
    mock.timers.tick(startMs);
    let endedAt = null;
    const turn = runChatTurn({ person, project: P, text: 'go', store, ctx, callModel, model: 'm', questionGuard: true, arrivedAt })
      .then(() => { endedAt = Date.now(); });
    for (let i = 0; endedAt === null && i < 2000; i++) { mock.timers.tick(100); await flush(); }
    await turn;
    const last = (await store.readChat('u1', P)).at(-1);
    return { endedAt, last };
  } finally {
    mock.timers.reset();
  }
}

test('N36 deadline: a person message that waits 10 s behind a notice turn is stored by 42 s after arrival, with one question', async () => {
  const { endedAt, last } = await turnFrom({ startMs: NOTICE_MS });
  assert.ok(endedAt <= 42000, 'stored at ' + endedAt + ' ms after arrival');
  assert.equal(last.role, 'assistant');
  assert.ok(oneQuestion(last.content), last.content);
});

test('N36 deadline: a normal turn is stored by 40 s, with one question', async () => {
  const { endedAt, last } = await turnFrom({ startMs: 0 });
  assert.ok(endedAt <= 40000, 'stored at ' + endedAt + ' ms');
  assert.ok(oneQuestion(last.content), last.content);
});

test('N36 deadline: a final call slower than the time left is cut at 40 s from arrival, though the turn started 10 s late', async () => {
  // Without the arrival time, the cut would come 40 s after the turn's own start (50 s from arrival). The reply is then the lead and one question.
  const { endedAt, last } = await turnFrom({ startMs: NOTICE_MS, finalMs: 25000 });
  assert.ok(endedAt <= 42000, 'stored at ' + endedAt + ' ms after arrival');
  assert.ok(endedAt >= 40000, 'cut at the deadline, not earlier: ' + endedAt);
  assert.ok(oneQuestion(last.content), last.content);
});

test('N36 budgets: the deadline is 40 s, the tool budget 18 s, a notice turn 10 s', () => {
  assert.equal(DEADLINE_MS, 40000);
  assert.equal(TOOL_BUDGET_MS, 18000);
  assert.equal(NOTICE_MS, 10000);
});

test('N36 notice: a notice turn with a 20 s model is done at 10 s, not before', async () => {
  mock.timers.enable({ apis: ['setTimeout', 'Date'], now: 0 });
  try {
    const store = createMemoryStore();
    const callModel = async ({ signal }) => { await wait(20000, signal); return { text: 'Which look fits Julie?', calls: [], usage: {} }; };
    let done = false;
    const turn = runChatTurn({ person, project: P, text: '', notice: noticeOf({ run: 'pg_1', step: 'learning' }), store, ctx: mkCtx(store), callModel, model: 'm', questionGuard: true })
      .then(() => { done = true; });
    await flush();
    mock.timers.tick(NOTICE_MS - 1);
    await flush();
    assert.equal(done, false, 'not over before 10 s');
    mock.timers.tick(1);
    await turn;
    const [last] = (await store.readChat('u1', P)).filter(e => e.role === 'assistant').slice(-1);
    assert.ok(oneQuestion(last.content), last.content);
  } finally {
    mock.timers.reset();
  }
});
