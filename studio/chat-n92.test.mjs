// N92 (hotfix): a requested build is never skipped by the tool budget. Only reads are; a write runs while the deadline leaves room for its own
// timeout. The loop guard makes at most one read of each kind (a fake clock adds 1 s per read, as the slow store did in turn 669b2960).
import test from 'node:test';
import assert from 'node:assert/strict';
import { BUILD_RETRY_QUESTION, DEADLINE_MS, WRITE_TOOL_MS, oneQuestion, runChatTurn } from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_harbour_n92';
const person = { id: 'u1', email: 'x@example.invalid' };
const A = content => ({ role: 'assistant', content });
const U = content => ({ role: 'user', content });
// A script of more than MIN_WORDS words, so build_graph starts a run (a short text is an idea, not a story).
const SCRIPT = Array.from({ length: 60 }, (_, i) => `EXT. HARBOUR ${i} - DAWN. Gulls circle the boats.`).join('\n');
const BUILD_ARGS = JSON.stringify({ name: 'The Harbour', text: SCRIPT });
const ok = data => ({ structuredContent: data, content: [] });

// A fake clock: every store read and every activeBuild read adds 1 s, and a model call adds the time it is given.
const fakeClock = () => {
  let now = 0;
  return { clock: () => now, advance: ms => { now += ms; }, ms: () => now };
};

// The store with each read counted by kind and charged to the fake clock (writes are charged nothing).
const countingStore = (memory, clk, counts) => {
  const kinds = { readHeld: 'held', getSource: 'script', getProjects: 'projects', readChat: 'chat' };
  return new Proxy(memory, {
    get: (target, key) => {
      if (typeof target[key] !== 'function') return target[key];
      return async (...args) => {
        if (kinds[key]) { counts[kinds[key]] = (counts[kinds[key]] ?? 0) + 1; clk.advance(1000); }
        return target[key](...args);
      };
    },
  });
};

// The fake ctx: activeBuild is a read (1 s, counted as 'build'); startPregraph records each start.
const fakeCtx = (store, clk, counts, starts) => ({
  person, store,
  sa: async () => ok({ time_points: 0 }),
  // Synchronous, as the Studio's activeBuild is (a promise would read as a running build).
  activeBuild: () => { counts.build = (counts.build ?? 0) + 1; clk.advance(1000); return null; },
  morpheus: async () => ok({}),
  startPregraph: async args => { starts.push(args); return { run_id: 'pg_92', project_id: P, status: 'awaiting_approval' }; },
  pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
});

// A model whose calls are scripted: each entry runs at the given elapsed time (advance) and returns its text and calls.
const scripted = (clk, steps) => {
  let call = 0;
  const seen = [];
  const callModel = async ({ onText }) => {
    const step = steps[Math.min(call, steps.length - 1)];
    call++;
    seen.push(call);
    if (step.onCall) step.onCall();
    clk.advance(step.ms ?? 0);
    if (step.text && onText) onText(step.text);
    return { text: step.text ?? '', calls: step.calls ?? [], usage: {} };
  };
  return { callModel, calls: () => call };
};

const lastReply = async store => {
  const all = await store.readChat('u1', P);
  const last = all.findLastIndex(e => e.role === 'user');
  return all.slice(last + 1).filter(e => e.role === 'assistant' && String(e.content ?? '').trim()).map(e => e.content).join('\n\n');
};
const toolRows = async store => (await store.readChat('u1', P)).filter(e => e.role === 'tool');

test('N92 replay of 669b2960: a build_graph asked at 13.8 s (guard slow) runs, and the reply is the normal build reply', async () => {
  const memory = createMemoryStore();
  const clk = fakeClock();
  const counts = {}, starts = [];
  const store = countingStore(memory, clk, counts);
  const ctx = fakeCtx(store, clk, counts, starts);
  const model = scripted(clk, [
    { ms: 13761, text: '', calls: [{ id: 'c1', name: 'build_graph', args: BUILD_ARGS }] },
    { ms: 0, text: 'Your story is being built now.' },
  ]);
  await runChatTurn({ person, project: P, text: SCRIPT, store, ctx, clock: clk.clock, arrivedAt: 0, callModel: model.callModel, model: 'm', questionGuard: true, toolBudgetMs: 18000 });
  assert.equal(starts.length, 1, 'the build started (startPregraph called once)');
  const rows = await toolRows(store);
  const build = rows.find(r => r.name === 'build_graph');
  assert.ok(build, 'the build_graph row is stored');
  assert.equal(build.skipped, undefined, 'the row is not a skipped one');
  assert.equal(build.ok, true, 'the build_graph call landed');
  const reply = await lastReply(store);
  assert.doesNotMatch(reply, /not saved|did not get saved/i, reply);
  assert.doesNotMatch(reply, new RegExp(BUILD_RETRY_QUESTION.replace('?', '\\?')), reply);
  assert.equal(oneQuestion(reply), true, reply);
  assert.ok(clk.ms() < DEADLINE_MS, 'the turn ended by the deadline: ' + clk.ms());
});

