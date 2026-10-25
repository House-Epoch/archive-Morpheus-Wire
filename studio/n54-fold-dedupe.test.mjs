// N54: a folded catch-up step that is already said for its run is dropped, so a reply that folds it does not restate it.
// A folded step not yet said is still said once.
import test from 'node:test';
import assert from 'node:assert/strict';
import { NOTICE_LEAD, admitTurn, runChatTurn, turnGate } from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_n54_fold';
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
const assistants = async store => (await store.readChat('u1', P)).filter(e => e.role === 'assistant' && e.content.trim());
const notice = (run, step) => ({ key: `${run}:${step}`, step });
const sendNotice = (store, gate, key, n, callModel) => runChatTurn({ person, project: P, text: '', notice: n, store, ctx: mkCtx(store), callModel, model: 'm', questionGuard: true, takeFoldedNotices: () => gate.takeFoldedNotices(key) });
const fold = (gate, key, n) => admitTurn({ gate, busy: new Map(), key, notice: n });

test('N54: the CN53 sequence: started and learning are said, then folded into the relating turn; the reply says only relating', async () => {
  const store = createMemoryStore();
  const gate = turnGate();
  const key = 'u1:' + P;
  const run = 'run_c';
  await sendNotice(store, gate, key, notice(run, 'started'), reply('Which look fits Julie?'));
  await sendNotice(store, gate, key, notice(run, 'learning'), reply('Which look fits Julie?'));
  // A turn runs; the catch-up started and learning notices arrive and are folded into it, then the relating notice is answered.
  gate.start(key, true);
  assert.equal(fold(gate, key, notice(run, 'started')).state, 'fold');
  assert.equal(fold(gate, key, notice(run, 'learning')).state, 'fold');
  const before = (await assistants(store)).length;
  const result = await sendNotice(store, gate, key, notice(run, 'relating'), reply('The second step is done. Who should we picture first?'));
  gate.finish(key);
  assert.notEqual(result.skipped, true);
  // Only the relating line and one question: the started and learning lines are already said, so neither is restated.
  const texts = (await assistants(store)).slice(before).map(e => e.content);
  assert.equal(texts.length, 1);
  assert.match(texts[0], /^The second step is done\. [^?]+\?$/, texts[0]);
});

test('N54: a folded step not yet said is still said once, by the notice turn that folds it', async () => {
  const store = createMemoryStore();
  const gate = turnGate();
  const key = 'u1:' + P;
  const run = 'run_d';
  gate.start(key, true);
  assert.equal(fold(gate, key, notice(run, 'learning')).state, 'fold');
  const result = await sendNotice(store, gate, key, notice(run, 'relating'), reply('The second step is done. Which place should we picture first?'));
  gate.finish(key);
  assert.notEqual(result.skipped, true);
  const [stored] = await assistants(store);
  assert.equal(stored.content, NOTICE_LEAD.learning + ' ' + NOTICE_LEAD.relating + ' Which place should we picture first?');
});

test('N54: a person turn that folds a step already said does not restate its line', async () => {
  const store = createMemoryStore();
  const gate = turnGate();
  const key = 'u1:' + P;
  await sendNotice(store, gate, key, notice('run_e', 'learning'), reply('Which look fits Julie?'));
  gate.start(key, false);
  assert.equal(fold(gate, key, notice('run_e', 'learning')).state, 'fold');
  await runChatTurn({ person, project: P, text: 'Julie is about five.', store, ctx: mkCtx(store), callModel: reply('Is Julie five or six?'), model: 'm', questionGuard: true, takeFoldedNotices: () => gate.takeFoldedNotices(key) });
  gate.finish(key);
  const [, personReply] = await assistants(store);
  assert.equal(personReply.content, 'Is Julie five or six?');
  assert.equal(personReply.notice_keys, undefined, 'a step not folded in is not stored as folded');
});
