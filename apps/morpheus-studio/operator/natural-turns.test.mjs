// N19: a timed-out turn still sounds natural (no time or saving talk), the loop-6 phrases are story words, and one reply per moment:
// a build step that finishes during a person turn is folded into that turn, and a person message waits for a running notice turn.
import test, { mock } from 'node:test';
import assert from 'node:assert/strict';
import { TIMEOUT_LEAD, WORDS_RE, oneQuestion, runChatTurn, turnGate, unsavedNote, answeredNote, NOTICE_WAIT_MS } from './chat.mjs';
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
const flush = () => new Promise(resolve => setImmediate(resolve));

test('unsavedNote: only the reply right before the next person turn carries the answer; a second person turn drops it', () => {
  const entries = [
    { role: 'user', content: 'About five minutes.' },
    { role: 'assistant', content: 'Got it.', unsaved: 'About five minutes.' },
    { role: 'user', content: 'Julie is seven.' },
  ];
  assert.match(unsavedNote(entries), /Not saved yet - save it first this turn: "About five minutes\."/);
  assert.match(answeredNote([], entries), /Not saved yet/);
  assert.equal(unsavedNote([...entries, { role: 'assistant', content: 'Which look?' }, { role: 'user', content: 'Blue.' }]), '');
  // A build notice between the two does not count as a person turn.
  assert.match(unsavedNote([entries[0], entries[1], { role: 'user', notice: true, content: 'notice' }, entries[2]]), /Not saved yet/);
  assert.equal(unsavedNote([{ role: 'assistant', content: 'Which look?' }]), '');
});

test('turnGate: a step folds into a running person turn and is taken once; a notice turn is awaited by a person message', async () => {
  const gate = turnGate();
  gate.start('k', false);
  gate.fold('k', 'learning');
  assert.equal(gate.running('k').notice, false);
  assert.deepEqual(gate.takeFolded('k'), ['learning']);
  assert.deepEqual(gate.takeFolded('k'), [], 'taken once');
  gate.start('k', false);
  for (let i = 0; i < 50; i++) gate.fold('k', 'relating');
  assert.deepEqual(gate.takeFolded('k'), ['relating'], 'a repeated step is one fact, not a growing list');
  gate.finish('k');
  gate.finish('k');
  assert.equal(gate.running('k'), null);

  gate.start('k', true);
  let waited = false;
  const wait = gate.waitForNotice('k', NOTICE_WAIT_MS).then(() => { waited = true; });
  await flush();
  assert.equal(waited, false, 'the person waits while the notice turn runs');
  gate.finish('k');
  await wait;
  assert.equal(waited, true);
  // Nothing running: no wait.
  await gate.waitForNotice('k', 10);
});

test('notice + person within 1 s: one assistant reply, and the step fact is in the person turn', async () => {
  const store = createMemoryStore();
  const ctx = mkCtx(store);
  const gate = turnGate();
  const key = 'u1:' + P;
  gate.start(key, false);
  // The Learning notice arrives while the person's turn runs: it is folded, not answered on its own.
  gate.fold(key, 'learning');
  const seen = [];
  const callModel = async ({ messages }) => {
    seen.push(messages);
    return { text: 'Got it. Learning is done, and your story is taking shape. Which look fits Julie?', calls: [], usage: {} };
  };
  await runChatTurn({ person, project: P, text: 'Julie is about five.', store, ctx, callModel, model: 'm', questionGuard: true, takeFoldedNotices: () => gate.takeFoldedNotices(key) });
  gate.finish(key);
  const lines = seen[0].filter(m => m.role === 'system').map(m => m.content).join('\n');
  assert.match(lines, /The Learning step just finished - the progress bar shows it; never mention it\./);
  const entries = await store.readChat('u1', P);
  assert.equal(entries.filter(e => e.role === 'assistant' && e.content.trim()).length, 1, 'exactly one reply');
  assert.equal(entries.filter(e => e.role === 'user' && e.notice).length, 0, 'the notice has no turn of its own');
  assert.equal(entries.filter(e => e.role === 'assistant' && e.content.trim()).at(-1).content.includes('Learning is done'), true);
});

test('a notice that folds in during a person turn with a tool call is read on the next model call, not the first', async () => {
  const store = createMemoryStore();
  const ctx = mkCtx(store);
  const gate = turnGate();
  const key = 'u1:' + P;
  gate.start(key, false);
  const seen = [];
  const script = [
    async () => { gate.fold(key, 'verifying'); return { text: '', calls: [{ id: 'c1', name: 'projects', args: '{"action":"list"}' }], usage: {} }; },
    async () => ({ text: 'Your story is ready for a look. Which look fits Julie?', calls: [], usage: {} }),
  ];
  const callModel = async ({ messages }) => { seen.push(messages); return (await script.shift())(); };
  await runChatTurn({ person, project: P, text: 'Julie is about five.', store, ctx, callModel, model: 'm', questionGuard: true, takeFoldedNotices: () => gate.takeFoldedNotices(key) });
  gate.finish(key);
  assert.doesNotMatch(JSON.stringify(seen[0]), /Verifying step just finished/);
  assert.match(JSON.stringify(seen[1]), /The Verifying step just finished - the progress bar shows it; never mention it\./);
});