test('N92: a read tool requested after the 18 s tool budget is still skipped', async () => {
  const memory = createMemoryStore();
  const clk = fakeClock();
  const counts = {}, starts = [];
  const store = countingStore(memory, clk, counts);
  const ctx = fakeCtx(store, clk, counts, starts);
  const model = scripted(clk, [
    { ms: 19000, text: '', calls: [{ id: 'r1', name: 'graph_find', args: JSON.stringify({ query: 'harbour' }) }] },
    { ms: 0, text: 'Here is what I have so far.' },
  ]);
  await runChatTurn({ person, project: P, text: 'Where is the harbour?', store, ctx, clock: clk.clock, arrivedAt: 0, callModel: model.callModel, model: 'm', questionGuard: true, toolBudgetMs: 18000 });
  const rows = await toolRows(store);
  const read = rows.find(r => r.name === 'graph_find');
  assert.ok(read, 'the read call has a row');
  assert.equal(read.skipped, true, 'a read after the budget is skipped');
  assert.match(read.content, /Not run/, read.content);
});

test('N92: a write requested with no room for its timeout is not run and the reply asks to try the build again', async () => {
  const memory = createMemoryStore();
  const clk = fakeClock();
  const counts = {}, starts = [];
  const store = countingStore(memory, clk, counts);
  const ctx = fakeCtx(store, clk, counts, starts);
  // The model call ends at 26 s: 14 s are left before the deadline, less than WRITE_TOOL_MS.
  const model = scripted(clk, [
    { ms: 26000, text: '', calls: [{ id: 'c1', name: 'build_graph', args: BUILD_ARGS }] },
    { ms: 0, text: 'Your script did not get saved yet.' },
  ]);
  assert.ok(DEADLINE_MS - 26000 < WRITE_TOOL_MS, 'the case leaves less room than a write needs');
  await runChatTurn({ person, project: P, text: SCRIPT, store, ctx, clock: clk.clock, arrivedAt: 0, callModel: model.callModel, model: 'm', questionGuard: true, toolBudgetMs: 18000 });
  assert.equal(starts.length, 0, 'no build started');
  const build = (await toolRows(store)).find(r => r.name === 'build_graph');
  assert.equal(build?.skipped, true, 'the build_graph call is stored as not run');
  const reply = await lastReply(store);
  assert.match(reply, /did not get saved yet/, reply);
  assert.match(reply, new RegExp(BUILD_RETRY_QUESTION.replace('?', '\\?')), reply);
  assert.equal(oneQuestion(reply), true, reply);
});

test('N92 guard cost: the loop guard makes at most one read of each kind (held, script, projects, build)', async () => {
  const memory = createMemoryStore();
  await memory.appendChat('u1', P, [A('Tell me about the harbour.')]);
  const clk = fakeClock();
  const counts = {}, starts = [];
  const store = countingStore(memory, clk, counts);
  const ctx = fakeCtx(store, clk, counts, starts);
  // The reply is one the loop guard checks: it names a making (a store read) and asks a question (a held and script read).
  let before = null;
  const model = scripted(clk, [
    { ms: 1000, text: "We're making a storyboard. Which harbour should we picture first?", onCall: () => { before ??= { ...counts }; } },
  ]);
  await runChatTurn({ person, project: P, text: 'Yes, go ahead.', store, ctx, clock: clk.clock, arrivedAt: 0, callModel: model.callModel, model: 'm', questionGuard: true, toolBudgetMs: 18000 });
  // The counts made by the guard are the reads after the model call started (the turn-start reads are in `before`).
  const guard = Object.fromEntries(Object.entries(counts).map(([kind, n]) => [kind, n - (before?.[kind] ?? 0)]));
  for (const [kind, n] of Object.entries(guard)) assert.ok(n <= 1, `${kind} read ${n} times in the loop guard`);
  assert.ok((guard.held ?? 0) + (guard.script ?? 0) + (guard.projects ?? 0) + (guard.build ?? 0) >= 1, 'the guard read the turn: ' + JSON.stringify(guard));
});
