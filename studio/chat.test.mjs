import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { CAST_FORWARD, FORWARD_QUESTION, WORLD_FORWARD, acceptedSteps, dropForward, forwardState, forwardStep, ANSWERED_CHARS, APPROVE_TELL_RE, BUILDING_NOW, CARD_QUESTION, answeredNote, CHECK_GUARD, CLAIM_RE, FAIL_GUARD, FINAL_REPLY, LOOK_QUESTION, MAKING_QUESTION, NEXT_QUESTION, OPENING_QUESTION, PLACE_QUESTION, PLACE_QUESTION_2, PROMISE_GUARD, PROMPT_VERSION, STALE_APPROVE_GUARD, STILL_RUNNING, WORDS_RE, contradicts, createLateToolNoticeScheduler, fallbackQuestion, GENERIC_QUESTIONS, passiveQuestion, inventedClaim, localClaims, localQuestion, localWords, oneQuestion, readOnlyCall, unsavedClaim, unsaidClaim, localSaid, SYSTEM, buildModelHistory, loadSkillNotes, phaseOf, runChatTurn, transcript } from './chat.mjs';
import { createMemoryStore } from './store.mjs';
import { SKILLS } from './tools.mjs';

const P = 'project_julie_opening';
const person = { id: 'u1', email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
const mkCtx = store => ({
  person, project: P, store,
  sa: async (name, args) => (name === 'story_atom_projects' ? ok({ projects: [{ project_id: P, name: 'Julie Opening' }] }) : ok({})),
  morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_1', project_id: P, status: 'awaiting_approval' }),
  pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
});
const toolCall = (id, name, args) => ({ id, name, args: JSON.stringify(args) });

test('runChatTurn: tool call then text, persisted and kept across turns', async () => {
  const store = createMemoryStore();
  const seen = [], sent = [], recorded = [];
  const script = [
    { text: 'Let me look.', calls: [toolCall('c1', 'projects', { action: 'list' })], usage: { prompt_tokens: 100, completion_tokens: 5 } },
    { text: 'You have Julie Opening.', calls: [], usage: { prompt_tokens: 150, completion_tokens: 8 } },
    { text: 'Second answer.', calls: [], usage: { prompt_tokens: 200, completion_tokens: 3 } },
  ];
  const callModel = async ({ messages, tools, onText }) => { seen.push(messages); onText('x'); assert.ok(tools.length > 5); return script.shift(); };
  const base = { person, project: P, store, ctx: mkCtx(store), callModel, send: (e, d) => sent.push([e, d]), record: async r => recorded.push(r), model: 'luna-test' };
  await runChatTurn({ ...base, text: 'Which projects?' });
  const entries = await store.readChat('u1', P);
  assert.deepEqual(entries.map(e => e.role), ['user', 'assistant', 'tool', 'assistant']);
  assert.equal(entries[1].tool_calls[0].function.name, 'projects');
  assert.equal(entries[2].tool_call_id, 'c1');
  assert.equal(entries[2].ok, true);
  assert.match(entries[2].content, /^<tool_output>\n/);
  assert.equal(entries[2].structured.projects[0].project_id, P);
  assert.deepEqual(sent.map(s => s[0]).filter(e => e !== 'text'), ['tool', 'tool_result']);
  const modelRec = recorded.filter(r => r.kind === 'model');
  assert.equal(modelRec.length, 2);
  assert.equal(modelRec[0].prompt_tokens, 100);
  assert.equal(modelRec[0].chat, true);
  assert.equal(recorded.find(r => r.kind === 'tool').tool, 'projects');
  assert.equal(seen[0][0].role, 'system');
  await runChatTurn({ ...base, text: 'And then?' });
  const roles = seen[2].map(m => m.role);
  assert.deepEqual(roles, ['system', 'user', 'assistant', 'tool', 'assistant', 'user']);
  assert.equal(seen[2][2].tool_calls[0].id, 'c1');
  assert.equal(seen[2][3].tool_call_id, 'c1');
});

test('runChatTurn: abort stops the loop without error and keeps entries', async () => {
  const store = createMemoryStore();
  const ac = new AbortController();
  let modelCalls = 0;
  const callModel = async () => { modelCalls++; return { text: '', calls: [toolCall('c1', 'projects', { action: 'list' }), toolCall('c2', 'projects', { action: 'list' })], usage: {} }; };
  const send = (e) => { if (e === 'tool_result') ac.abort(); };
  const r = await runChatTurn({ person, project: P, text: 'go', store, ctx: mkCtx(store), callModel, send, signal: ac.signal, model: 'm' });
  assert.equal(r.aborted, true);
  assert.equal(modelCalls, 1);
  const entries = await store.readChat('u1', P);
  // N44: the aborted turn stores the stand-in reply after its results, so no assistant message is left with only chips.
  assert.deepEqual(entries.map(e => e.role), ['user', 'assistant', 'tool', 'assistant']);
  assert.ok(entries.at(-1).content.trim() !== '');
  // the dangling second call is repaired for the next model call
  const hist = buildModelHistory(entries);
  assert.equal(hist.filter(m => m.role === 'tool').length, 2);
  assert.match(hist.filter(m => m.role === 'tool').at(-1).content, /Not run/);
});

test('runChatTurn: maxTurns bounds the loop, then one no-tools call writes the reply', async () => {
  const store = createMemoryStore();
  let n = 0;
  const finals = [];
  const callModel = async ({ tools }) => {
    if (!tools.length) { finals.push(tools); return { text: 'Here is what I have. Which one is right?', calls: [], usage: {} }; }
    n++; return { text: '', calls: [toolCall('c' + n, 'projects', { action: 'list' })] };
  };
  await runChatTurn({ person, project: P, text: 'go', store, ctx: mkCtx(store), callModel, model: 'm', maxTurns: 3 });
  assert.equal(n, 3);
  assert.equal(finals.length, 1);
  const entries = await store.readChat('u1', P);
  assert.equal(entries.at(-1).role, 'assistant');
  assert.equal(entries.at(-1).content, 'Here is what I have. Which one is right?');
});

test('runChatTurn: a model that calls tools every time still ends the turn with a reply that ends in one question', async () => {
  const store = createMemoryStore();
  const toolSets = [];
  const callModel = async ({ tools }) => {
    toolSets.push(tools.length);
    if (tools.length) return { text: '', calls: [toolCall('g' + toolSets.length, 'graph_find', { query: 'Mr. Grant' })], usage: {} };
    return { text: 'I looked up Mr. Grant. Is he the bakery owner?', calls: [], usage: {} };
  };
  await runChatTurn({ person, project: P, text: 'That is not a character, it is Mr. Grant.', store, ctx: mkCtx(store), callModel, model: 'm', maxTurns: 4 });
  assert.equal(toolSets.at(-1), 0, 'the last call has no tools');
  const entries = await store.readChat('u1', P);
  const last = entries.at(-1);
  assert.equal(last.role, 'assistant');
  assert.ok(last.content.length > 0, 'the turn does not end empty');
  assert.ok(oneQuestion(last.content), last.content);
});

// A fake clock for the budget tests: each model call moves it on by modelMs, each projects lookup by toolMs.
function budgetCtx(store, clock) {
  const base = mkCtx(store);
  return { ...base, sa: async (name, args) => { if (args?.action === 'list') clock.t += clock.toolMs; return base.sa(name, args); } };
}
async function budgetRun({ modelMs, toolMs, perRound = 1 }) {
  const store = createMemoryStore();
  const clock = { t: 0, toolMs };
  const calls = [], finals = [];
  const callModel = async ({ tools }) => {
    clock.t += modelMs;
    if (!tools.length) { finals.push(clock.t); return { text: 'I have looked at the story so far. Which part should I do next?', calls: [], usage: {} }; }
    calls.push(clock.t);
    return { text: '', calls: Array.from({ length: perRound }, (_, i) => toolCall('c' + calls.length + '_' + i, 'projects', { action: 'list' })), usage: {} };
  };
  const r = await runChatTurn({ person, project: P, text: 'go', store, ctx: budgetCtx(store, clock), callModel, model: 'm', questionGuard: true, clock: () => clock.t });
  return { store, calls, finals, r };
}

test('turn budget: a model that always calls tools stops after 3 rounds, and the reply comes within 40 s with one question', async () => {
  const { store, calls, finals } = await budgetRun({ modelMs: 3000, toolMs: 1000 });
  assert.equal(calls.length, 3, 'three rounds with tools');
  assert.equal(finals.length, 1, 'one no-tools call writes the reply');
  assert.ok(finals[0] <= 40000, 'reply at ' + finals[0]);
  const last = (await store.readChat('u1', P)).at(-1);
  assert.equal(last.role, 'assistant');
  assert.ok(oneQuestion(last.content), last.content);
});

test('turn budget: past 18 s of the turn, no new round starts; the reply comes within 40 s with one question', async () => {
  const { store, calls, finals } = await budgetRun({ modelMs: 3000, toolMs: 10000 });
  assert.equal(calls.length, 2, 'two rounds start before 18 s');
  assert.ok(finals[0] <= 40000, 'reply at ' + finals[0]);
  const last = (await store.readChat('u1', P)).at(-1);
  assert.ok(oneQuestion(last.content), last.content);
});

test('turn budget: a call that starts after the time is up is not run; its result says it is not saved, and the reply is written with no tools', async () => {
  const { store, finals, r } = await budgetRun({ modelMs: 4000, toolMs: 9000, perRound: 3 });
  const entries = await store.readChat('u1', P);
  const notRun = entries.filter(e => e.role === 'tool' && e.ok === false && String(e.content).includes('ran out of time'));
  assert.equal(notRun.length, 1, 'the third call of the round was not run (22 s is past the 18 s budget)');
  assert.equal(finals.length, 1);
  assert.equal(r.turns, 2, 'one round with tools, then the no-tools reply');
  const toolRuns = entries.filter(e => e.role === 'tool' && e.ok === true);
  assert.equal(toolRuns.length, 2, 'the calls before the cut ran');
});

test('turn budget: a sketch (fill_fields explore) past the 18 s budget still runs (Nik 2026-10-25: exploration is never restricted)', async () => {
  const store = createMemoryStore();
  const clock = { t: 0, toolMs: 9000 };
  let round = 0;
  const callModel = async ({ tools }) => {
    clock.t += 4000;
    if (!tools.length) return { text: 'Here are quick sketches of Ada. Which one is closest?', calls: [], usage: {} };
    if (round++) return { text: 'Here are quick sketches of Ada. Which one is closest?', calls: [], usage: {} };
    return { text: '', calls: [toolCall('a', 'projects', { action: 'list' }), toolCall('b', 'projects', { action: 'list' }),
      toolCall('s', 'fill_fields', { action: 'explore', options: [{ label: 'Portrait', prompt: 'Ada, head and shoulders' }] })], usage: {} };
  };
  const ctx = { ...budgetCtx(store, clock), explore: async () => [{ id: 'ex_aaaaaaaaaaaa', label: 'Portrait' }] };
  await runChatTurn({ person, project: P, text: 'show me what Ada should look like', store, ctx, callModel, model: 'm', questionGuard: true, clock: () => clock.t });
  const entries = await store.readChat('u1', P);
  const sketch = entries.find(e => e.role === 'tool' && e.tool_call_id === 's');
  assert.ok(sketch, 'the sketch call has a result');
  assert.doesNotMatch(String(sketch.content), /ran out of time/);
  assert.match(String(sketch.content), /ex_aaaaaaaaaaaa/);
});

// The deadline (N16): a fake clock; the model takes 10 s a call and calls a tool in every round (each tool 10 s); the final call takes finalMs (5 s by default: the first two rounds end at 20 s, so a rewrite still has its 12 s from the 40 s deadline).
// noTools holds every call with no tools (the final reply, then any rewrite); a rewrite gets rewriteText.
async function slowRun({ finalText, rewriteText = 'The story is noted. Which part next?', finalMs = 5000, toolWaitMs, tool = () => ok({ projects: [] }) }) {
  const store = createMemoryStore();
  const clock = { t: 0 };
  const base = mkCtx(store);
  const ctx = { ...base, sa: async (name, args) => { if (args?.action !== 'list') return base.sa(name, args); clock.t += 10000; return tool(name, args); } };
  const noTools = [];
  const callModel = async ({ messages, tools }) => {
    if (tools?.length) { clock.t += 10000; return { text: '', calls: [toolCall('c' + clock.t, 'projects', { action: 'list' })], usage: {} }; }
    clock.t += finalMs;
    noTools.push({ system: messages[0].content, messages });
    return { text: noTools.length === 1 ? finalText : rewriteText, calls: [], usage: {} };
  };
  const r = await runChatTurn({ person, project: P, text: 'go', store, ctx, callModel, model: 'm', questionGuard: true, clock: () => clock.t, toolWaitMs });
  return { store, clock, noTools, r };
}

test('deadline: a model that takes 10 s a call and calls a tool every round stores the reply by 40 s, with one question and no internal word', async () => {
  const { store, clock, noTools } = await slowRun({ finalText: 'The graph is up. Which part should I do next? Or which look?' });
  assert.ok(clock.t <= 40000, 'the turn ended at ' + clock.t);
  assert.equal(noTools.length, 2, 'the final reply, then one rewrite');
  const last = (await store.readChat('u1', P)).at(-1);
  assert.equal(last.role, 'assistant');
  assert.ok(oneQuestion(last.content), last.content);
  assert.ok(!WORDS_RE.test(last.content), last.content);
});

test('deadline: every final-reply guard flagged at once gets one rewrite call, and that rewrite carries all of them', async () => {
  const flagged = 'The graph is ready. Julie didn\'t land yet. Julie is noted. We are making a comic, about five minutes long. Which look fits Julie? Or which style?';
  const rewritten = 'The story is ready. Julie is not saved yet. Which look fits Julie?';
  const { store, clock, noTools } = await slowRun({ finalText: flagged, rewriteText: rewritten });
  assert.equal(noTools.length, 2, 'one final reply and exactly one rewrite call');
  for (const line of [/plain story words/, /exactly one specific question/, /Say as saved only/, /a choice or a time/]) assert.match(noTools[1].system, line);
  assert.ok(clock.t <= 40000, 'the turn ended at ' + clock.t);
  // N40: the rewrite's "The story is ready." is a claim with no Complete step seen, so that sentence is dropped.
  assert.equal((await store.readChat('u1', P)).at(-1).content, 'Julie is not saved yet. Which look fits Julie?');
});

test('deadline: with less than 12 s left, the fixes are local and no rewrite call is made', async () => {
  const { store, clock, noTools } = await slowRun({ finalText: 'The graph is ready. Which part? Which look?', finalMs: 14000 });
  assert.equal(noTools.length, 1, 'no rewrite call');
  assert.ok(clock.t <= 40000, 'the turn ended at ' + clock.t);
  assert.equal((await store.readChat('u1', P)).at(-1).content, 'Which look?');
});

test('deadline: a tool call still running at the tool wait is not awaited; the reply sees the placeholder, and the result is stored when it lands', async () => {
  let land;
  const pending = () => new Promise(resolve => { land = resolve; });
  const { store, noTools } = await slowRun({ finalText: 'Your story is being set up. Which look fits?', toolWaitMs: 0, tool: pending });
  assert.equal(typeof land, 'function', 'the tool was called');
  assert.match(JSON.stringify(noTools[0].messages), /Still running/, 'the reply is written from the placeholder');
  let rows = (await store.readChat('u1', P)).filter(e => e.role === 'tool');
  assert.equal(rows.length, 1);
  assert.equal(rows[0].ok, false);
  land(ok({ projects: [] }));
  await new Promise(resolve => setTimeout(resolve, 0));
  rows = (await store.readChat('u1', P)).filter(e => e.role === 'tool');
  assert.equal(rows.length, 2, 'the placeholder, then the landed result');
  assert.equal(rows[1].tool_call_id, rows[0].tool_call_id);
  assert.equal(rows[1].ok, true);
});

test('late tool lifecycle: pending result wakes one scoped continuation; duplicate, stop, and newer-turn events do not wake again', async () => {
  const store = createMemoryStore();
  const busy = new Map(), active = new Set();
  const gate = { running: key => active.has(key), finish: key => active.delete(key) };
  const scopeKey = personId => `${personId}:${P}`;
  const startedAt = '2026-10-25T21:00:00.000Z';
  const completedAt = '2026-10-25T21:00:02.000Z';
  const late = { tool_call_id: 'late-job-1', started_at: startedAt, completed_at: completedAt, outcome: 'skill-pending' };
  let finishTool, finishFollowup;
  const followupDone = new Promise(resolve => { finishFollowup = resolve; });
  const seen = [];
  let continuationHistory = '', continuationToolCount = 0;
  let scheduler;
  scheduler = createLateToolNoticeScheduler({
    store, busy, gate,
    admit: ({ key }) => { active.add(key); busy.set(key, true); return { state: 'run', stop: new AbortController() }; },
    run: async (item, notice) => {
      seen.push({ person: item.person.id, project: item.project, step: notice.step });
      assert.equal(scheduler.enqueue(item.person, item.project, late), false, 'the same result is deduplicated while processing');
      await runChatTurn({
        person: item.person, project: item.project, text: '', notice, store, ctx: mkCtx(store), model: 'm',
        callModel: async ({ tools, messages }) => {
          continuationToolCount = tools.length;
          continuationHistory = messages.map(m => String(m.content ?? '')).join('\n');
          return { text: 'The request is still waiting for its receipt and has not been saved. Should I check the receipt again?', calls: [], usage: {} };
        },
      });
      finishFollowup();
    },
  });
  const ctx = {
    ...mkCtx(store),
    sa: async name => name === 'story_atom_node'
      ? new Promise(resolve => { finishTool = resolve; })
      : ok({ time_points: 0 }),
    onLateToolResult: result => scheduler.enqueue(person, P, result),
  };
  let calls = 0;
  await runChatTurn({
    person, project: P, text: 'Check the project.', store, ctx, model: 'm', toolWaitMs: 0,
    callModel: async ({ tools }) => ++calls === 1
      ? { text: '', calls: [toolCall(late.tool_call_id, 'graph_node', { node: 'cast_julie' })], usage: {} }
      : { text: 'The project result is still pending. What should we do next?', calls: [], usage: {} },
  });
  assert.equal(typeof finishTool, 'function');
  finishTool(ok({ status: 'pending', job_id: 'job_1' }));
  await Promise.race([followupDone, new Promise((_, reject) => setTimeout(() => reject(new Error('late continuation timed out')), 1000))]);
  assert.deepEqual(seen, [{ person: 'u1', project: P, step: 'skill-pending' }]);
  assert.ok(continuationToolCount > 0, 'continuation can take a safe next action');
  assert.match(continuationHistory, /pending/i);
  assert.match(continuationHistory, /job_1/);
  const rows = await store.readChat(person.id, P);
  const replies = rows.filter(e => e.role === 'assistant').map(e => e.content);
  assert.match(replies.at(-1), /still waiting for its receipt and has not been saved/i);
  assert.equal(rows.filter(e => e.role === 'assistant' && e.tool_calls?.length).length, 1, 'the continuation did not repeat the tool');
  assert.equal(scheduler.enqueue(person, P, late), false, 'completed result remains deduplicated');

  const runCount = seen.length;
  const stopStore = createMemoryStore();
  const stopScheduler = createLateToolNoticeScheduler({ store: stopStore, busy, gate, admit: options => { active.add(options.key); return { state: 'run', stop: new AbortController() }; }, run: async () => { seen.push({ stopped: true }); } });
  await stopStore.appendChat(person.id, P, [{ role: 'user', content: 'Please stop.', at: '2026-10-25T21:00:01.000Z' }]);
  stopScheduler.enqueue(person, P, { ...late, tool_call_id: 'late-stop', outcome: 'skill-success' });
  await new Promise(resolve => setTimeout(resolve, 0));
  assert.equal(seen.length, runCount, 'a stop since the tool started suppresses the wake');

  const newerStore = createMemoryStore();
  const newerScheduler = createLateToolNoticeScheduler({ store: newerStore, busy, gate, admit: options => { active.add(options.key); return { state: 'run', stop: new AbortController() }; }, run: async () => { seen.push({ newer: true }); } });
  await newerStore.appendChat(person.id, P, [{ role: 'user', content: 'I have the result; continue.', at: '2026-10-25T21:00:03.000Z' }]);
  newerScheduler.enqueue(person, P, { ...late, tool_call_id: 'late-newer', outcome: 'skill-success' });
  await new Promise(resolve => setTimeout(resolve, 0));
  assert.equal(seen.length, runCount, 'a newer user turn already saw the result and suppresses auto-wake');
  assert.equal(scheduler.pending(scopeKey(person.id)), 0);
});

test('local fixes: internal words become story words, and only the last "?" stays a question', () => {
  assert.equal(localWords('The Graph is ready. Node two is held, on my side.'), 'The Story is ready. Part two is noted, for now.');
  assert.equal(localWords('Next gap is the look. The pipeline is up.'), 'Next question is the look. The process is up.');
  assert.equal(localWords('Held, and it holds.'), 'Noted, and it keeps.');
  assert.equal(localQuestion('Which? Pick one? Tell me?'), 'Tell me?');
  assert.equal(localQuestion('Done.'), 'Done.\n\n' + NEXT_QUESTION);
  assert.equal(localQuestion(''), NEXT_QUESTION);
  for (const t of ['The graph is ready.', 'Node two.', 'Held.', 'it holds', 'on my side', 'noting the rest']) assert.ok(!WORDS_RE.test(localWords(t)), t);
});

test('SYSTEM batches story details into one graph_note call, and stays under the cap at every NOW state', () => {
  assert.match(SYSTEM(P, ['story-atom']), /Several details, one graph_note call\./);
  const names = Object.keys(SKILLS);
  const states = [
    { project: null },
    { project: P, timePoints: 0 },
    { project: P, timePoints: 5 },
    { project: P, timePoints: 0, build: { project: P, status: 'running' } },
    { project: P, timePoints: 0, build: { project: P, status: 'awaiting_approval' } },
    { project: P, timePoints: 3, unfinished: true },
    { project: P, timePoints: 3, finished: true, making: null },
  ];
  for (const st of states) {
    const now = phaseOf(st);
    const len = SYSTEM(P, names, '', { now }).length;
    assert.ok(len < 7000, len + ' at ' + now);
  }
});

test('runChatTurn: a reply that is empty with no tool calls gets the no-tools call, and its one-question guard applies', async () => {
  const store = createMemoryStore();
  const script = [
    { text: '', calls: [], usage: {} },
    { text: 'Done for now. Which scene next?', calls: [], usage: {} },
  ];
  const seen = [];
  const callModel = async ({ messages, tools }) => { seen.push({ tools, last: messages.at(-1) }); return script.shift(); };
  await runChatTurn({ person, project: P, text: 'hi', store, ctx: mkCtx(store), callModel, model: 'm', questionGuard: true });
  assert.equal(seen.length, 2);
  assert.deepEqual(seen[1].tools, []);
  assert.deepEqual(seen[1].last, { role: 'system', content: FINAL_REPLY });
  const entries = await store.readChat('u1', P);
  assert.equal(entries.at(-1).content, 'Done for now. Which scene next?');
});

test('runChatTurn: no final call after an abort or a model error', async () => {
  const store = createMemoryStore();
  let calls = 0;
  const callModel = async () => { calls++; throw new Error('boom'); };
  await runChatTurn({ person, project: P, text: 'hi', store, ctx: mkCtx(store), callModel, model: 'm' });
  assert.equal(calls, 1);
});

test('buildModelHistory: starts at user, truncates old tool output, repairs dangling calls', () => {
  const call = id => ({ id, type: 'function', function: { name: 'projects', arguments: '{}' } });
  const big = '<tool_output>\n' + 'z'.repeat(5000) + '\n</tool_output>';
  const entries = [
    { role: 'tool', tool_call_id: 'orphan', content: 'x' },
    { role: 'user', content: 'one' },
    { role: 'assistant', content: '', tool_calls: [call('a')] },
    { role: 'tool', tool_call_id: 'a', content: big },
    { role: 'assistant', content: 'done' },
    { role: 'user', content: 'two' },
    { role: 'assistant', content: '', tool_calls: [call('b')] },
    { role: 'tool', tool_call_id: 'b', content: big },
    { role: 'assistant', content: '', tool_calls: [call('c')] },
  ];
  const h = buildModelHistory(entries);
  assert.equal(h[0].role, 'user');
  assert.ok(h.find(m => m.tool_call_id === 'a').content.length < 1700);
  assert.equal(h.find(m => m.tool_call_id === 'b').content.length, big.length);
  assert.match(h.find(m => m.tool_call_id === 'c').content, /Not run/);
  assert.ok(!h.some(m => m.tool_call_id === 'orphan'));
  const cut = buildModelHistory(entries, { maxEntries: 4 });
  assert.equal(cut[0].role, 'user');
});

test('transcript: merges one reply and runStatus overrides build_graph status', () => {
  const call = (id, name) => ({ id, type: 'function', function: { name, arguments: '{}' } });
  const entries = [
    { role: 'user', content: 'build it' },
    { role: 'assistant', content: 'Asking.', tool_calls: [call('g1', 'build_graph'), call('p1', 'projects')] },
    { role: 'tool', tool_call_id: 'g1', name: 'build_graph', ok: true, content: '<tool_output>\n{}\n</tool_output>', structured: { run_id: 'pg_1', status: 'awaiting_approval' } },
    { role: 'tool', tool_call_id: 'p1', name: 'projects', ok: false, content: '<tool_output>\n{"error":"x"}\n</tool_output>', structured: null },
    { role: 'assistant', content: 'Waiting for you.' },
  ];
  const t = transcript(entries, { runStatus: id => (id === 'pg_1' ? 'running' : null) });
  assert.equal(t.length, 2);
  assert.equal(t[1].content, 'Asking.\n\nWaiting for you.');
  assert.equal(t[1].tools[0].structured.status, 'running');
  assert.equal(t[1].tools[1].state, 'failed');
  assert.equal(t[1].tools[1].text, '{"error":"x"}');
  assert.equal(transcript(entries, { runStatus: () => null })[1].tools[0].structured.status, 'expired');
});

test('transcript: ordered segments keep the lead-in, the tools and the answer apart', () => {
  const call = (id, name) => ({ id, type: 'function', function: { name, arguments: '{}' } });
  const entries = [
    { role: 'user', content: 'go' },
    { role: 'assistant', content: 'Checking.', tool_calls: [call('a', 'projects')] },
    { role: 'tool', tool_call_id: 'a', name: 'projects', ok: true, content: '<tool_output>\n{}\n</tool_output>', structured: null },
    { role: 'assistant', content: '', tool_calls: [call('b', 'media')] },
    { role: 'tool', tool_call_id: 'b', name: 'media', ok: true, content: '<tool_output>\n{}\n</tool_output>', structured: null },
    { role: 'assistant', content: 'All done.' },
  ];
  const m = transcript(entries)[1];
  assert.deepEqual(m.segments, [{ text: 'Checking.' }, { tools: ['a', 'b'] }, { text: 'All done.' }]);
  assert.equal(m.content, 'Checking.\n\nAll done.');
  assert.deepEqual(m.tools.map(t => t.id), ['a', 'b']);
});

test('SYSTEM is compact and carries the rules', () => {
  const s = SYSTEM(P, ['story-atom', 'morpheus-agents'], '', { now: phaseOf({ project: P, timePoints: 0 }) });
  // Cap 6500. chat-3 layout (role, persona, rules, seven phases, twelve-line skill catalog, NOW line, no notes appended):
  // measured 5326 with the STORY NOW line, 5389 with the COVER line, 5388 while the graph builds. Notes are Tier 2 now (skill tool).
  // Chat Lead decision (w1b-hp-fix): the cap stays 6500; the media review rules are worded to fit.
  // Nik 2026-10-25 (TASK-215): 7000, for the workspace rule (one workspace per output and shape).
  assert.ok(s.length < 7000, 'length ' + s.length);
  assert.match(s, new RegExp(P));
  // The names live in the read_skill tool's enum only (EJ loop: listing them twice pushed SYSTEM past its cap).
  assert.match(s, /read_skill names: the list in its tool\./);
  assert.doesNotMatch(s, /story-atom, morpheus-agents/);
  assert.match(SYSTEM(P, []), /read_skill names: none available\./);
  assert.match(s, /verbatim/);
  assert.match(s, /Approve button on the card/);
  assert.match(s, /generate_image/);
  assert.match(SYSTEM(null, []), /No project is open/);
});

test('SYSTEM carries the media rules: storyboard review in the Studio, references gate, fill_fields trigger, looks line kept', () => {
  const s = SYSTEM(P, ['story-atom']);
  assert.match(s, /Storyboard: frames are reviewed in the Studio, never in chat\. Never show or describe the internal frame sheets\./);
  assert.match(s, /References \(character, place, prop pictures\) start only after the graph is built and look and style are confirmed\./);
  assert.match(s, /Fill-in \(direct call\): how a character, place or prop looks or wears, an undecided look \("make her older"\), or picture details: fill_fields at once, no graph_find\./);
  // EJ: a look is shown as a sketch at once (no "ask for references first"); a picked sketch or a given picture goes on its card at once.
  assert.match(s, /To show a look: explore with node at once\. A picked sketch or given picture goes on its card at once \(media link, by name\)\. Write back only what the person confirms\./);
  assert.doesNotMatch(s, /else ask for references first/);
  assert.match(s, /Looks \(outfits, injuries\): use states; offer suggested looks in plain words; make only the chosen\./);
});

test('SYSTEM lists the seven phases in order, each with an Exit, and the whole-job line', () => {
  const s = SYSTEM(P, ['story-atom']);
  // EJ 2026-10-25 production order: workspace, look (checkpoint 1), cover as detail gathering, gaps, then the storyboard.
  const labels = ['1 STORY:', '2 WORKSPACE:', '3 LOOK:', '4 COVER:', '5 GAPS:', '6 STORYBOARD:', '7 VIDEO + FINAL CUT:'];
  const at = labels.map(l => s.indexOf('\n' + l));
  assert.ok(at.every(i => i > 0), 'every phase line present: ' + at);
  assert.deepEqual([...at].sort((a, b) => a - b), at, 'in order');
  const phaseLines = s.split('\n').filter(l => /^[1-7] [A-Z +]+:/.test(l));
  assert.equal(phaseLines.length, 7);
  for (const l of phaseLines) assert.match(l, /Exit: /, l);
  assert.match(s, /You may swing back to an earlier phase for details\./);
});

test('chat-skills notes carry version: 4 in frontmatter; loadSkillNotes strips it', () => {
  const dir = fileURLToPath(new URL('./chat-skills/', import.meta.url));
  for (const name of ['story-first.md', 'pre-graph.md', 'graph-note.md', 'add-source.md']) {
    const raw = readFileSync(path.join(dir, name), 'utf8').replace(/\r\n/g, '\n');
    assert.match(raw, /^---\n[\s\S]*?\nversion: 4\n[\s\S]*?---\n/, name + ' frontmatter version');
  }
  assert.doesNotMatch(loadSkillNotes(dir), /version: [23]/);
});

test('the skills catalog: all thirteen names once each, in phase order, one line each', () => {
  const s = SYSTEM(P, ['story-atom']);
  const names = ['story-first', 'pre-graph', 'graph-note', 'graph-edit', 'add-source', 'create-cover', 'fill-media-fields', 'suggest-states',
    'generate-cast-references', 'generate-location-references', 'generate-prop-references', 'make-references', 'build-storyboard'];
  const catalog = s.split('\n').filter(l => l.startsWith('- '));
  assert.deepEqual(catalog.map(l => l.slice(2).split(':')[0]), names);
  for (const n of names) assert.equal(s.split('\n- ' + n + ':').length - 1, 1, n + ' appears once');
  assert.match(s, /Load a skill once per chat \(skill load, its name\); its steps stay above: never load it again\./);
  assert.match(s, /Direct-tool skills \(build_graph, graph_note, add_source, fill_fields\) are called at once; load their steps only when unsure\./);
});

test('SYSTEM opens with the role line, verbatim', () => {
  // Nik 2026-10-25 (goal line): goal-directed Socratic elicitation through imagery, pictures and embedded questions.
  assert.equal(SYSTEM(P, []).split('\n')[0], 'You use goal-directed Socratic elicitation to help the person turn their intent into a story: draw out context through imagery, showing pictures and embedded questions, so each answer becomes a note that fills the graph.');
});

test('no chat-skills note text is in SYSTEM: notes load through the skill tool (Tier 2), not by default', () => {
  const dir = fileURLToPath(new URL('./chat-skills/', import.meta.url));
  const notes = loadSkillNotes(dir);
  assert.ok(notes.length > 500, 'notes exist: ' + notes.length);
  const s = SYSTEM(P, ['story-atom', 'morpheus-agents'], '', { now: 'STORY' });
  for (const line of notes.split('\n').filter(l => l.length > 40)) assert.ok(!s.includes(line), 'note line in SYSTEM: ' + line.slice(0, 60));
  assert.doesNotMatch(s, /How to run the story skills/);
});

test('PROMPT_VERSION is chat-8 and every model cost record carries it', async () => {
  assert.equal(PROMPT_VERSION, 'chat-8');
  const store = createMemoryStore();
  const recorded = [];
  const callModel = async () => ({ text: 'ok', calls: [], usage: { prompt_tokens: 10 } });
  await runChatTurn({ person, project: P, text: 'hi', store, ctx: mkCtx(store), callModel, model: 'm', record: async r => recorded.push(r) });
  const rec = recorded.find(r => r.kind === 'model');
  assert.equal(rec.prompt_version, 'chat-8');
});

test('persona: the chat leads with the smallest missing decision and preserves stated facts', () => {
  const s = SYSTEM(P, ['story-atom'], '', { now: 'COVER' });
  assert.match(s, /^You use goal-directed Socratic elicitation/m);
  assert.match(s, /Keep stated facts apart from tentative ideas: a later request keeps a choice; a question, negation or doubt confirms none\./);
  assert.match(s, /Never re-ask a supplied output or runtime\./);
  assert.match(s, /End with one question, never the one you just asked; respect stop\/pause and genuine completion\./);
  assert.match(s, /Never name phase codes, skills or tools; say where we are plainly\./);
  assert.doesNotMatch(s, /You drive and gatekeep/);
});

test('persona: vague replies get one tentative default and a confirmation question', () => {
  const s = SYSTEM(P, ['story-atom']);
  assert.match(s, /For a vague answer, offer one default and ask; record nothing first\./);
});

test('caps (chat-5): SYSTEM under 7000 chars and the tool JSON under 13000 chars', async () => {
  const { modelTools, SKILLS } = await import('./tools.mjs');
  // The production call passes every skill name (a longer catalog line than the two-name list used elsewhere in this file).
  const s = SYSTEM(P, Object.keys(SKILLS), '', { now: phaseOf({ project: P, timePoints: 0 }) });
  assert.ok(s.length < 7000, 'SYSTEM length ' + s.length);
  assert.ok(JSON.stringify(modelTools()).length <= 12500, 'tool JSON length ' + JSON.stringify(modelTools()).length);
  assert.equal(s.split('\n')[0], 'You use goal-directed Socratic elicitation to help the person turn their intent into a story: draw out context through imagery, showing pictures and embedded questions, so each answer becomes a note that fills the graph.');
});

test('phaseOf: the NOW phase from facts only; unknown facts give no phase', () => {
  const running = { run_id: 'pg_1', project: P, status: 'running' };
  const waiting = { run_id: 'pg_1', project: P, status: 'awaiting_approval' };
  const building = 'GRAPH (building; hold story writes; no second build; meanwhile phases 2-5)';
  assert.equal(phaseOf({ project: P, timePoints: 0, build: running }), building);
  assert.equal(phaseOf({ project: P, timePoints: 3, build: running }), building);
  assert.equal(phaseOf({ project: P, timePoints: 0, build: waiting }), 'GRAPH (waiting for the person to press Approve)');
  assert.equal(phaseOf({ project: P, timePoints: 0, build: { ...running, project: 'project_other' } }), 'STORY', 'another project\'s build is ignored');
  assert.equal(phaseOf({ project: null, timePoints: 9 }), 'STORY');
  assert.equal(phaseOf({ project: P, timePoints: 0 }), 'STORY');
  assert.equal(phaseOf({ project: P, timePoints: 42 }), 'COVER or later (graph built; held answers: cover match first, then the cover unless done)');
  assert.equal(phaseOf({ project: P }), null, 'time points unknown');
  assert.equal(phaseOf({ project: P, timePoints: 'many' }), null);
});

test('runChatTurn: the NOW line is read once per user turn (not per model loop); a failing lookup gives no NOW line', async () => {
  const store = createMemoryStore();
  let opens = 0, builds = 0, calls = 0;
  const seen = [];
  const ctx = {
    ...mkCtx(store),
    sa: async (name, args) => {
      if (name === 'story_atom_projects' && args.action === 'open') { opens++; return { structuredContent: { time_points: 12 }, content: [] }; }
      return { structuredContent: {}, content: [] };
    },
    activeBuild: async () => { builds++; return { run_id: 'pg_1', project: P, status: 'running' }; },
  };
  const callModel = async ({ messages }) => {
    seen.push(messages[0].content);
    calls++;
    return calls === 1 ? { text: '', calls: [toolCall('c1', 'projects', { action: 'list' })], usage: {} } : { text: 'done', calls: [], usage: {} };
  };
  await runChatTurn({ person, project: P, text: 'where are we?', store, ctx, callModel, model: 'm' });
  assert.equal(calls, 2, 'two model loops in the turn');
  assert.equal(opens, 1, 'time points read once');
  assert.equal(builds, 1, 'build read once');
  for (const s of seen) assert.match(s, /^Now: GRAPH \(building/m);

  const broken = { ...mkCtx(store), sa: async () => { throw new Error('down'); } };
  let system = null;
  await runChatTurn({ person, project: P, text: 'hi again', store, ctx: broken, callModel: async ({ messages }) => { system = messages[0].content; return { text: 'ok', calls: [], usage: {} }; }, model: 'm' });
  assert.doesNotMatch(system, /^Now: /m, 'no NOW line when the facts are unknown');
  assert.match(system, /^Open project: /m, 'the turn still runs');
});

test('loadSkillNotes strips CRLF and trailing spaces, so SYSTEM carries no \\r', async () => {
  const dir = await mkdtemp(path.join(tmpdir(), 'notes-crlf-'));
  try {
    await writeFile(path.join(dir, 'a.md'), '---\r\ntitle: x\r\n---\r\nLine one   \r\nLine two\r\n', 'utf8');
    await writeFile(path.join(dir, 'b.md'), 'Old mac\rline\r', 'utf8');
    const notes = loadSkillNotes(dir);
    assert.ok(!notes.includes('\r'), 'notes must not contain \\r');
    assert.equal(notes, 'Line one\nLine two\n\nOld mac\nline');
    const s = SYSTEM(P, ['story-atom'], notes);
    assert.ok(!s.includes('\r'), 'SYSTEM must not contain \\r');
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test('SYSTEM states the direct-call rule: the skill tool is called at once, no read_skill or graph reads before it', () => {
  const s = SYSTEM(P, ['story-atom']);
  assert.match(s, /Direct-call rule: a message matching a story skill gets that tool at once; no read_skill or graph reads first\./);
  assert.match(s, /Story detail or correction \(graph built\): graph_note\./);
  assert.match(s, /New scene or pages: add_source suggest\./);
  // EJ loop (gate 1): a treatment the person sends with "make this" is their approval; the build starts that turn.
  assert.match(s, /A full script, or a treatment the person sends or approves \("make this"\): build_graph at once\./);
  assert.match(s, /read_skill only explains how\./);
  assert.match(s, /Fill-in \(direct call\):/);
});

test('SYSTEM and the notes state the status rule: say the tell line once, the reply still ends with one question, no repeat status calls', () => {
  const s = SYSTEM(P, ['story-atom']);
  // EJ: everything is guided natural conversation: react, then guide; system status only when asked; the tell once, in the chat's words.
  assert.match(s, /Natural talk: react to what you just showed or heard, then guide on\. No system status \(building, saved or not\) unless asked or a save they asked for failed; a build_graph or graph_note "tell" once, in your words; status or receipt calls once per turn, when asked\./);
  assert.doesNotMatch(s, /during a build, a cover question/);
  assert.doesNotMatch(s, /END THE TURN/);
  const notes = loadSkillNotes(fileURLToPath(new URL('./chat-skills/', import.meta.url)));
  assert.match(notes, /After confirm, say its "tell" line ONCE, then end with one question about the story\./);
  assert.match(notes, /build_graph_status: at most once per turn, only when the person asks/);
  assert.match(notes, /receipt and status: at most once per turn, only when the person asks/);
  assert.doesNotMatch(notes, /status until it reports done/);
});

test('story skill notes: read in name order from the folder; a missing folder adds nothing; SYSTEM appends them', async () => {
  const dir = await mkdtemp(path.join(tmpdir(), 'chat-skills-'));
  try {
    await writeFile(path.join(dir, 'b-graph-note.md'), '# Graph note\n');
    await writeFile(path.join(dir, 'a-pre-graph.md'), '# Pre-graph\n');
    await writeFile(path.join(dir, 'skip.txt'), 'not a note');
    assert.equal(loadSkillNotes(dir), '# Pre-graph\n\n# Graph note');
    assert.equal(loadSkillNotes(path.join(dir, 'missing')), '');
    assert.match(SYSTEM(P, [], '# Pre-graph'), /\n\nHow to run the story skills\n# Pre-graph$/);
    assert.doesNotMatch(SYSTEM(P, [], ''), /How to run the story skills/);
  } finally { await rm(dir, { recursive: true, force: true }); }
});

test('attached script: a long one is referenced only; the model never sees its text; the transcript shows the message and a chip', async () => {
  const store = createMemoryStore();
  const secret = 'JULIE: a line only the attachment holds. ' + 'filler '.repeat(4000);
  assert.ok(secret.length > 20000);
  await store.putSource('u1', P, { name: 'julie.txt', text: secret });
  let seen;
  const callModel = async ({ messages }) => { seen = messages; return { text: 'Got it.', calls: [], usage: {} }; };
  await runChatTurn({ person, project: P, store, ctx: mkCtx(store), callModel, model: 'm', text: 'Graph this.', attachment: { name: 'julie.txt', words: 4008 } });
  const user = seen.find(m => m.role === 'user').content;
  assert.match(user, /Attached file "julie.txt" \(4008 words\)\. The Studio holds the exact text/);
  assert.match(user, /only when the person asks to add it to the story or build the graph/);
  assert.ok(!JSON.stringify(seen).includes('only the attachment holds'));
  const entries = await store.readChat('u1', P);
  assert.ok(!JSON.stringify(entries).includes('only the attachment holds'));
  const t = transcript(entries);
  assert.equal(t[0].content, 'Graph this.');
  assert.deepEqual(t[0].attachment, { name: 'julie.txt', words: 4008 });
});

test('attached script: a short one is read in this turn, and the transcript still shows only what the person typed', async () => {
  const store = createMemoryStore();
  const notes = 'Our town is Brindle Hollow.\nThe bell rings at dusk.';
  await store.putSource('u1', P, { name: 'notes.md', text: notes });
  let seen;
  const callModel = async ({ messages }) => { seen = messages; return { text: 'Brindle Hollow.', calls: [], usage: {} }; };
  await runChatTurn({ person, project: P, store, ctx: mkCtx(store), callModel, model: 'm', text: 'What town is in my notes?', attachment: { name: 'notes.md', words: 9 } });
  const user = seen.find(m => m.role === 'user').content;
  assert.match(user, /^What town is in my notes\?\n\n\[Attached file "notes.md" \(9 words\):\nOur town is Brindle Hollow\./);
  assert.match(user, /Answer from this text\. Pass attached: true to add_source or build_graph for the pasted script, or attachment_id .* only when the person asks/);
  assert.ok(!/Attached script/.test(user));
  const t = transcript(await store.readChat('u1', P));
  assert.equal(t[0].content, 'What town is in my notes?');
});

test('attached script: a short one is answered from the text on the next turn too', async () => {
  const store = createMemoryStore();
  await store.putSource('u1', P, { name: 'notes.md', text: 'Our town is Brindle Hollow.' });
  const seen = [];
  const callModel = async ({ messages }) => { seen.push(messages); return { text: 'ok', calls: [], usage: {} }; };
  const base = { person, project: P, store, ctx: mkCtx(store), callModel, model: 'm' };
  await runChatTurn({ ...base, text: 'Read this.', attachment: { name: 'notes.md', words: 4 } });
  await runChatTurn({ ...base, text: 'And now?' });
  const earlier = seen[1].find(m => m.role === 'user' && /Attached file/.test(m.content));
  assert.match(earlier.content, /Our town is Brindle Hollow\./);
});

test('persona: one focused question when needed, with saved workspace choices reused', () => {
  const s = SYSTEM(P, ['story-atom']);
  assert.match(s, /End with one question, never the one you just asked; respect stop\/pause and genuine completion\./);
  assert.match(s, /Workspaces: read the selected workspace before asking; reuse saved output\/aspect\./);
  assert.match(s, /Runtime is not a workspace field; do not say it is saved\./);
  // EJ loop (anti-abrasion, hard aversion): never an open pick or a step report; propose one named option from the story and ask only to
  // confirm or change it; sketch at once; every stated detail is a saved note.
  assert.match(s, /NEVER an open pick \("Which place first\?", "What should X be\?"\) or a step report \("The third step is done\."\): choose the gap, propose one named option from the story, ask only to confirm or change it\./);
  assert.match(s, /No question lists; two details per question at most\./);
  assert.doesNotMatch(s, /Suggest, then ask/);
  // EJ: a suggested look, character or place is shown as a sketch that turn, so the person can lock it in sooner.
  assert.match(s, /Show, don't tell: a look, character or place you suggest is a sketch this same turn \(fill_fields explore; never offer first\), not a description/);
  assert.match(s, /Living notes: save each detail the person states or confirms that turn/);
  assert.match(s, /Never invent plot, people or events\./);
  assert.doesNotMatch(s, /numbered prompt/);
});

test('truthful rule: a change is claimed only from a tool result in this turn; structural changes go to graph-edit at once', () => {
  const s = SYSTEM(P, ['story-atom']);
  assert.match(s, /Changes: say a change is made, sent or saved only from a tool result this turn\./);
  assert.match(s, /Rename, merge, nest, link, unlink, retire, move, or "X is not a character \/ is really Y": graph-edit, run once, no graph_note or cover\./);
  assert.match(s, /Looks, ages, other details: graph_note \(kind correction if wrong\)\./);
  assert.match(s, /If no tool can make it, say so\./);
});

test('promise guard: a promised change with no tool call gets one extra call with the guard message, which calls graph_note', async () => {
  const store = createMemoryStore();
  const recorded = [], noted = [];
  const ctx = {
    ...mkCtx(store),
    graphNote: {
      status: async () => ({ started: true, running: true, settled: false, receipts: [] }),
      start: async () => ({ started: true, running: true }),
      note: async (project, body) => { noted.push([project, body]); return { id: 'inbox_1' }; },
      receipt: async () => null,
    },
  };
  const seen = [];
  const script = [
    { text: 'I\'ll fix that now, the story is updated.', calls: [], usage: {} },
    { text: '', calls: [toolCall('g1', 'graph_note', { action: 'note', kind: 'correction', text: 'That is not a character, it is Mr. Grant.' })], usage: {} },
    { text: 'Sent. Is Mr. Grant the bakery owner?', calls: [], usage: {} },
    { text: '', calls: [toolCall('f1', 'graph_find', { query: 'Mr. Grant' })], usage: {} },
    { text: 'Mr. Grant is now one node. Is he the bakery owner?', calls: [], usage: {} },
  ];
  const callModel = async ({ messages }) => { seen.push(messages); return script.shift(); };
  await runChatTurn({ person, project: P, text: 'That is not a character, it is Mr. Grant.', store, ctx, callModel, model: 'm', record: async r => recorded.push(r) });
  assert.equal(seen.length, 5, 'promise, guard call, graph_note, reply, check call, final reply');
  assert.deepEqual(seen[1].at(-1), { role: 'system', content: PROMISE_GUARD });
  assert.ok(!seen[2].some(m => m.content === PROMISE_GUARD), 'the guard message is not sent after the guard call');
  assert.deepEqual(seen[3].at(-1), { role: 'system', content: CHECK_GUARD });
  assert.deepEqual(noted, [[P, { text: 'That is not a character, it is Mr. Grant.', kind: 'correction' }]]);
  assert.equal(recorded.filter(r => r.kind === 'promise_guard').length, 1);
  assert.equal(recorded.filter(r => r.kind === 'check_guard').length, 1);
  const stored = await store.readChat('u1', P);
  assert.ok(!stored.some(e => String(e.content).includes(PROMISE_GUARD)), 'the guard message is never persisted');
});

test('promise guard: does not fire when a tool was called in the turn', async () => {
  const store = createMemoryStore();
  const recorded = [];
  const script = [
    { text: 'Let me look.', calls: [toolCall('c1', 'projects', { action: 'list' })], usage: {} },
    { text: 'I\'ve changed the cast list. Who is Rosa?', calls: [], usage: {} },
  ];
  let n = 0;
  const callModel = async () => { n++; return script.shift(); };
  await runChatTurn({ person, project: P, text: 'go', store, ctx: mkCtx(store), callModel, model: 'm', record: async r => recorded.push(r) });
  assert.equal(n, 2);
  assert.equal(recorded.filter(r => r.kind === 'promise_guard').length, 0);
});

test('promise guard: does not fire on a plain question', async () => {
  const store = createMemoryStore();
  const recorded = [];
  let n = 0;
  const callModel = async () => { n++; return { text: 'Who is Rosa in the story, and where does she live?', calls: [], usage: {} }; };
  await runChatTurn({ person, project: P, text: 'Tell me about Rosa.', store, ctx: mkCtx(store), callModel, model: 'm', record: async r => recorded.push(r) });
  assert.equal(n, 1);
  assert.equal(recorded.filter(r => r.kind === 'promise_guard').length, 0);
});

test('promise guard: fires at most once per turn, even when the guard reply promises again', async () => {
  const store = createMemoryStore();
  const recorded = [];
  let n = 0;
  const callModel = async () => { n++; return { text: 'I\'ve fixed it.', calls: [], usage: {} }; };
  await runChatTurn({ person, project: P, text: 'Fix it.', store, ctx: mkCtx(store), callModel, model: 'm', record: async r => recorded.push(r) });
  assert.equal(n, 2);
  assert.equal(recorded.filter(r => r.kind === 'promise_guard').length, 1);
});

test('oneQuestion: exactly one "?" and the reply ends with it', () => {
  assert.ok(oneQuestion('Some looks:\n- grey\n- warm\n\nWhich one fits Julie?'));
  assert.ok(oneQuestion('Which one fits **Julie**?**'));
  assert.ok(!oneQuestion('What is the song? Which mood fits?'));
  assert.ok(!oneQuestion('Which look fits?\n- grey\n- warm'));
  assert.ok(!oneQuestion('Saved.'));
});

test('question guard (on in the server): a reply that breaks the one-question rule is rewritten once, saved and swapped in the page', async () => {
  const store = createMemoryStore();
  const sent = [], recorded = [], seen = [];
  const script = [
    { text: 'What is the song? Which of these fits?\n- dark\n- bright', calls: [], usage: {} },
    { text: 'Some moods:\n- dark\n- bright\n\nWhich mood fits the song?', calls: [], usage: {} },
  ];
  const callModel = async ({ messages, tools }) => { seen.push({ messages, tools }); return script.shift(); };
  await runChatTurn({ person, project: P, text: 'A music video, no story yet.', store, ctx: mkCtx(store), callModel, model: 'm', questionGuard: true, send: (e, d) => sent.push([e, d]), record: async r => recorded.push(r) });
  assert.equal(seen.length, 2);
  assert.match(seen[1].messages[0].content, /exactly one specific question as the last line/);
  assert.equal(seen[1].tools, undefined, 'the rewrite call has no tools');
  assert.deepEqual(sent.find(([e]) => e === 'replace'), ['replace', { from: 'What is the song? Which of these fits?\n- dark\n- bright', text: 'Some moods:\n- dark\n- bright\n\nWhich mood fits the song?' }]);
  const stored = (await store.readChat('u1', P)).filter(e => e.role === 'assistant');
  assert.equal(stored.at(-1).content, 'Some moods:\n- dark\n- bright\n\nWhich mood fits the song?');
  assert.deepEqual(recorded.filter(r => r.kind === 'question_guard'), [{ kind: 'question_guard', ok: true }]);
});

test('question guard: a good reply costs no extra call; a failed rewrite ends with the next-step question; off by default', async () => {
  for (const [questionGuard, replies, calls, kept] of [
    [true, [{ text: 'Which look fits Julie?', calls: [] }], 1, 'Which look fits Julie?'],
    [true, [{ text: 'Saved.', calls: [] }, { text: 'Still no question.', calls: [] }], 2, 'Saved.\n\n' + PLACE_QUESTION],
    [false, [{ text: 'Saved.', calls: [] }], 1, 'Saved.'],
  ]) {
    const store = createMemoryStore();
    let n = 0;
    const callModel = async () => { n++; return replies.shift(); };
    await runChatTurn({ person, project: P, text: 'hi', store, ctx: mkCtx(store), callModel, model: 'm', questionGuard });
    assert.equal(n, calls);
    assert.equal((await store.readChat('u1', P)).filter(e => e.role === 'assistant').at(-1).content, kept);
  }
});

// A graph_note context for the correction and failure tests: the loop is running, and a note is accepted.
const noteCtx = store => ({
  ...mkCtx(store),
  graphNote: {
    status: async () => ({ running: true }),
    start: async () => ({ running: true }),
    note: async () => ({ id: 'inbox_1' }),
    receipt: async () => null,
  },
});
const correction = (id = 'g1') => toolCall(id, 'graph_note', { action: 'note', kind: 'correction', text: 'That is not a character, it is Mr. Grant.' });
const lookUp = (id = 'f1') => toolCall(id, 'graph_find', { query: 'Mr. Grant' });

test('check guard: a correction with no graph_find after it gets one call that looks the name up, then the answer', async () => {
  const store = createMemoryStore();
  const recorded = [], seen = [];
  const script = [
    { text: '', calls: [correction()], usage: {} },
    { text: 'Sent. Is Mr. Grant the bakery owner?', calls: [], usage: {} },
    { text: '', calls: [lookUp()], usage: {} },
    { text: 'Mr. Grant is now one node. Is he the bakery owner?', calls: [], usage: {} },
  ];
  const callModel = async ({ messages }) => { seen.push(messages); return script.shift(); };
  await runChatTurn({ person, project: P, text: 'That is not a character, it is Mr. Grant.', store, ctx: noteCtx(store), callModel, model: 'm', record: async r => recorded.push(r) });
  assert.equal(seen.length, 4, 'correction, reply, check call, final reply');
  assert.deepEqual(seen[2].at(-1), { role: 'system', content: CHECK_GUARD });
  assert.ok(!seen[3].some(m => m.content === CHECK_GUARD), 'the check message is not sent after the check call');
  assert.equal(recorded.filter(r => r.kind === 'check_guard').length, 1);
  assert.ok(!(await store.readChat('u1', P)).some(e => String(e.content).includes(CHECK_GUARD)), 'the check message is never persisted');
});

test('check guard: does not fire when graph_find already followed the correction', async () => {
  const store = createMemoryStore();
  const recorded = [];
  const script = [
    { text: '', calls: [correction()], usage: {} },
    { text: '', calls: [lookUp()], usage: {} },
    { text: 'Still separate. I couldn\'t change it yet. Is Mr. Grant the bakery owner?', calls: [], usage: {} },
  ];
  let n = 0;
  const callModel = async () => { n++; return script.shift(); };
  await runChatTurn({ person, project: P, text: 'That is not a character, it is Mr. Grant.', store, ctx: noteCtx(store), callModel, model: 'm', record: async r => recorded.push(r) });
  assert.equal(n, 3);
  assert.equal(recorded.filter(r => r.kind === 'check_guard').length, 0);
});

test('check guard: does not fire for a note that is not a correction', async () => {
  const store = createMemoryStore();
  const recorded = [];
  const script = [
    { text: '', calls: [toolCall('g1', 'graph_note', { action: 'note', text: 'Julie lives above the bakery.' })], usage: {} },
    { text: 'Sent. Which scene is next?', calls: [], usage: {} },
  ];
  let n = 0;
  const callModel = async () => { n++; return script.shift(); };
  await runChatTurn({ person, project: P, text: 'Julie lives above the bakery.', store, ctx: noteCtx(store), callModel, model: 'm', record: async r => recorded.push(r) });
  assert.equal(n, 2);
  assert.equal(recorded.filter(r => r.kind === 'check_guard').length, 0);
});

test('check guard: fires at most once per turn, even when the check reply skips the look-up', async () => {
  const store = createMemoryStore();
  const recorded = [];
  const script = [
    { text: '', calls: [correction()], usage: {} },
    { text: 'Sent. Who is Mr. Grant?', calls: [], usage: {} },
    { text: 'Mr. Grant is now one node. Who else?', calls: [], usage: {} },
  ];
  let n = 0;
  const callModel = async () => { n++; return script.shift(); };
  await runChatTurn({ person, project: P, text: 'That is not a character, it is Mr. Grant.', store, ctx: noteCtx(store), callModel, model: 'm', record: async r => recorded.push(r) });
  assert.equal(n, 3);
  assert.equal(recorded.filter(r => r.kind === 'check_guard').length, 1);
});

test('fail guard: a claim after a failed tool call gets one call that fixes it or says what was not saved', async () => {
  const store = createMemoryStore();
  const recorded = [], seen = [];
  const script = [
    { text: '', calls: [toolCall('g1', 'graph_note', { action: 'note', text: '' })], usage: {} },
    { text: 'Got it. I\'ll update the story with that.', calls: [], usage: {} },
    { text: 'The note did not save. Which name is it?', calls: [], usage: {} },
  ];
  const callModel = async ({ messages }) => { seen.push(messages); return script.shift(); };
  await runChatTurn({ person, project: P, text: 'x', store, ctx: noteCtx(store), callModel, model: 'm', record: async r => recorded.push(r) });
  assert.equal(seen.length, 3, 'failed call, claim, guard reply');
  assert.deepEqual(seen[2].at(-1), { role: 'system', content: FAIL_GUARD });
  assert.equal(recorded.filter(r => r.kind === 'fail_guard').length, 1);
  assert.equal((await store.readChat('u1', P)).filter(e => e.role === 'tool').at(0).ok, false);
});

test('fail guard: does not fire when the reply makes no claim, and fires at most once per turn', async () => {
  for (const [replies, calls, guards] of [
    [[{ text: 'That did not save. Which name is it?', calls: [] }], 2, 0],
    [[{ text: 'Got it. I\'ve saved it.', calls: [] }, { text: 'I\'ve saved it again.', calls: [] }], 3, 1],
  ]) {
    const store = createMemoryStore();
    const recorded = [];
    const script = [{ text: '', calls: [toolCall('g1', 'graph_note', { action: 'note', text: '' })], usage: {} }, ...replies.map(r => ({ ...r, usage: {} }))];
    let n = 0;
    const callModel = async () => { n++; return script.shift(); };
    await runChatTurn({ person, project: P, text: 'x', store, ctx: noteCtx(store), callModel, model: 'm', record: async r => recorded.push(r) });
    assert.equal(n, calls);
    assert.equal(recorded.filter(r => r.kind === 'fail_guard').length, guards);
  }
});

test('SYSTEM: only the person approves spending (done-only-after-ok and storyboard lines wait for room under the 6500 cap)', () => {
  const s = SYSTEM(P, []);
  assert.match(s, /you can never approve, and a chat/i);
});

test('a failed save: the tool result is recorded as failed, the model sees the error, and the transcript shows it failed', async () => {
  const store = createMemoryStore();
  const ctx = { ...mkCtx(store), sa: async name => (name === 'story_atom_workspace'
    ? { isError: true, content: [{ type: 'text', text: 'WORKSPACE_SAVE_FAILED: store unavailable' }] } : ok({})) };
  const seen = [];
  const script = [
    { text: '', calls: [toolCall('w1', 'workspace', { action: 'aspect', project_id: P, workspace_id: 'ws_1', aspect_ratio: '9:16' })], usage: {} },
    { text: 'The 9:16 shape did not save: the store was unavailable. Try again in a moment.', calls: [], usage: {} },
  ];
  const callModel = async ({ messages }) => { seen.push(messages); return script.shift(); };
  await runChatTurn({ person, project: P, text: 'Make it tall', store, ctx, callModel, model: 'm' });
  const entries = await store.readChat('u1', P);
  const toolEntry = entries.find(e => e.role === 'tool');
  assert.equal(toolEntry.ok, false);
  assert.match(toolEntry.content, /WORKSPACE_SAVE_FAILED/);
  const fed = seen[1].find(m => m.role === 'tool');
  assert.match(fed.content, /WORKSPACE_SAVE_FAILED/);
  const shown = transcript(entries)[1].tools[0];
  assert.equal(shown.state, 'failed');
  assert.match(transcript(entries)[1].content, /did not save/);
});

test('CLAIM_RE: six sentences that claim a story change are caught', () => {
  const claims = [
    'Sent. The one in most of the story is now on record as Mr. Grant.',
    'Julie is now called Julie Hart.',
    'The bakery has been retired from the story.',
    "I've merged the two characters.",
    'Mr. Grant is recorded as the owner of the shop.',
    "The bathroom has been moved to Julie's house.",
    'That cold-blue 90s look is already set.',
    'The look is set for Julie now.',
  ];
  for (const s of claims) assert.match(s, CLAIM_RE, s);
});

test('CLAIM_RE: four plain replies that claim nothing are not caught', () => {
  const plain = [
    'Which one do you mean: the one in most of the story or the one in a single scene?',
    'Shall I do that? I can merge them once you say yes.',
    'The story is now in your hands, so where do we start?',
    'Mr. Grant has been part of this from the start.',
    'The cold-blue look is noted for when your story is ready.',
  ];
  for (const s of plain) assert.doesNotMatch(s, CLAIM_RE, s);
});

const LONG = 'Julie waits in the kitchen while the rain keeps falling. '.repeat(20).trim();

test('question guard, card shown: a rewrite that still has no question ends the reply with the card question (no silent gap)', async () => {
  const store = createMemoryStore();
  const sent = [], recorded = [];
  const replies = [
    { text: '', calls: [toolCall('c1', 'build_graph', { name: 'Julie', text: LONG })], usage: {} },
    { text: 'Your story is ready. Press Approve on the card.', calls: [], usage: {} },
    { text: 'Still no question.', calls: [], usage: {} },
  ];
  const callModel = async () => replies.shift();
  await runChatTurn({ person, project: P, text: 'build it', store, ctx: { ...mkCtx(store), project: null }, callModel, model: 'm', questionGuard: true, send: (e, d) => sent.push([e, d]), record: async r => recorded.push(r) });
  // N40: no Complete step is seen, so "Your story is ready." is dropped; the card line stays.
  const want = 'Press Approve on the card.\n\n' + CARD_QUESTION;
  assert.deepEqual(sent.find(([e]) => e === 'replace'), ['replace', { from: 'Your story is ready. Press Approve on the card.', text: want }]);
  assert.equal((await store.readChat('u1', P)).filter(e => e.role === 'assistant').at(-1).content, want);
  assert.ok(oneQuestion(want));
  assert.deepEqual(recorded.filter(r => r.kind === 'question_guard'), [{ kind: 'question_guard', ok: false, fallback: true }]);
});

test('question guard: the fallback keeps the reply\'s own facts and drops its stray "?" marks', async () => {
  const store = createMemoryStore();
  const replies = [{ text: 'Which look? Julie is tall.', calls: [], usage: {} }, { text: 'Still asking? Yes.', calls: [], usage: {} }];
  await runChatTurn({ person, project: P, text: 'hi', store, ctx: mkCtx(store), callModel: async () => replies.shift(), model: 'm', questionGuard: true });
  assert.equal((await store.readChat('u1', P)).filter(e => e.role === 'assistant').at(-1).content, 'Julie is tall.\n\nWhich look?');
});

test('fallback question: each NOW state gets its own question, and a repeat of the previous reply moves to the next item', () => {
  const asst = content => ({ role: 'assistant', content });
  const answer = (q, a) => [asst(q), { role: 'user', content: a }];
  // A finished graph with no making choice asks what we make; a making choice moves on to the look.
  assert.equal(fallbackQuestion({ finished: true, making: null }), MAKING_QUESTION);
  assert.equal(fallbackQuestion({ finished: true, making: 'comic', cover: true }), LOOK_QUESTION);
  // Building or COVER with no look answered asks the look.
  assert.equal(fallbackQuestion({ building: true }), LOOK_QUESTION);
  assert.equal(fallbackQuestion({ cover: true }), LOOK_QUESTION);
  // A look answered (in the held notes or in the chat) and a main character with no look: ask how that character looks.
  assert.equal(fallbackQuestion({ cover: true, held: [{ name: 'Julie', fields: { appearance: 'tall' } }, { name: 'Evan', fields: { role: 'lead' } }] }), 'Shall I sketch how Evan looks?');
  assert.equal(fallbackQuestion({ cover: true, entries: answer(LOOK_QUESTION, 'Gritty realism.') }), PLACE_QUESTION);
  assert.equal(fallbackQuestion({ cover: true, entries: answer(LOOK_QUESTION, 'Gritty realism.'), held: [{ name: 'Evan', fields: { role: 'lead' } }] }), 'Shall I sketch how Evan looks?');
  // A named note with no cast fields is not a character (N34): no "How does ... look?" for it.
  assert.doesNotMatch(fallbackQuestion({ cover: true, entries: answer(LOOK_QUESTION, 'Gritty realism.'), held: [{ name: 'Evan', fields: {} }] }), /Shall I sketch how Evan looks\?/);
  // Nothing known: the place question.
  assert.equal(fallbackQuestion({}), PLACE_QUESTION);
  // A repeat is skipped: the previous reply asked the making question, so the next applicable item is taken.
  assert.equal(fallbackQuestion({ finished: true, making: null, cover: true, entries: [asst('Saved. ' + MAKING_QUESTION)] }), LOOK_QUESTION);
  // The last item has a second wording when the place question repeats.
  assert.equal(fallbackQuestion({ entries: [asst('Shall I sketch the main place of the story first?')] }), PLACE_QUESTION_2);
});

test('fallback question: an answered topic is skipped (place, look, each character), then the forward question for the stored making', () => {
  const asst = content => ({ role: 'assistant', content });
  const answer = (q, a) => [asst(q), { role: 'user', content: a }];
  const PLACE_ANSWERED = answer(PLACE_QUESTION, 'The docks at night.');
  const LOOK_ANSWERED = answer(LOOK_QUESTION, 'Gritty realism.');
  const JULIE = { name: 'Julie', fields: { appearance: 'tall' } };
  // Place answered: no place question, the look (and characters) settled, nothing left: the opening-moment question.
  assert.equal(fallbackQuestion({ cover: true, held: [JULIE], entries: PLACE_ANSWERED }), OPENING_QUESTION);
  assert.equal(fallbackQuestion({ entries: PLACE_ANSWERED }), OPENING_QUESTION);
  // A place held as a note (lighting or inside/outside) counts as answered too.
  assert.equal(fallbackQuestion({ held: [{ name: 'Docks', fields: { lighting: 'night' } }], entries: [] }), OPENING_QUESTION);
  // Everything answered with a stored making: the forward question for that making, one wording per making.
  const all = [...PLACE_ANSWERED, ...LOOK_ANSWERED];
  assert.equal(fallbackQuestion({ finished: true, making: 'storyboard', cover: true, held: [JULIE], entries: all }), 'Shall we start the storyboard with the opening scene?');
  assert.equal(fallbackQuestion({ finished: true, making: 'comic', cover: true, held: [JULIE], entries: all }), 'Shall we start the first page with the opening scene?');
  assert.equal(fallbackQuestion({ finished: true, making: 'video', cover: true, held: [JULIE], entries: all }), 'Shall we start the first shot with the opening scene?');
  // Characters without a look are asked one by one, unless the person already answered how that character looks.
  const EVAN = { name: 'Evan', fields: { role: 'lead' } };
  assert.equal(fallbackQuestion({ cover: true, held: [JULIE, EVAN], entries: all }), 'Shall I sketch how Evan looks?');
  assert.equal(fallbackQuestion({ cover: true, held: [JULIE, EVAN], entries: [...all, ...answer('Shall I sketch how Evan looks?', 'Older, grey coat.')] }), OPENING_QUESTION);
  // A place note is not a character: no "How does ... look" for it.
  assert.equal(fallbackQuestion({ cover: true, held: [JULIE, { name: 'Docks', fields: { lighting: 'night' } }], entries: LOOK_ANSWERED }), OPENING_QUESTION);
  // A style note named for the story look is not a character: Julie is asked, the look note is not.
  const JULIE_BARE = { name: 'Julie', fields: { role: 'lead' } };
  assert.equal(fallbackQuestion({ cover: true, held: [{ name: 'the story look', fields: {} }, JULIE_BARE], entries: LOOK_ANSWERED }), 'Shall I sketch how Julie looks?');
  assert.doesNotMatch(fallbackQuestion({ cover: true, held: [{ name: 'the story look', fields: {} }], entries: LOOK_ANSWERED }), /How does .* look\?/);
  assert.doesNotMatch(fallbackQuestion({ cover: true, held: [{ name: 'Style', fields: {} }, { name: 'Palette', fields: {} }], entries: LOOK_ANSWERED }), /How does .* look\?/);
});

test('fallback question: during a build with every gap answered, the opening-moment question; a repeat of the forward question is not sent again', () => {
  const asst = content => ({ role: 'assistant', content });
  const answer = (q, a) => [asst(q), { role: 'user', content: a }];
  const all = [...answer(PLACE_QUESTION, 'The docks.'), ...answer(LOOK_QUESTION, 'Gritty.')];
  const JULIE = { name: 'Julie', fields: { appearance: 'tall' } };
  assert.equal(fallbackQuestion({ building: true, held: [JULIE], entries: all }), OPENING_QUESTION);
  // A build with the place still open asks the place first (the gap order is kept).
  assert.equal(fallbackQuestion({ building: true, held: [JULIE], entries: answer(LOOK_QUESTION, 'Gritty.') }), PLACE_QUESTION);
  // The previous reply asked the forward question: the next wording is taken, never the same one.
  const forward = 'Shall we start the storyboard with the opening scene?';
  const next = fallbackQuestion({ finished: true, making: 'storyboard', cover: true, held: [JULIE], entries: [...all, asst(forward)] });
  assert.notEqual(next, forward);
  assert.equal(next, OPENING_QUESTION);
});

test('fallback question: runChatTurn picks it from the NOW state, one question at the end, and a repeat is not sent twice', async () => {
  const store = createMemoryStore();
  const ctx = {
    ...mkCtx(store),
    sa: async (name, args) => (name === 'story_atom_projects' && args.action === 'open' ? ok({ time_points: 834, living_stage_complete: true }) : ok({})),
    activeBuild: async () => null,
  };
  // The rewrite call (its instruction starts "Rewrite the reply") returns nothing, so the local fallback is what is tested.
  const replies = [{ text: 'Your story is finished.', calls: [], usage: {} }, { text: 'Your story is finished, and we can go on.', calls: [], usage: {} }];
  const callModel = async ({ messages }) => (String(messages[0].content).startsWith('Rewrite the reply') ? { text: '', calls: [], usage: {} } : replies.shift());
  await runChatTurn({ person, project: P, text: 'Hi, where are we?', store, ctx, callModel, model: 'm', questionGuard: true });
  await runChatTurn({ person, project: P, text: 'Keep going.', store, ctx, callModel, model: 'm', questionGuard: true });
  const said = (await store.readChat('u1', P)).filter(e => e.role === 'assistant').map(e => e.content);
  // N58 (B14): the making question waits for the Complete step, which this chat has not seen, so the first gap (the look) is asked.
  assert.equal(said[0], 'Your story is finished.\n\n' + LOOK_QUESTION);
  assert.equal(said[1], 'Your story is finished, and we can go on.\n\n' + PLACE_QUESTION, 'the look question was answered by the next message ("Keep going."), so the place is next');
  for (const s of said) assert.equal(oneQuestion(s), true, s);
});

test('NOW line: an unfinished graph says it was cut off and names build_graph; a build for the project still wins', () => {
  const NOW = 'the story was cut off unfinished; first call build_graph with no arguments (it resumes), no reads first';
  assert.equal(phaseOf({ project: P, timePoints: 830, unfinished: true }), NOW);
  assert.equal(phaseOf({ project: P, timePoints: 830, unfinished: false }), 'COVER or later (graph built; held answers: cover match first, then the cover unless done)');
  assert.equal(phaseOf({ project: null, timePoints: 830, unfinished: true }), 'STORY', 'no project, no unfinished graph');
  const build = { run_id: 'pg_live', project: P, status: 'running' };
  assert.equal(phaseOf({ project: P, timePoints: 830, unfinished: true, build }), 'GRAPH (building; hold story writes; no second build; meanwhile phases 2-5)');
  const s = SYSTEM(P, ['story-atom', 'morpheus-agents'], '', { now: NOW });
  assert.ok(s.length < 7000, 'SYSTEM length ' + s.length);
  assert.match(s, /Now: the story was cut off unfinished; first call build_graph with no arguments/);
});

test('NOW line: a finished graph with no making choice asks what we make first; a choice moves on to the cover; a build still wins', () => {
  const ASK = 'the story is finished; first the workspace (what we make, scope, shape), then the first phase not done';
  const COVER = 'COVER or later (graph built; held answers: cover match first, then the cover unless done)';
  assert.equal(phaseOf({ project: P, timePoints: 834, finished: true }), ASK);
  assert.equal(phaseOf({ project: P, timePoints: 834, finished: true, making: 'podcast' }), ASK, 'a value outside the choices asks again');
  for (const making of ['comic', 'storyboard', 'video']) assert.equal(phaseOf({ project: P, timePoints: 834, finished: true, making }), COVER, making);
  assert.equal(phaseOf({ project: P, timePoints: 834, finished: false }), COVER, 'not finished: no question');
  const build = { run_id: 'pg_live', project: P, status: 'running' };
  assert.equal(phaseOf({ project: P, timePoints: 834, finished: true, build }), 'GRAPH (building; hold story writes; no second build; meanwhile phases 2-5)');
  const s = SYSTEM(P, ['story-atom', 'morpheus-agents'], '', { now: ASK });
  assert.ok(s.length < 7000, 'SYSTEM length ' + s.length);
  assert.match(s, /^Now: the story is finished; first the workspace \(what we make, scope, shape\), then the first phase not done/m);
});

test('runChatTurn: a finished graph asks what we make; once the choice is stored, the NOW line moves on to the cover', async () => {
  const store = createMemoryStore();
  const systems = [];
  const ctx = {
    ...mkCtx(store),
    sa: async (name, args) => (name === 'story_atom_projects' && args.action === 'open' ? ok({ time_points: 834, living_stage_complete: true }) : ok({})),
    activeBuild: async () => null,
  };
  const callModel = async ({ messages }) => { systems.push(messages[0].content); return { text: 'Which one is it?', calls: [], usage: {} }; };
  await runChatTurn({ person, project: P, text: 'Hi, where are we?', store, ctx, callModel, model: 'm' });
  assert.match(systems[0], /^Now: the story is finished; first the workspace \(what we make, scope, shape\)/m);
  await store.setProject('u1', P, { making: 'storyboard' });
  await runChatTurn({ person, project: P, text: 'A storyboard.', store, ctx, callModel, model: 'm' });
  assert.match(systems[1], /^Now: COVER or later/m);
  assert.doesNotMatch(systems[1], /first ask what we are making/);
});

test('unfinished project: the first model call is build_graph, and no read runs before it', async () => {
  const store = createMemoryStore();
  const recorded = [];
  let calls = 0, system = '';
  const ctx = {
    ...mkCtx(store),
    sa: async (name, args) => (name === 'story_atom_projects' && args.action === 'open' ? ok({ time_points: 830, living_stage_complete: false }) : ok({})),
    activeBuild: async () => null,
    resumeProject: async project => ({ run: { id: 'pg_resumed', project, status: 'running' } }),
  };
  const callModel = async ({ messages }) => {
    calls++;
    if (calls === 1) { system = messages[0].content; return { text: '', calls: [toolCall('c1', 'build_graph', {})], usage: {} }; }
    return { text: 'Picking your story up where it stopped. Which scene do you want to talk about first?', calls: [], usage: {} };
  };
  await runChatTurn({ person, project: P, text: "Let's continue my story.", store, ctx, callModel, model: 'm', record: async r => recorded.push(r) });
  assert.match(system, /^Now: the story was cut off unfinished; first call build_graph with no arguments/m);
  assert.deepEqual(recorded.filter(r => r.kind === 'tool').map(r => r.tool), ['build_graph'], 'build_graph is the only tool before the reply');
  const entries = await store.readChat('u1', P);
  assert.equal(entries.find(e => e.role === 'tool').ok, true);
});

test('plain words (chat-6): no narration of lookups, saves or retries, and a held answer is never set, saved or in', () => {
  const s = SYSTEM(P, ['story-atom']);
  assert.match(s, /Never narrate lookups, saves or the build; say the result in story words\./);
  assert.match(s, /A held answer is never set, saved or in; say it is "noted"\./);
  assert.doesNotMatch(s, /Lead-ins:/, 'the lead-in rule asked for narration before tool calls; it is gone');
});

// N11: no invented decisions, no repeats, right timing, plain words, no stale Approve.
test('inventedClaim: a making choice or a time must be backed by the chat (person words or tool results)', () => {
  assert.equal(inventedClaim('Noted. Storyboard it is.', 'a bakery story, cast Julie and Mr. Grant'), 'choice');
  assert.equal(inventedClaim('You said I should pick, so I set this as a video.', 'you pick'), 'choice');
  assert.equal(inventedClaim('We are making a video.', 'the bakery'), 'choice');
  assert.equal(inventedClaim('So I set this as a video.', 'let us make a video'), null, 'backed by the person');
  assert.equal(inventedClaim('Storyboard it is.', 'a storyboard, please'), null, 'backed by the person');
  assert.equal(inventedClaim('What are we making, a comic, a storyboard or a video?', 'the bakery'), null, 'a question is not a claim');
  assert.equal(inventedClaim('Noted. About five minutes.', 'the bakery'), 'time');
  assert.equal(inventedClaim('About five minutes.', 'the build takes 5 minutes'), null, 'the unit is in the chat');
  assert.equal(inventedClaim('Which look do you want?', 'the bakery'), null);
});

test('invented choice: a reply that sets a making choice nobody said gets one rewrite call, its instruction is never persisted', async () => {
  const store = createMemoryStore();
  const seen = [];
  const script = [
    { text: 'Noted. Storyboard it is. Which look do you want?', calls: [], usage: {} },
    { text: 'Which way should we go: a comic, a storyboard or a video?', calls: [], usage: {} },
  ];
  await runChatTurn({ person, project: P, text: 'you pick', store, ctx: mkCtx(store), callModel: async ({ messages }) => { seen.push(messages); return script.shift(); }, model: 'm', questionGuard: true });
  assert.equal(seen.length, 2);
  assert.match(seen[1][0].content, /Do not state a choice or a time the person did not say/);
  const stored = await store.readChat('u1', P);
  assert.equal(stored.at(-1).content, 'Which way should we go: a comic, a storyboard or a video?');
  assert.ok(!stored.some(e => String(e.content).includes('Rewrite the reply below')), 'the rewrite instruction is never persisted');
});

test('stale Approve: a reply that says press Approve while the build runs gets one correction call; not while it waits for Approve', async () => {
  const line = 'Your story is ready. Press Approve on the card to build your story.';
  assert.ok(APPROVE_TELL_RE.test(line));
  for (const [status, calls] of [['running', 2], ['awaiting_approval', 1]]) {
    const store = createMemoryStore();
    const seen = [];
    const ctx = { ...mkCtx(store), activeBuild: async () => ({ project: P, status }) };
    const script = [{ text: line, calls: [], usage: {} }, { text: 'The story is being built. Which look do you want?', calls: [], usage: {} }];
    await runChatTurn({ person, project: P, text: 'go', store, ctx, callModel: async ({ messages }) => { seen.push(messages); return script.shift(); }, model: 'm' });
    assert.equal(seen.length, calls, status);
    if (calls === 2) assert.deepEqual(seen[1].at(-1), { role: 'system', content: STALE_APPROVE_GUARD });
  }
});

test('N11 wording: no invented choices, no repeats, the making question waits for a finished graph, plain words', () => {
  const s = SYSTEM(P, ['story-atom']);
  assert.match(s, /Never call a choice the person has not stated noted or set\./);
  assert.match(s, /What they said wins over the script and your proposals: never re-ask or contradict it\./);
  // EJ loop (gate 1): the build card made this turn also counts; the NOW line still reads STORY until the next turn.
  assert.match(s, /Say "press Approve" only when the NOW line or this turn's build_graph result says a build waits for it\./);
  assert.match(s, /cover piece, pipeline, node, scene or time-point counts/);
  assert.match(s, /notes waiting/);
  // EJ 2026-10-25 production order: workspace first, then the look (checkpoint 1), then the cover gathers the details.
  assert.match(s, /2 WORKSPACE: what we make \(a video or a comic\), its scope and its shape \(aspect\); set it first, even while the story builds\./);
  assert.match(s, /3 LOOK: checkpoint 1\. Sketch candidate looks \(fill_fields explore, node "the story look"\); on a pick, cover style_ref\./);
  assert.match(s, /4 COVER: making the cover gathers the settings, cast bases and main places/);
  assert.match(phaseOf({ project: P, timePoints: 4, build: { project: P, status: 'running' } }), /meanwhile phases 2-5/);
});

test('N11 caps: SYSTEM under 7000 at every NOW state with every skill, tool JSON under 13000', () => {
  const states = [
    phaseOf({ project: P, timePoints: 0 }),
    phaseOf({ project: P, timePoints: 12 }),
    phaseOf({ project: P, timePoints: 12, build: { project: P, status: 'running' } }),
    phaseOf({ project: P, timePoints: 12, build: { project: P, status: 'awaiting_approval' } }),
    phaseOf({ project: P, timePoints: 12, unfinished: true }),
    phaseOf({ project: P, timePoints: 12, finished: true }),
  ];
  for (const now of states) {
    const len = SYSTEM(P, Object.keys(SKILLS), '', { now }).length;
    assert.ok(len < 7000, len + ' at ' + now);
  }
});

// N13: internal words, a turn's second "?", and the person's words over the script.
// The turn-7 reply of runs/nd-4A.md: an intermediate message (it calls a tool) asked one question, the final message asked another.
test('N13 question guard: a question in a message that also calls tools becomes a statement; the turn ends with one question', async () => {
  const store = createMemoryStore();
  const sent = [], recorded = [];
  const intermediate = 'Grainy 90s film, cold blue, a quiet mystery with dread underneath. That\'s in.\n\n**Evan** next. I need his look, age, outfit, and any marks.\n- A man in his thirties, worn and ordinary\n- Younger, early twenties\n- Older, past forty\n\nWhich, or describe him?';
  const final = 'The grainy 90s film look and the quiet mystery tone are saved. I\'ll finish noting the rest next.\n\n**Evan** is still open. I need his look, age, outfit, and any marks.\n- A man in his thirties, worn and ordinary\n- Younger, early twenties\n- Older, past forty\n\nWhich of those fits him, or how do you see him?';
  const script = [{ text: intermediate, calls: [toolCall('c1', 'projects', { action: 'list' })], usage: {} }, { text: final, calls: [], usage: {} }];
  await runChatTurn({ person, project: P, text: 'Grainy 90s film, cold blue, a quiet mystery with dread underneath.', store, ctx: mkCtx(store), callModel: async () => script.shift(), model: 'm', questionGuard: true, send: (e, d) => sent.push([e, d]), record: async r => recorded.push(r) });
  const stored = (await store.readChat('u1', P)).filter(e => e.role === 'assistant');
  // N56: the message's question is dropped (not swapped to a statement); its statements stay.
  const dropped = intermediate.replace('\n\nWhich, or describe him?', '');
  assert.equal(stored[0].content.trim(), dropped);
  assert.deepEqual(sent.find(([e]) => e === 'replace'), ['replace', { from: intermediate, text: stored[0].content }]);
  const all = stored.map(e => e.content).join('\n');
  assert.equal((all.match(/\?/g) || []).length, 1, all);
  assert.ok(oneQuestion(stored.at(-1).content));
  assert.deepEqual(recorded.filter(r => r.kind === 'question_guard').map(r => r.intermediate ?? false), [true]);
});

for (const [quote, fixed] of [
  ['The graph is ready, so I\'ll write that style in now.', 'The story is clear, so I\'ll note that style now.'],
  ['Next gap is how the story opens.', 'Next, how the story opens.'],
  ['A note on my side did not save yet. I\'ll finish noting the rest next.', 'A note did not save yet. I\'ll finish that next.'],
]) {
  test(`N13 words guard: "${quote}" is rewritten once in story words; the one question stays`, async () => {
    const store = createMemoryStore();
    const sent = [], seen = [];
    const reply = quote + '\n\nWhat tone fits it?';
    const script = [{ text: reply, calls: [], usage: {} }, { text: fixed + '\n\nWhat tone fits it?', calls: [], usage: {} }];
    const callModel = async ({ messages, tools }) => { seen.push({ messages, tools }); return script.shift(); };
    await runChatTurn({ person, project: P, text: 'hi', store, ctx: mkCtx(store), callModel, model: 'm', questionGuard: true, send: (e, d) => sent.push([e, d]) });
    assert.equal(seen.length, 2, 'one rewrite call, no question call');
    assert.match(seen[1].messages[0].content, /Use plain story words/);
    assert.equal(seen[1].tools, undefined);
    assert.deepEqual(sent.find(([e]) => e === 'replace'), ['replace', { from: reply, text: fixed + '\n\nWhat tone fits it?' }]);
    assert.equal((await store.readChat('u1', P)).filter(e => e.role === 'assistant').at(-1).content, fixed + '\n\nWhat tone fits it?');
  });
}
// N40: a rewrite that still says "the story is ready" (no Complete step seen) keeps only the question.
test('N40 ready: a rewrite that says the story is ready, with no Complete step seen, is stored without that sentence', async () => {
  const store = createMemoryStore();
  const script = [{ text: 'The graph is ready, so I\'ll note that style now.\n\nWhat tone fits it?', calls: [], usage: {} }];
  await runChatTurn({ person, project: P, text: 'hi', store, ctx: mkCtx(store), callModel: async () => script.shift(), model: 'm', questionGuard: true });
  assert.equal((await store.readChat('u1', P)).filter(e => e.role === 'assistant').at(-1).content, 'What tone fits it?');
});

test('N13 words guard: a failed rewrite keeps the reply with its internal words fixed locally; a clean reply costs no extra call', async () => {
  const store = createMemoryStore();
  const reply = 'The graph is ready, so I\'ll write that style in now.\n\nWhat tone fits it?';
  const script = [{ text: reply, calls: [], usage: {} }, new Error('down')];
  let n = 0;
  await runChatTurn({ person, project: P, text: 'hi', store, ctx: mkCtx(store), callModel: async () => { n++; const s = script.shift(); if (s instanceof Error) throw s; return s; }, model: 'm', questionGuard: true });
  assert.equal(n, 2);
  // N40: "The story is ready" is a claim with no Complete step seen, so only the question is stored.
  assert.equal((await store.readChat('u1', P)).filter(e => e.role === 'assistant').at(-1).content, 'What tone fits it?');
  n = 0;
  await runChatTurn({ person, project: P, text: 'hi', store, ctx: mkCtx(store), callModel: async () => { n++; return { text: 'Story is ready.\n\nWhat tone fits it?', calls: [], usage: {} }; }, model: 'm', questionGuard: true });
  assert.equal(n, 1);
});

// N15: the run flips to running after the turn's tool result; the final reply, written after the press, still asks for Approve.
test('N15 stale Approve: a run that flips to running mid-turn gets its Approve line replaced in the final reply, never shown or kept', async () => {
  const store = createMemoryStore();
  const sent = [], seen = [];
  let running = false;
  const ctx = { ...mkCtx(store), activeBuild: async () => ({ project: P, status: running ? 'running' : 'awaiting_approval' }) };
  const stale = 'Your story is ready. Press Approve on the card to build it. Which look fits Julie?';
  const script = [
    { text: 'Let me look.', calls: [toolCall('c1', 'projects', { action: 'list' })], usage: {} },
    { text: stale, calls: [], usage: {} },
    { text: stale, calls: [], usage: {} },
  ];
  const callModel = async ({ messages }) => { seen.push(messages); if (seen.length === 2) running = true; return script.shift(); };
  await runChatTurn({ person, project: P, text: 'go', store, ctx, callModel, model: 'm', questionGuard: true, send: (e, d) => sent.push([e, d]) });
  const want = `${BUILDING_NOW} Which look fits Julie?`;
  assert.equal(seen.length, 3, 'one stale-Approve guard call, then the fix');
  // N40: the last replace swaps the intermediate text (the Approve line already replaced) for the stored one.
  assert.deepEqual(sent.filter(([e]) => e === 'replace').at(-1), ['replace', { from: `Your story is ready. ${BUILDING_NOW} Which look fits Julie?`, text: want }]);
  const stored = (await store.readChat('u1', P)).filter(e => e.role === 'assistant').at(-1).content;
  assert.equal(stored, want);
  assert.ok(!/press approve/i.test(stored));
});

test('N15 contradiction: "did not land" and "are noted" for the same names gets one rewrite from the tool results', async () => {
  assert.equal(contradicts('Julie and Aunt Mary didn\'t land yet. I\'ll send their looks again.\n\nJulie and Aunt Mary are noted.'), true);
  assert.equal(contradicts('Julie didn\'t land yet. Aunt Mary is noted.'), false, 'different names');
  assert.equal(contradicts('The look is saved. Julie didn\'t land yet.'), false, 'no shared name');
  assert.equal(contradicts('Julie is noted. Which look fits her?'), false, 'no failure claim');
  const store = createMemoryStore();
  const seen = [], sent = [];
  const reply = 'The story is ready. Julie and Aunt Mary didn\'t land yet. I\'ll send their looks again.\n\nJulie and Aunt Mary are noted.\n\nWhich look fits Julie?';
  const fixed = 'Julie and Aunt Mary are not saved yet. I\'ll send their looks again.\n\nWhich look fits Julie?';
  const script = [{ text: reply, calls: [], usage: {} }, { text: fixed, calls: [], usage: {} }];
  const callModel = async ({ messages }) => { seen.push(messages); return script.shift(); };
  await runChatTurn({ person, project: P, text: 'hi', store, ctx: mkCtx(store), callModel, model: 'm', questionGuard: true, send: (e, d) => sent.push([e, d]) });
  assert.equal(seen.length, 2, 'one rewrite call, no question call');
  assert.match(seen[1][0].content, /Say as saved only what the tool results show as saved/);
  assert.deepEqual(sent.find(([e]) => e === 'replace'), ['replace', { from: reply, text: fixed }]);
  assert.equal((await store.readChat('u1', P)).filter(e => e.role === 'assistant').at(-1).content, fixed);
});

test('answeredNote: held notes and the answers to a question, capped, empty when none', () => {
  assert.equal(answeredNote([], []), '');
  const held = [{ id: 'held_1', name: 'Julie', fields: { appearance: 'seventeen, thin, wet ponytail' }, text: '', at: 'x' }];
  const entries = [
    { role: 'assistant', content: 'Which tone fits? Cold or warm?' },
    { role: 'user', content: 'Cold, with dread.' },
    { role: 'assistant', content: 'Who is Aunt Mary to Julie?' },
    { role: 'user', content: 'Her aunt.', notice: false },
  ];
  const note = answeredNote(held, entries);
  assert.match(note, /^Already answered in this chat - do not ask again:/);
  assert.match(note, /Julie: appearance: seventeen, thin, wet ponytail/);
  assert.match(note, /Who is Aunt Mary to Julie\?" -> Answered: "Her aunt\."/);
  assert.match(note, /Cold or warm\?/);
  assert.ok(note.indexOf('Aunt Mary') < note.indexOf('Cold or warm'), 'newest answer first');
  const big = Array.from({ length: 40 }, (_, i) => ({ role: 'assistant', content: `Q${i}?` }));
  big.forEach((e, i) => big.push({ role: 'user', content: `answer ${i} ${'x'.repeat(150)}` }));
  assert.ok(answeredNote(held, big).length <= 600);
});

test('fallback question (N34): a name described in any free message is answered; only character names are asked how they look', () => {
  const asst = content => ({ role: 'assistant', content });
  const user = content => ({ role: 'user', content });
  const answer = (q, a) => [asst(q), user(a)];
  const LOOK_ANSWERED = answer(LOOK_QUESTION, 'Gritty realism.');
  const AUNT = { name: 'Aunt Mary', fields: { role: 'aunt' } };
  const JULIE_BARE = { name: 'Julie', fields: { role: 'lead' } };
  const LIGHTHOUSE = { name: 'lighthouse', fields: {} };
  // Aunt Mary described in a free message (more than 4 words, no question before it): no Aunt Mary question.
  const described = [...LOOK_ANSWERED, user('Aunt Mary is in her sixties with grey hair and a green coat.')];
  assert.doesNotMatch(fallbackQuestion({ cover: true, held: [AUNT], entries: described }), /Aunt Mary/);
  assert.equal(fallbackQuestion({ cover: true, held: [AUNT], entries: described }), PLACE_QUESTION);
  // A bare yes or a short name mention does not describe her: she is still asked.
  assert.equal(fallbackQuestion({ cover: true, held: [AUNT], entries: [...LOOK_ANSWERED, user('Yes, Aunt Mary.')] }), 'Shall I sketch how Aunt Mary looks?');
  // The N14 answered note lists the described name, so the model does not ask again.
  assert.match(answeredNote([AUNT], described), /Aunt Mary: described by the person in the chat/);
  assert.doesNotMatch(answeredNote([AUNT], [...LOOK_ANSWERED]), /described by the person/);
  // A place with no fields (lighthouse) is never asked "How does lighthouse look?".
  assert.doesNotMatch(fallbackQuestion({ cover: true, held: [LIGHTHOUSE], entries: LOOK_ANSWERED }), /lighthouse/);
  assert.equal(fallbackQuestion({ cover: true, held: [LIGHTHOUSE], entries: LOOK_ANSWERED }), PLACE_QUESTION);
  // Julie undescribed and in the cast (cast fields, no look): asked.
  assert.equal(fallbackQuestion({ cover: true, held: [JULIE_BARE], entries: LOOK_ANSWERED }), 'Shall I sketch how Julie looks?');
  // A cast note with a look field, a place with lighting, a prop and a style note are never asked.
  assert.doesNotMatch(fallbackQuestion({ cover: true, held: [{ name: 'Evan', fields: { role: 'lead', look: 'grey coat' } }], entries: LOOK_ANSWERED }), /Evan/);
  assert.doesNotMatch(fallbackQuestion({ cover: true, held: [{ name: 'Docks', fields: { lighting: 'night', role: 'set' } }], entries: LOOK_ANSWERED }), /Docks/);
  assert.doesNotMatch(fallbackQuestion({ cover: true, held: [{ name: 'the red key', fields: { material: 'brass', role: 'clue' } }], entries: LOOK_ANSWERED }), /red key/);
  assert.doesNotMatch(fallbackQuestion({ cover: true, held: [{ name: 'Style', fields: { role: 'look' } }], entries: LOOK_ANSWERED }), /Style/);
});

test('fallback question (N35): a question the chat asked is never appended again; the generic question follows the last gap', () => {
  const asst = content => ({ role: 'assistant', content });
  const user = content => ({ role: 'user', content });
  const JULIE = { name: 'Julie', fields: { appearance: 'tall' } };
  const all = [asst(PLACE_QUESTION), user('The docks.'), asst(PLACE_QUESTION_2), user('The docks again.'), asst(LOOK_QUESTION), user('Gritty.')];
  assert.equal(fallbackQuestion({ building: true, held: [JULIE], entries: all }), OPENING_QUESTION);
  assert.equal(fallbackQuestion({ building: true, held: [JULIE], entries: [...all, asst(OPENING_QUESTION)] }), GENERIC_QUESTIONS[0]);
  assert.equal(fallbackQuestion({ building: true, held: [JULIE], entries: [...all, asst(OPENING_QUESTION), asst(GENERIC_QUESTIONS[0])] }), GENERIC_QUESTIONS[1]);
  // A question asked two replies back (not only the previous reply) is not appended again either.
  const older = [asst(MAKING_QUESTION), user('A comic.'), asst('Good, a comic.'), user('Go on.')];
  assert.equal(fallbackQuestion({ finished: true, making: null, entries: older }), PLACE_QUESTION);
});

test('passive answer (N35, N37): a short "your call" hands back the last question of the previous reply; a real answer does not', () => {
  const asst = content => ({ role: 'assistant', content });
  const asked = [asst('The docks come next. ' + OPENING_QUESTION)];
  assert.equal(passiveQuestion("Your call - suggest one and I'll confirm.", asked), OPENING_QUESTION);
  assert.equal(passiveQuestion('Whatever works.', [asst('Shall I sketch the main place of the story first?')]), 'Shall I sketch the main place of the story first?');
  assert.equal(passiveQuestion('The docks at night, in the rain.', asked), null, 'a real answer is not passive');
  assert.equal(passiveQuestion('Your call.', [asst('Just a statement.')]), null, 'no question to hand back');
});

test('passive answer (N37): any question counts, and the loop-14 quote gets the propose line', () => {
  const asst = content => ({ role: 'assistant', content });
  // The loop-14 quote: "Got it.\n\nShall I sketch the next scene?" was asked again after "Your call - suggest one and I'll confirm."
  assert.equal(passiveQuestion("Your call - suggest one and I'll confirm.", [asst('Got it.\n\nShall I sketch the next scene?')]), 'Shall I sketch the next scene?');
  assert.equal(passiveQuestion('You decide.', [asst('Which look do you want for Evan?')]), 'Which look do you want for Evan?');
});

test('passive answer (N35): the reply to "your call" gets the propose line once, and the stored reply does not ask the opening question again', async () => {
  const store = createMemoryStore();
  const ctx = { ...mkCtx(store), sa: async (name, args) => (name === 'story_atom_projects' && args.action === 'open' ? ok({ time_points: 0 }) : ok({})), activeBuild: async () => null };
  await store.appendChat('u1', P, [{ role: 'assistant', content: 'The docks come next. ' + OPENING_QUESTION, at: new Date().toISOString() }]);
  const line = `The person asked you to choose: propose one concrete option for ${OPENING_QUESTION} and ask them to confirm it.`;
  const sent = [];
  const callModel = async ({ messages }) => { sent.push(messages); return { text: 'The storm breaking over the cliff at dawn. Shall we go with that?', calls: [], usage: {} }; };
  await runChatTurn({ person, project: P, text: "Your call - suggest one and I'll confirm.", store, ctx, callModel, model: 'm', questionGuard: true });
  assert.equal(sent[0].filter(m => m.content === line).length, 1);
  const stored = (await store.readChat('u1', P)).filter(e => e.role === 'assistant').at(-1).content;
  assert.doesNotMatch(stored, /Shall I sketch the opening moment next\?/);
  // The next message is a real answer: no propose line.
  await runChatTurn({ person, project: P, text: 'The docks at night, in the rain.', store, ctx, callModel, model: 'm', questionGuard: true });
  assert.equal(sent[1].filter(m => m.content === line).length, 0);
});

test('fallback question (N35): a reply that repeats a question the chat already asked has it taken out, and the next gap question is asked', async () => {
  const store = createMemoryStore();
  const ctx = { ...mkCtx(store), sa: async (name, args) => (name === 'story_atom_projects' && args.action === 'open' ? ok({ time_points: 0 }) : ok({})), activeBuild: async () => null };
  await store.appendChat('u1', P, [{ role: 'assistant', content: OPENING_QUESTION, at: new Date().toISOString() }, { role: 'user', content: 'Calm and slow.', at: new Date().toISOString() }]);
  const callModel = async ({ messages }) => (String(messages[0].content).startsWith('Rewrite the reply') ? { text: '', calls: [], usage: {} } : { text: 'Good. ' + OPENING_QUESTION, calls: [], usage: {} });
  await runChatTurn({ person, project: P, text: 'Keep going.', store, ctx, callModel, model: 'm', questionGuard: true });
  const said = (await store.readChat('u1', P)).filter(e => e.role === 'assistant').at(-1).content;
  assert.equal(said, 'Good.\n\n' + PLACE_QUESTION);
});

test('passive answer (N37): a reply that asks the same question again after "your call" asks to confirm its proposal instead, with no model call', async () => {
  const store = createMemoryStore();
  const ctx = { ...mkCtx(store), sa: async (name, args) => (name === 'story_atom_projects' && args.action === 'open' ? ok({ time_points: 0 }) : ok({})), activeBuild: async () => null };
  await store.appendChat('u1', P, [{ role: 'assistant', content: 'Got it.\n\nShall I sketch the next scene?', at: new Date().toISOString() }]);
  const sent = [];
  const callModel = async ({ messages }) => { sent.push(messages); return { text: 'The docks at dawn, with fog. Shall I sketch the next scene?', calls: [], usage: {} }; };
  await runChatTurn({ person, project: P, text: "Your call - suggest one and I'll confirm.", store, ctx, callModel, model: 'm', questionGuard: true });
  assert.equal(sent.length, 1, 'the fix is local: one model call only');
  const said = (await store.readChat('u1', P)).filter(e => e.role === 'assistant').at(-1).content;
  // N60: the proposal names its option ("the opening scene"), never "that".
  assert.equal(said, "The docks at dawn, with fog. I'd go with the opening scene. Shall we go with the opening scene?");
});

test('runChatTurn: held notes are presented as settled before each model call, never persisted, absent when none', async () => {
  const store = createMemoryStore();
  await store.appendChat('u1', P, [{ role: 'assistant', content: 'What is Julie like?' }]);
  await store.writeHeld('u1', P, [{ id: 'held_1', name: 'Julie', fields: { appearance: 'seventeen, thin' }, text: '', at: 'x' }]);
  const seen = [];
  const script = [
    { text: 'Noted.', calls: [], usage: {} },
  ];
  await runChatTurn({ person, project: P, text: 'Julie is seventeen.', store, ctx: mkCtx(store), callModel: async ({ messages }) => { seen.push(messages); return script.shift(); }, model: 'm' });
  const settled = seen[0].filter(m => m.role === 'system' && m.content.startsWith('Already answered in this chat - do not ask again:'));
  assert.equal(settled.length, 1);
  assert.match(settled[0].content, /Julie: appearance: seventeen, thin/);
  const entries = await store.readChat('u1', P);
  assert.ok(entries.every(e => !String(e.content ?? '').includes('Already answered in this chat')));

  // A project with no held notes and no answered question: no extra message at all.
  const other = 'project_other';
  const seen2 = [];
  await runChatTurn({ person, project: other, text: 'Hello.', store, ctx: mkCtx(store), callModel: async ({ messages }) => { seen2.push(messages); return { text: 'Hi.', calls: [], usage: {} }; }, model: 'm' });
  assert.ok(seen2[0].every(m => !String(m.content).includes('Already answered in this chat')), 'no held notes and no answered question: no message');
});

// N17: a save or a making choice is claimed only when a write tool succeeded in the turn; the live quotes of loop 5 are caught.
for (const quote of [
  'The look is in. I\'ll lock that grainy 90s film feel. That look isn\'t saved yet.',
  'Julie\'s look is already in: seventeen, thin, dark hair.',
  'We\'re making a storyboard.',
]) {
  test(`N17 claim: "${quote.slice(0, 40)}..." with no write this turn is an unsaved claim`, () => {
    assert.equal(unsavedClaim(quote, { makingSet: false }), true);
  });
}
test('N17 claim: "We\'re making a storyboard." is not a claim once the project has a making', () => {
  assert.equal(unsavedClaim('We\'re making a storyboard.', { makingSet: true }), false);
});
test('N17 claim: a write that succeeded in the turn backs the claims (true-claim cases)', () => {
  assert.equal(unsavedClaim('The look is in. Julie\'s look is already in: seventeen.', { wrote: true }), false);
  assert.equal(unsavedClaim('We\'re making a storyboard.', { wrote: true, makingSet: false }), false);
});
test('N17 claim: negated sentences and "is in" about a person are not claims', () => {
  assert.equal(unsavedClaim('That look isn\'t saved yet.'), false);
  assert.equal(unsavedClaim('Julie\'s look is not saved yet.'), false);
  assert.equal(unsavedClaim('Aunt Mary is in her sixties.'), false);
  assert.equal(unsavedClaim('Which one is in the kitchen?'), false);
});
test('N17 claim local fix: a save becomes "noted for your story, not saved yet"; a making sentence is dropped', () => {
  assert.equal(localClaims('The look is in. Which look fits Julie?'), 'The look is noted for your story, not saved yet. Which look fits Julie?');
  assert.equal(localClaims('Julie\'s look is already in: seventeen.'), 'Julie\'s look is noted for your story, not saved yet: seventeen.');
  assert.equal(localClaims('Done. We\'re making a storyboard. Which look?', { makingSet: false }), 'Done. Which look?');
  assert.equal(localClaims('We\'re making a storyboard. Which look?', { makingSet: true }), 'We\'re making a storyboard. Which look?');
  assert.equal(localClaims('Julie is noted. Which look?'), 'Julie is noted. Which look?');
});
test('N17 claim: a read is not a write (lookups and list/open actions back nothing)', () => {
  assert.equal(readOnlyCall('graph_find', '{}'), true);
  assert.equal(readOnlyCall('projects', '{"action":"list"}'), true);
  assert.equal(readOnlyCall('projects', '{"action":"making"}'), false);
  assert.equal(readOnlyCall('states', '{"action":"set"}'), false);
});

// N17 word map: "cover check" and "the build" are story words, locally and in the rewrite (WORDS_RE).
test('N17 word map: "cover check" and "the build" become story words', () => {
  assert.equal(localWords('The cover check did not finish either.'), 'The cover did not finish either.');
  assert.equal(localWords('Whether the build has finished, we can keep going on looks.'), 'Whether your story is ready, we can keep going on looks.');
  assert.equal(localWords('The build is running.'), 'Your story is running.');
  assert.equal(localWords('Run a cover check first.'), 'Run a cover first.');
  for (const t of ['The cover check did not finish either.', 'the build is running']) assert.ok(WORDS_RE.test(t), t);
  for (const t of ['The cover did not finish either.', 'Your story is running.', 'I\'ll check whether your story is ready.']) assert.ok(!WORDS_RE.test(t), t);
});

// N17 turn guards: a claim is fixed in the final reply; a true claim costs no call; a guard retry's reply is fixed too.
test('N17 claim: a final reply that says the look is in, with no write, is fixed locally when the rewrite still says it', async () => {
  const store = createMemoryStore();
  const seen = [];
  const reply = 'The look is in. Which look fits Julie?';
  const script = [{ text: reply, calls: [], usage: {} }, { text: reply, calls: [], usage: {} }];
  await runChatTurn({ person, project: P, text: 'grainy 90s film', store, ctx: mkCtx(store), callModel: async ({ messages }) => { seen.push(messages); return script.shift(); }, model: 'm', questionGuard: true });
  assert.equal(seen.length, 2, 'one rewrite call');
  assert.equal((await store.readChat('u1', P)).filter(e => e.role === 'assistant').at(-1).content, 'The look is noted for your story, not saved yet. Which look fits Julie?');
});
test('N17 claim: a making said after a successful write in the turn costs no extra call and is kept', async () => {
  const store = createMemoryStore();
  let calls = 0;
  const script = [
    { text: 'Setting it.', calls: [toolCall('c1', 'projects', { action: 'making', project_id: P, making: 'storyboard' })], usage: {} },
    { text: 'We\'re making a storyboard. Which look fits Julie?', calls: [], usage: {} },
  ];
  await runChatTurn({ person, project: P, text: 'a storyboard', store, ctx: mkCtx(store), callModel: async () => { calls++; return script.shift(); }, model: 'm', questionGuard: true });
  assert.equal(calls, 2, 'the tool call and the reply, no guard call');
  assert.equal((await store.readChat('u1', P)).filter(e => e.role === 'tool').at(-1).ok, true, 'the making write succeeded');
  assert.equal((await store.readChat('u1', P)).filter(e => e.role === 'assistant').at(-1).content, 'We\'re making a storyboard. Which look fits Julie?');
});
test('N17 opener (B1 text): a stale-Approve reply with three questions, followed by a guard retry, is stored with one question and no Approve line', async () => {
  const store = createMemoryStore();
  let running = false;
  const ctx = { ...mkCtx(store), activeBuild: async () => ({ project: P, status: running ? 'running' : 'awaiting_approval' }) };
  const b1 = 'Your story is ready. Press Approve on the card to build it. Which tone should the pictures carry? Which of those is closest? Which of those should the pictures follow?';
  const script = [
    { text: 'Let me look.', calls: [toolCall('c1', 'projects', { action: 'list' })], usage: {} },
    { text: b1, calls: [], usage: {} },
    { text: 'Your story is ready. Which look fits Julie?', calls: [], usage: {} },
  ];
  const callModel = async () => { if (script.length === 2) running = true; return script.shift(); };
  await runChatTurn({ person, project: P, text: 'here is my script', store, ctx, callModel, model: 'm', questionGuard: true });
  // The stale-Approve reply is withdrawn when the guard retries (N20): the store holds the retry's reply only.
  const stored = (await store.readChat('u1', P)).filter(e => e.role === 'assistant');
  assert.equal(stored.length, 2, JSON.stringify(stored));
  assert.equal(stored[1].content, 'Which look fits Julie?');
  assert.ok(oneQuestion(stored[1].content));
  assert.ok(!APPROVE_TELL_RE.test(stored[1].content));
});

test('forward question: the phases after the cover in order (cast looks, places, storyboard), each while it is open', () => {
  const asst = content => ({ role: 'assistant', content });
  const PLACE_ANSWERED = [asst(PLACE_QUESTION), { role: 'user', content: 'The docks at night.' }];
  const JULIE = { name: 'Julie', fields: { appearance: 'tall' } };
  const fin = { finished: true, making: 'storyboard' };
  // Looks open, places answered: the cast step.
  assert.equal(fallbackQuestion({ ...fin, entries: PLACE_ANSWERED }), CAST_FORWARD);
  // Looks answered, places open: the places step.
  assert.equal(fallbackQuestion({ ...fin, held: [JULIE] }), WORLD_FORWARD);
  // Both answered: the storyboard step, worded for the making.
  assert.equal(fallbackQuestion({ ...fin, held: [JULIE], entries: PLACE_ANSWERED }), FORWARD_QUESTION.storyboard);
  assert.equal(fallbackQuestion({ ...fin, making: 'video', held: [JULIE], entries: PLACE_ANSWERED }), FORWARD_QUESTION.video);
  // The previous reply already asked the cast step: it is not asked again, the opening question follows.
  assert.equal(fallbackQuestion({ ...fin, entries: [...PLACE_ANSWERED, asst(CAST_FORWARD)] }), OPENING_QUESTION);
  // After a yes to a step, that step is not offered again: the next open one, or the opening question when none is left.
  assert.equal(fallbackQuestion({ ...fin, after: 'cast_looks' }), WORLD_FORWARD);
  assert.equal(fallbackQuestion({ ...fin, held: [JULIE], after: 'storyboard' }), WORLD_FORWARD);
  assert.equal(fallbackQuestion({ ...fin, held: [JULIE], entries: PLACE_ANSWERED, after: 'storyboard' }), OPENING_QUESTION);
});

test('forward step: the step a reply asks is read from its last question; a repeat of the yes step is taken out of the reply', () => {
  assert.equal(forwardStep('Good. ' + CAST_FORWARD), 'cast_looks');
  assert.equal(forwardStep('Noted.\n\n' + WORLD_FORWARD), 'world');
  for (const q of Object.values(FORWARD_QUESTION)) assert.equal(forwardStep('Done.\n\n' + q), 'storyboard');
  assert.equal(forwardStep('What next?'), null);
  assert.equal(forwardStep(CAST_FORWARD + ' Anything else?'), null);
  assert.equal(dropForward('Starting now. ' + CAST_FORWARD, 'cast_looks'), 'Starting now.');
  assert.equal(dropForward('Starting now.', 'cast_looks'), 'Starting now.');
  assert.equal(dropForward(WORLD_FORWARD, 'cast_looks'), WORLD_FORWARD, 'another step\'s question is kept');
});

// A finished storyboard project with Julie's look and the docks' place held: the forward state (cast and places closed).
async function forwardStore() {
  const store = createMemoryStore();
  await store.setProject('u1', P, { making: 'storyboard' });
  await store.writeHeld('u1', P, [
    { id: 'held_11', name: 'Julie', fields: { appearance: 'tall' }, text: '', at: 'x' },
    { id: 'held_12', name: 'Docks', fields: { lighting: 'night' }, text: '', at: 'x' },
  ]);
  const ctx = {
    ...mkCtx(store),
    sa: async (name, args) => (name === 'story_atom_projects' && args.action === 'open' ? ok({ time_points: 834, living_stage_complete: true }) : ok({})),
    activeBuild: async () => null,
  };
  return { store, ctx };
}

test('a yes to the forward question starts that step: the line is in each model call, the stored reply does not ask it again', async () => {
  const { store, ctx } = await forwardStore();
  const seen = [];
  const replies = [
    { text: 'Your story is finished.', calls: [], usage: {} },
    // The model repeats the question it was asked: that sentence is taken out of the reply.
    { text: 'Starting the storyboard now. ' + FORWARD_QUESTION.storyboard, calls: [], usage: {} },
  ];
  const callModel = async ({ messages }) => {
    if (String(messages[0].content).startsWith('Rewrite the reply')) return { text: '', calls: [], usage: {} };
    seen.push(messages);
    return replies.shift();
  };
  await runChatTurn({ person, project: P, text: 'Hi, where are we?', store, ctx, callModel, model: 'm', questionGuard: true });
  const first = await store.readChat('u1', P);
  assert.equal(first.at(-1).content, 'Your story is finished.\n\n' + FORWARD_QUESTION.storyboard);
  assert.equal(first.at(-1).forward, 'storyboard', 'the stored reply records the step it offered');
  const LINE = 'The person said yes to storyboard: start it now';
  assert.ok(seen[0].every(m => !String(m.content).startsWith(LINE)), 'no yes, no line');

  await runChatTurn({ person, project: P, text: 'Yes, go ahead.', store, ctx, callModel, model: 'm', questionGuard: true });
  const line = seen[1].filter(m => m.role === 'system' && String(m.content).startsWith(LINE));
  assert.equal(line.length, 1, 'the context line is in the model call');
  assert.match(line[0].content, /storyboard -> build-storyboard\), do not ask the same question again\.$/);
  const last = (await store.readChat('u1', P)).at(-1);
  // No tool ran the storyboard in this turn, so its "Starting ..." claim is dropped (N47, A13); the forward question is not repeated.
  // N65 (item 1): once the storyboard is accepted, the next question is the first production step (the script's first scene), not the opening.
  assert.equal(last.content, 'Shall we start the first frame with Docks?', 'the reply asks the first production step; the forward question is not repeated');
  assert.equal(last.forward, undefined);
});

test('a person message that is not a yes gets no step line', async () => {
  const { store, ctx } = await forwardStore();
  const seen = [];
  const replies = [{ text: 'Your story is finished.', calls: [], usage: {} }, { text: 'Noted, the docks are wet.', calls: [], usage: {} }];
  const callModel = async ({ messages }) => {
    if (String(messages[0].content).startsWith('Rewrite the reply')) return { text: '', calls: [], usage: {} };
    seen.push(messages);
    return replies.shift();
  };
  await runChatTurn({ person, project: P, text: 'Hi, where are we?', store, ctx, callModel, model: 'm', questionGuard: true });
  await runChatTurn({ person, project: P, text: 'The docks are wet.', store, ctx, callModel, model: 'm', questionGuard: true });
  assert.ok(seen[1].every(m => !String(m.content).includes('The person said yes to')), 'not a yes: no line');
});

test('accepted steps: the storyboard waits for the cast looks and the places; each accepted step moves the picker on', () => {
  const accept = step => ({ role: 'user', content: 'Yes, go ahead.', accepted: step });
  const fin = { finished: true, making: 'storyboard', held: [], entries: [] };
  assert.equal(forwardState(fin).phases[2].ready, false, 'the storyboard is not ready with both gaps open');
  assert.equal(fallbackQuestion(fin), CAST_FORWARD);
  assert.equal(fallbackQuestion({ ...fin, entries: [accept('cast_looks')] }), WORLD_FORWARD);
  // Only places accepted: the storyboard still waits for the cast looks.
  assert.equal(fallbackQuestion({ ...fin, entries: [accept('world')] }), CAST_FORWARD);
  assert.equal(fallbackQuestion({ ...fin, entries: [accept('cast_looks'), accept('world')] }), FORWARD_QUESTION.storyboard);
  assert.deepEqual(acceptedSteps([accept('world'), accept('world'), { role: 'user', content: 'Hi' }]), ['world']);
});

test('accepted steps: a yes to the storyboard starts it once; the storyboard is not offered again in that chat', async () => {
  const { store, ctx } = await forwardStore();
  const replies = [
    { text: 'Your story is finished.', calls: [], usage: {} },
    { text: 'Starting the storyboard now.', calls: [], usage: {} },
    { text: 'Noted, the docks are wet.', calls: [], usage: {} },
  ];
  const callModel = async ({ messages }) => {
    if (String(messages[0].content).startsWith('Rewrite the reply')) return { text: '', calls: [], usage: {} };
    return replies.shift();
  };
  await runChatTurn({ person, project: P, text: 'Hi, where are we?', store, ctx, callModel, model: 'm', questionGuard: true });
  await runChatTurn({ person, project: P, text: 'Yes, go ahead.', store, ctx, callModel, model: 'm', questionGuard: true });
  const yes = (await store.readChat('u1', P)).find(e => e.role === 'user' && e.content === 'Yes, go ahead.');
  assert.equal(yes.accepted, 'storyboard', 'the yes is kept as the accepted step');
  await runChatTurn({ person, project: P, text: 'The docks are wet.', store, ctx, callModel, model: 'm', questionGuard: true });
  const last = (await store.readChat('u1', P)).at(-1);
  assert.ok(!last.content.includes(FORWARD_QUESTION.storyboard), 'the accepted storyboard is not offered again');
  assert.equal(last.forward, undefined);
});

test('accepted steps: a yes to a step that is not ready names the step that comes first, and is not accepted', async () => {
  const { store, ctx } = await forwardStore();
  await store.writeHeld('u1', P, []);
  // The reply before the yes asked the storyboard step (its stored step); the cast looks are still open.
  await store.appendChat('u1', P, [{ role: 'assistant', content: 'Your story is finished. ' + FORWARD_QUESTION.storyboard, forward: 'storyboard', at: 'x' }]);
  const seen = [];
  const replies = [{ text: 'Let me check the cast.', calls: [], usage: {} }];
  const callModel = async ({ messages }) => {
    if (String(messages[0].content).startsWith('Rewrite the reply')) return { text: '', calls: [], usage: {} };
    seen.push(messages);
    return replies.shift();
  };
  await runChatTurn({ person, project: P, text: 'Yes, go ahead.', store, ctx, callModel, model: 'm', questionGuard: true });
  const line = seen[0].filter(m => m.role === 'system' && String(m.content).startsWith('The person said yes to storyboard, but'));
  assert.equal(line.length, 1, 'the context line is in the model call');
  assert.equal(line[0].content, 'The person said yes to storyboard, but storyboard needs cast looks first: offer that now (e.g. the cast pictures), do not start storyboard yet.');
  const entries = await store.readChat('u1', P);
  assert.equal(entries.find(e => e.role === 'user' && e.content === 'Yes, go ahead.').accepted, undefined, 'a step that did not start is not accepted');
  // The look gap comes before the forward steps in the ladder, so the reply asks the look and not the storyboard.
  // N40: "Let me check the cast." is pipeline narration and is dropped; the look question is the reply.
  assert.equal(entries.at(-1).content, LOOK_QUESTION, 'the storyboard is not offered');
});

// N28 words: a line before a tool call reached the person unguarded (the word guard ran on the final reply only).
test('N28 words: "I\'ll write it in, then ask the next gap." before a tool call is fixed before it is shown or stored', async () => {
  const store = createMemoryStore();
  const sent = [];
  const replies = [
    { text: 'I\'ll write it in, then ask the next gap.', calls: [toolCall('c1', 'projects', { action: 'list' })], usage: {} },
    { text: 'Which look fits Julie?', calls: [], usage: {} },
  ];
  const callModel = async ({ messages }) => (String(messages[0].content).startsWith('Rewrite the reply') ? { text: '', calls: [], usage: {} } : replies.shift());
  await runChatTurn({ person, project: P, text: 'Julie is tall.', store, ctx: mkCtx(store), callModel, send: (e, d) => sent.push([e, d]), model: 'm', questionGuard: true });
  const line = (await store.readChat('u1', P)).find(e => e.role === 'assistant' && e.tool_calls);
  assert.equal(line.content, 'I\'ll note it, then ask the next question.');
  assert.ok(!WORDS_RE.test(line.content), line.content);
  assert.ok(sent.some(([e, d]) => e === 'replace' && d.text === line.content), 'the page swaps the streamed line');
});

// N28 said: "You said / chose / confirmed ..." is backed only by an answer or a held note in this chat.
test('N28 said: a "you said" sentence with no answer on record is unbacked; a backed one is not', () => {
  const quote = 'You said yes to Aunt Mary before.';
  assert.equal(unsaidClaim(quote), true, 'no answer in the chat');
  // The only yes on record answered a different question (NC-10 B16).
  assert.equal(unsaidClaim(quote, { pairs: [{ question: 'How old does she look?', answer: 'Yes' }] }), true);
  assert.equal(unsaidClaim(quote, { pairs: [{ question: 'Does that match Aunt Mary?', answer: 'Yes' }] }), false, 'the question named her');
  assert.equal(unsaidClaim(quote, { held: [{ name: 'Aunt Mary', fields: { appearance: 'grey hair' }, text: '' }] }), false, 'a held note with her name');
  assert.equal(unsaidClaim('You chose the comic.', { pairs: [] }), true);
  assert.equal(unsaidClaim('You chose the comic.', { pairs: [{ question: 'What are we making: a comic, a storyboard or a video?', answer: 'comic' }] }), false);
  // Not a said-claim: no verb, a negation, or no name or topic word.
  assert.equal(unsaidClaim('Aunt Mary is in her sixties.'), false);
  assert.equal(unsaidClaim('You didn\'t say yes to Aunt Mary.'), false);
  assert.equal(unsaidClaim('You said it was fine.'), false);
});
test('N28 said local fix: the unbacked sentence is left out, the others stay', () => {
  assert.equal(localSaid('Aunt Mary is tall. You said yes to Aunt Mary before. Which look fits her?'), 'Aunt Mary is tall. Which look fits her?');
});
test('N28 said: in a reply, the unbacked sentence is left out; with the answer on record it stays', async () => {
  const reply = 'You said yes to Aunt Mary before. Which look fits her?';
  for (const backed of [false, true]) {
    const store = createMemoryStore();
    if (backed) await store.appendChat('u1', P, [
      { role: 'assistant', content: 'Does that match Aunt Mary?', at: '2026-10-24T10:00:00.000Z' },
      { role: 'user', content: 'Yes', at: '2026-10-24T10:00:01.000Z' },
    ]);
    const replies = [{ text: reply, calls: [], usage: {} }];
    const callModel = async ({ messages }) => (String(messages[0].content).startsWith('Rewrite the reply') ? { text: '', calls: [], usage: {} } : replies.shift());
    await runChatTurn({ person, project: P, text: 'Hello.', store, ctx: mkCtx(store), callModel, model: 'm', questionGuard: true });
    const last = (await store.readChat('u1', P)).at(-1);
    assert.equal(last.content, backed ? reply : 'Which look fits her?', `backed ${backed}`);
  }
});

// N28 making: a making stored in this turn is the choice for the rest of the turn and the next turn: no form question follows.
test('N28 making: a storyboard stored this turn means no form question in the same reply or in the next turn', async () => {
  const store = createMemoryStore();
  const ctx = {
    ...mkCtx(store),
    sa: async (name, args) => (name === 'story_atom_projects' && args.action === 'open' ? ok({ time_points: 834, living_stage_complete: true }) : ok({ projects: [{ project_id: P, name: 'Julie Opening' }] })),
    activeBuild: async () => null,
  };
  const seen = [];
  const replies = [
    { text: '', calls: [toolCall('m1', 'projects', { action: 'making', project_id: P, making: 'storyboard' })], usage: {} },
    { text: 'A storyboard is recorded.', calls: [], usage: {} },
  ];
  const callModel = async ({ messages }) => {
    if (String(messages[0].content).startsWith('Rewrite the reply')) return { text: '', calls: [], usage: {} };
    seen.push(messages);
    return replies.shift() ?? { text: 'Noted.', calls: [], usage: {} };
  };
  await runChatTurn({ person, project: P, text: 'Storyboard.', store, ctx, callModel, model: 'm', questionGuard: true });
  // EJ: the look first (priority 0), then the form; the form part of the NOW line still leaves once the making is stored.
  // The NOW line's own words (the phase list names what we make on every turn).
  const ASK = 'Now: the story is finished; first the workspace';
  assert.ok(String(seen[0][0].content).includes(ASK), 'before the making is stored, the NOW line asks the form');
  assert.ok(seen.slice(1).every(m => !String(m[0].content).includes(ASK)), 'after it is stored, the NOW line does not');
  const stored = await store.readChat('u1', P);
  assert.equal(stored.at(-1).role, 'assistant');
  assert.ok(!stored.at(-1).content.includes(MAKING_QUESTION), stored.at(-1).content);
  assert.ok(!stored.some(e => e.role === 'assistant' && e.content.includes('What are we making')), 'no form question in the turn');
  await runChatTurn({ person, project: P, text: 'Ok.', store, ctx, callModel, model: 'm', questionGuard: true });
  assert.ok(!String(seen.at(-1)[0].content).includes(ASK), 'the next turn reads the stored making');
  assert.ok((await store.readChat('u1', P)).every(e => !String(e.content ?? '').includes('What are we making')), 'no form question later');
});

// EJ checkpoint 1: with no style reference (Story Atom has no look node), the NOW line asks for the look sketches first.
test('checkpoint 1: a finished story with no style reference gets the checkpoint line; a held reference clears it', async () => {
  const store = createMemoryStore();
  const ctx = { ...mkCtx(store), sa: async (name, args) => {
    if (name === 'story_atom_projects') return ok({ project_id: P, name: 'Julie Opening', time_points: 12, living_stage_complete: true });
    if (name === 'story_atom_find' && args.kind === 'media_style') return ok({ nodes: [] });
    return ok({});
  } };
  const seen = [];
  const callModel = async ({ messages }) => { seen.push(messages); return { text: 'Here is an idea. Does it feel right?', calls: [], usage: {} }; };
  await runChatTurn({ person, project: P, text: 'What next?', store, ctx, callModel, model: 'm' });
  assert.match(String(seen[0][0].content), /^Now: the story is finished; no style reference yet: phase 3 now \(checkpoint 1\)$/m);
  await store.writeHeld('u1', P, [{ id: 'held_1', name: 'the story look', fields: {}, text: '', style_ref: 'media_' + 'a'.repeat(32), at: 'x' }]);
  seen.length = 0;
  await runChatTurn({ person, project: P, text: 'And now?', store, ctx, callModel, model: 'm' });
  assert.doesNotMatch(String(seen[0][0].content), /no style reference yet/);
});

test('quick saves run past the tool budget: links, workspace settings, cover holds and style, detail writes, notes; not builds or sketches', async () => {
  const { isQuickSave } = await import('./chat.mjs');
  const J = o => JSON.stringify(o);
  assert.equal(isQuickSave('media', J({ action: 'link', media_id: 'm', role: 'style_ref' })), true);
  assert.equal(isQuickSave('media', J({ action: 'list' })), false);
  assert.equal(isQuickSave('workspace', J({ action: 'create', output: 'film' })), true);
  assert.equal(isQuickSave('workspace', J({ action: 'read' })), false);
  assert.equal(isQuickSave('cover', J({ action: 'style_ref', media_id: 'm' })), true);
  assert.equal(isQuickSave('cover', J({ action: 'plan' })), false);
  assert.equal(isQuickSave('fill_fields', J({ action: 'write' })), true);
  assert.equal(isQuickSave('fill_fields', J({ action: 'explore' })), false);
  assert.equal(isQuickSave('graph_note', J({ action: 'note', text: 'x' })), true);
  assert.equal(isQuickSave('build_graph', J({})), false);
  assert.equal(isQuickSave('read_skill', J({ name: 'x' })), false);
});

test('a quick save that landed backs its claim: a picture or look link, a workspace setting, a cover style', async () => {
  const { isSaveWrite } = await import('./chat.mjs');
  const J = o => JSON.stringify(o);
  assert.equal(isSaveWrite('media', J({ action: 'link', media_id: 'm', role: 'style_ref' })), true);
  assert.equal(isSaveWrite('workspace', J({ action: 'create', output: 'film' })), true);
  assert.equal(isSaveWrite('cover', J({ action: 'style_ref', media_id: 'm' })), true);
  assert.equal(isSaveWrite('media', J({ action: 'list' })), false);
  assert.equal(isSaveWrite('read_skill', J({ name: 'x' })), false);
});

test('lookDescriber reads the look picture through its Morpheus delivery link and returns one style line', async () => {
  const { lookDescriber } = await import('./chat.mjs');
  const seen = [];
  const morpheus = async (name, args) => { seen.push([name, args]); return { structuredContent: { _meta: { delivery_url: 'http://localhost:3217/dev-storage/x.png' } } }; };
  const fetchImpl = async () => ({ ok: true, headers: { get: h => (h === 'content-type' ? 'image/png' : null) }, body: (async function* () { yield new Uint8Array([1, 2, 3]); })() });
  const call = async ({ messages }) => {
    assert.match(messages[0].content, /only the visual style/);
    assert.equal(messages[1].content[1].type, 'image_url');
    assert.match(messages[1].content[1].image_url.url, /^data:image\/png;base64,/);
    return { text: '  Warm sunlit film photograph,\n visible grain, deep blue and red. ' };
  };
  const describe = lookDescriber({ call, morpheus, project: 'project_one', fetchImpl });
  assert.equal(await describe('media_' + 'a'.repeat(32)), 'Warm sunlit film photograph, visible grain, deep blue and red.');
  assert.deepEqual(seen[0], ['get_media_delivery', { project_id: 'project_one', media_id: 'media_' + 'a'.repeat(32) }]);
  // No delivery link, no call.
  const none = lookDescriber({ call: async () => { throw new Error('no call'); }, morpheus: async () => ({ structuredContent: {} }), project: 'p', fetchImpl });
  assert.equal(await none('m'), '');
});

test('a sketch claimed in words with no sketch drawn is said as a proposal', async () => {
  const { SKETCH_CLAIM_RE } = await import('./chat.mjs');
  const said = 'For the merchant, here’s a visual sketch: a middle-aged man in a neat, dark robe. Does that feel close?';
  assert.equal(said.replace(SKETCH_CLAIM_RE, 'I picture '), 'For the merchant, I picture a middle-aged man in a neat, dark robe. Does that feel close?');
  assert.equal(SKETCH_CLAIM_RE.test('Here are four sketches of the look.'), false, 'a card of sketches is not this claim');
});

test('loop 8: a graph edit the person asked for is a quick save; a skill load is not', async () => {
  const { isQuickSave } = await import('./chat.mjs');
  assert.equal(isQuickSave('skill', JSON.stringify({ action: 'run', name: 'graph-edit', input: { op: 'fold', node: 'Uncle Tom', target: 'Tom' } })), true);
  assert.equal(isQuickSave('skill', JSON.stringify({ action: 'load', name: 'graph-edit' })), false);
  assert.equal(isQuickSave('skill', JSON.stringify({ action: 'run', name: 'graph-edit', input: { request: 'combine them' } })), false);
});

test('a reply never carries its own picture or file links; a lead-in left pointing at nothing goes too', async () => {
  const { dropReplyLinks } = await import('./chat.mjs');
  const reply = 'Two pictures have come back so far. Here they are:\n\n![Preview 1](http://localhost:3217/dev-storage/Some Title//output_0.png)\n\n![Preview 2](http://localhost:3217/dev-storage/Some Title//output_0.png)\n\nShall we go on?';
  assert.equal(dropReplyLinks(reply), 'Two pictures have come back so far.\n\nShall we go on?');
  assert.equal(dropReplyLinks('See [the card](https://example.com/x) above.'), 'See the card above.');
  assert.equal(dropReplyLinks('Nothing to strip here.'), 'Nothing to strip here.');
});
