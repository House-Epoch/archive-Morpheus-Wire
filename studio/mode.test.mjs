import assert from 'node:assert/strict';
import test from 'node:test';

import { FINAL_REPLY, FINAL_REPLY_MAKE, SYSTEM, runChatTurn } from './chat.mjs';
import { createMemoryStore } from './store.mjs';
import { MODES, modeBudgets, readMode, writeMode } from './mode.mjs';

// Phase 7 (Morpheus Wire plan): one agent, two modes. These are the plan's scripted
// conversations: one per mode, showing the behavior difference, plus a mid-conversation flip.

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
const listRound = n => ({ text: 'Working.', calls: [toolCall('c' + n, 'projects', { action: 'list' })], usage: {} });

test('mode: persists on the project record, defaults to build, rejects a bad mode', async () => {
  const store = createMemoryStore();
  assert.deepEqual(MODES, ['build', 'make']);
  assert.equal(await readMode(store, 'u1', P), 'build');
  await writeMode(store, 'u1', P, 'make');
  assert.equal(await readMode(store, 'u1', P), 'make');
  assert.equal((await store.getProjects('u1'))[P].mode, 'make');
  await writeMode(store, 'u1', P, 'build');
  assert.equal(await readMode(store, 'u1', P), 'build');
  await assert.rejects(() => writeMode(store, 'u1', P, 'sideways'), /invalid_mode/);
  await assert.rejects(() => store.setProject('u1', P, { mode: 'sideways' }), /invalid_mode/);
});

test('mode: budgets — build keeps the shipped constants, make is sized for an autonomous run', () => {
  const build = modeBudgets('build');
  assert.equal(build.deadlineMs, 40000);
  assert.equal(build.maxToolRounds, 3);
  const make = modeBudgets('make');
  assert.ok(make.deadlineMs > build.deadlineMs * 5, 'make deadline is a run budget, not a reply budget');
  assert.ok(make.maxToolRounds >= 12, 'make rounds cover a whole flow of tool calls');
  assert.ok(make.toolBudgetMs < make.deadlineMs);
});

test('mode: the system prompt branches — Socratic build vs delegated make', () => {
  const build = SYSTEM(P, [], '', { mode: 'build' });
  assert.match(build, /BUILD WITH ME/);
  assert.match(build, /set_mode/);
  assert.ok(!/JUST MAKE IT\. The person asked/.test(build));
  const make = SYSTEM(P, [], '', { mode: 'make' });
  assert.match(make, /JUST MAKE IT/);
  assert.match(make, /Approvals are delegated to you in this mode/);
  assert.match(make, /Never end a reply with a question/);
  assert.match(FINAL_REPLY, /exactly one specific question/);
  assert.match(FINAL_REPLY_MAKE, /Do not end with a question/);
});

test('conversation, build-with-me: stepwise — the tool rounds stop at the cap and the reply asks', async () => {
  const store = createMemoryStore();
  const seen = [];
  const script = [listRound(1), listRound(2), listRound(3), { text: 'I found your projects. Shall we set the workspace next?', calls: [], usage: {} }, listRound(5)];
  const callModel = async ({ messages, tools }) => { seen.push({ messages, tools }); return script.shift(); };
  const logs = [];
  const base = { person, project: P, store, ctx: mkCtx(store), callModel, model: 'm', log: e => logs.push(e) };
  await runChatTurn({ ...base, text: 'Start my story.' });
  const entries = await store.readChat('u1', P);
  const toolRows = entries.filter(e => e.role === 'tool');
  assert.equal(toolRows.length, 3, 'build mode stops taking new tool calls after 3 rounds');
  const budget = logs.filter(e => e.event === 'turn_budget');
  assert.equal(budget.length, 1, 'the cut-off leaves one counts-only budget receipt, never a silent stop');
  assert.deepEqual([budget[0].reason, budget[0].tool_rounds, budget[0].max_tool_rounds, budget[0].mode], ['rounds', 3, 3, 'build']);
  assert.equal(script.length, 1, 'the fifth scripted step never ran');
  assert.match(seen[0].messages[0].content, /BUILD WITH ME/);
  const last = entries.filter(e => e.role === 'assistant').at(-1);
  assert.match(last.content, /Shall we set the workspace next\?/);
  assert.equal(await readMode(store, 'u1', P), 'build', 'no flip was asked for, none happened');
});

test('conversation, just-make-it: end-to-end — rounds past the old cap run in one turn, reply reports', async () => {
  const store = createMemoryStore();
  await store.setProject('u1', P, { mode: 'make' });
  const seen = [];
  const script = [listRound(1), listRound(2), listRound(3), listRound(4), listRound(5),
    { text: 'Made: the workspace is set and the cast pictures are saved. The storyboard runs next.', calls: [], usage: {} }];
  const callModel = async ({ messages, tools }) => { seen.push({ messages, tools }); return script.shift(); };
  const base = { person, project: P, store, ctx: mkCtx(store), callModel, model: 'm' };
  await runChatTurn({ ...base, text: 'Just make it.' });
  const entries = await store.readChat('u1', P);
  const toolRows = entries.filter(e => e.role === 'tool');
  assert.equal(toolRows.length, 5, 'make mode runs the whole chain in one turn (the build cap is 3)');
  assert.equal(script.length, 0, 'every scripted step ran');
  assert.match(seen[0].messages[0].content, /JUST MAKE IT/);
  const last = entries.filter(e => e.role === 'assistant').at(-1);
  assert.match(last.content, /Made:/);
  assert.ok(!last.content.trim().endsWith('?'), 'a make reply reports; it does not end with a question');
});

test('conversation, flip mid-conversation: set_mode persists and the next turn runs in the new mode', async () => {
  const store = createMemoryStore();
  const seen = [];
  const script = [
    { text: 'On it.', calls: [toolCall('m1', 'set_mode', { mode: 'make' })], usage: {} },
    { text: 'Done — just making it from here. The first steps are saved.', calls: [], usage: {} },
  ];
  const callModel = async ({ messages, tools }) => { seen.push({ messages, tools }); return script.shift(); };
  const base = { person, project: P, store, ctx: mkCtx(store), callModel, model: 'm' };
  await runChatTurn({ ...base, text: 'Stop asking me — just make it.' });
  assert.equal((await store.getProjects('u1'))[P].mode, 'make', 'the flip is on the project record');
  assert.match(seen[0].messages[0].content, /BUILD WITH ME/, 'the turn started in build mode');
  assert.match(seen[1].messages[0].content, /JUST MAKE IT/, 'the very next call of the same turn already runs in make mode');
  // A later turn starts in the flipped mode, with its budgets.
  const seen2 = [];
  const script2 = [listRound(1), listRound(2), listRound(3), listRound(4), { text: 'Made: everything is saved.', calls: [], usage: {} }];
  const callModel2 = async ({ messages, tools }) => { seen2.push({ messages, tools }); return script2.shift(); };
  await runChatTurn({ ...base, callModel: callModel2, text: 'Keep going.' });
  assert.match(seen2[0].messages[0].content, /JUST MAKE IT/);
  const entries = await store.readChat('u1', P);
  assert.equal(entries.filter(e => e.role === 'tool').length, 5, 'the flipped mode persists across turns (1 set_mode + 4 list rounds)');
});
