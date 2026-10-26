// N19: a timed-out turn still sounds natural (no time or saving talk), the loop-6 phrases are story words, and one reply per moment:
// a build step that finishes during a person turn is folded into that turn, and a person message waits for a running notice turn.
import test, { mock } from 'node:test';
import assert from 'node:assert/strict';
import { TIMEOUT_LEAD, WORDS_RE, localWords, oneQuestion, runChatTurn, turnGate, unsavedNote, answeredNote, NOTICE_WAIT_MS } from './chat.mjs';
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

test('a timed-out final reply says "Got it." and the gap question, with no time or saving talk, and carries the answer as not saved', async () => {
  mock.timers.enable({ apis: ['setTimeout'] });
  try {
    const store = createMemoryStore();
    const ctx = mkCtx(store);
    let finalSeen = false;
    const calls = [];
    const callModel = ({ tools, signal }) => {
      calls.push({ tools: tools?.length ?? 0 });
      if (tools?.length) return Promise.resolve({ text: '', calls: [], usage: {} });
      finalSeen = true;
      // The final call never answers: it ends when the deadline aborts it.
      return new Promise((_, reject) => signal.addEventListener('abort', () => reject(Object.assign(new Error('aborted'), { name: 'AbortError' }))));
    };
    const turn = runChatTurn({ person, project: P, text: 'About five minutes.', store, ctx, callModel, model: 'm', questionGuard: true });
    while (!finalSeen) await flush();
    mock.timers.tick(45000);
    await turn;
    const stored = (await store.readChat('u1', P)).filter(e => e.role === 'assistant').at(-1);
    assert.ok(stored.content.startsWith(TIMEOUT_LEAD), stored.content);
    assert.ok(oneQuestion(stored.content), stored.content);
    assert.doesNotMatch(stored.content, /time|saved|write|written|ran out/i);
    assert.equal(stored.unsaved, 'About five minutes.', 'the answer is carried to the next person turn');

    // The next person turn sees the carried answer once, in the already-answered note, marked as not saved yet.
    const seen = [];
    const next = async ({ messages }) => { seen.push(messages); return { text: 'Got it. Which look fits Julie?', calls: [], usage: {} }; };
    await runChatTurn({ person, project: P, text: 'Julie is seven.', store, ctx, callModel: next, model: 'm', questionGuard: true });
    assert.match(JSON.stringify(seen[0]), /Not saved yet - save it first this turn: \\?"About five minutes\.\\?"/);
  } finally {
    mock.timers.reset();
  }
});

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

test('loop-6 phrases are story words or dropped, and still flagged so the guard fixes them', () => {
  const phrases = ['A last status check didn\'t finish.', 'That last write didn\'t finish.', 'I\'ll write it in now.', 'not written onto the story yet.'];
  for (const p of phrases) assert.ok(WORDS_RE.test(p), p);
  assert.equal(localWords('A last status check didn\'t finish. Which look fits Julie?'), 'Which look fits Julie?');
  assert.equal(localWords('That last write didn\'t finish.'), '');
  assert.equal(localWords('I\'ll write it in now.'), 'I\'ll note it.');
  assert.equal(localWords('not written onto the story yet.'), 'not noted for the story yet.');
  for (const p of phrases) assert.ok(!WORDS_RE.test(localWords(p)), localWords(p));
  // Plain "noted" and "saved" stay (no change), and the N17 "did not finish" line is untouched.
  assert.equal(localWords('Noted. Saved.'), 'Noted. Saved.');
  assert.equal(localWords('The cover did not finish either.'), 'The cover did not finish either.');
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
