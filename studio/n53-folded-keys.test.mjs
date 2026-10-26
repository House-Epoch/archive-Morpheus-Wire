// N53: a step folded into a person turn stores its notice key on the reply that says it, so a catch-up notice for that step is skipped.
// Old data with no keys is caught by the step's plain line in the run's replies (for the build steps, the line they were stored with).
import test from 'node:test';
import assert from 'node:assert/strict';
import { NOTICE_LEAD, runChatTurn, transcript, turnGate } from './chat.mjs';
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
const reply = text => async () => ({ text, calls: [], usage: {} });
const counting = text => {
  const calls = { n: 0 };
  return { calls, callModel: async () => { calls.n++; return { text, calls: [], usage: {} }; } };
};
// The canonical part of a turn (N69) repeats the parts it supersedes, so it is not counted as a reply of its own.
const assistants = async store => (await store.readChat('u1', P)).filter(e => e.role === 'assistant' && e.content.trim() && !Array.isArray(e.supersedes));
const notice = (run, step) => ({ key: `${run}:${step}`, step });
const sendNotice = (store, gate, key, n, callModel) => runChatTurn({ person, project: P, text: '', notice: n, store, ctx: mkCtx(store), callModel, model: 'm', questionGuard: true, takeFoldedNotices: () => gate.takeFoldedNotices(key) });

test('N53: a learning step folded into a person turn stores its key; its notice is then skipped, with no new reply', async () => {
  const store = createMemoryStore();
  const gate = turnGate();
  const key = 'u1:' + P;
  gate.start(key, false);
  gate.fold(key, 'learning', 'run_7:learning');
  await runChatTurn({ person, project: P, text: 'Julie is about five.', store, ctx: mkCtx(store), callModel: reply('Which look fits Julie?'), model: 'm', questionGuard: true, takeFoldedNotices: () => gate.takeFoldedNotices(key) });
  gate.finish(key);
  const [stored] = await assistants(store);
  // EJ: the learning step has no line, so the reply is stored as the model wrote it; the key still marks the step as said.
  assert.equal(NOTICE_LEAD.learning, '');
  assert.equal(stored.content, 'Which look fits Julie?');
  assert.deepEqual(stored.notice_keys, ['run_7:learning']);
  const before = (await store.readChat('u1', P)).length;
  const { calls, callModel } = counting('Should not be said.');
  const result = await sendNotice(store, gate, key, notice('run_7', 'learning'), callModel);
  assert.equal(result.skipped, true);
  assert.equal(calls.n, 0, 'no model call for a notice already said');
  assert.equal((await store.readChat('u1', P)).length, before, 'no new entry');
});

test('N53: a catch-up of all five steps after started and relating were notices and learning was folded: only verifying and complete are answered', async () => {
  const store = createMemoryStore();
  const gate = turnGate();
  const key = 'u1:' + P;
  const run = 'run_8';
  // The run's started and relating notices are answered as their own turns.
  await sendNotice(store, gate, key, notice(run, 'started'), reply('Which look fits Julie?'));
  await sendNotice(store, gate, key, notice(run, 'relating'), reply('Which look fits Julie?'));
  // The learning step turns green while a person turn runs: it is folded in, and that turn says it.
  gate.start(key, false);
  gate.fold(key, 'learning', `${run}:learning`);
  await runChatTurn({ person, project: P, text: 'Julie is about five.', store, ctx: mkCtx(store), callModel: reply('Which look fits Julie?'), model: 'm', questionGuard: true, takeFoldedNotices: () => gate.takeFoldedNotices(key) });
  gate.finish(key);
  const before = (await assistants(store)).length;
  const { calls, callModel } = counting('Which look fits Julie?');
  const steps = ['started', 'learning', 'relating', 'verifying', 'complete'];
  const results = [];
  for (const step of steps) results.push(await sendNotice(store, gate, key, notice(run, step), callModel));
  assert.deepEqual(results.map(r => r.skipped === true), [true, true, true, false, false]);
  assert.equal(calls.n, 2, 'verifying and complete are the only steps answered');
  const texts = (await assistants(store)).slice(before).map(e => e.content);
  assert.equal(texts.length, 2);
  // The verifying step has no line (EJ); the complete step keeps its own.
  assert.doesNotMatch(texts[0], /\bstep is done\b/i, texts[0]);
  assert.ok(texts[1].startsWith(NOTICE_LEAD.complete), texts[1]);
});

// Old data (stored before EJ's rule, with no keys) still holds the build steps' old lines: they still count as said for their run.
test('N53: old data with no notice keys: a notice whose old line the run already states after its started notice is skipped', async () => {
  const store = createMemoryStore();
  const gate = turnGate();
  const key = 'u1:' + P;
  await store.appendChat('u1', P, [
    { role: 'user', notice: true, notice_key: 'run_9:started', content: 'The build has started.', at: new Date().toISOString() },
    { role: 'assistant', content: NOTICE_LEAD.started + ' Which look fits Julie?', at: new Date().toISOString() },
    { role: 'user', content: 'Julie is about five.', at: new Date().toISOString() },
    { role: 'assistant', content: 'The first step is done. Which look fits Julie?', at: new Date().toISOString() },
  ]);
  const { calls, callModel } = counting('Should not be said.');
  const result = await sendNotice(store, gate, key, notice('run_9', 'learning'), callModel);
  assert.equal(result.skipped, true);
  assert.equal(calls.n, 0);
  // A step the run does not state yet is still answered.
  const next = await sendNotice(store, gate, key, notice('run_9', 'relating'), counting('Which look fits Julie?').callModel);
  assert.notEqual(next.skipped, true);
});

test('N53: a line in a reply of an earlier run does not skip this run\'s notice', async () => {
  const store = createMemoryStore();
  const gate = turnGate();
  const key = 'u1:' + P;
  await store.appendChat('u1', P, [
    { role: 'user', notice: true, notice_key: 'run_old:started', content: 'The build has started.', at: new Date().toISOString() },
    { role: 'assistant', content: 'The first step is done. Which look fits Julie?', at: new Date().toISOString() },
    { role: 'user', notice: true, notice_key: 'run_new:started', content: 'The build has started.', at: new Date().toISOString() },
  ]);
  const { calls, callModel } = counting('Which look fits Julie?');
  const result = await sendNotice(store, gate, key, notice('run_new', 'learning'), callModel);
  assert.notEqual(result.skipped, true);
  assert.equal(calls.n, 1);
});

test('N53: transcript() shows the same messages with notice_keys stored as without', () => {
  const base = [
    { role: 'user', content: 'Julie is about five.', at: 't0' },
    { role: 'assistant', content: 'Which look fits Julie?', at: 't1' },
  ];
  const withKeys = [base[0], { ...base[1], notice_keys: ['run_7:learning'] }];
  assert.deepEqual(transcript(withKeys), transcript(base));
});
