// N23: no self-narration about saving (the loop-8 quotes are dropped or mapped), and a timed-out notice turn says its step.
import test, { mock } from 'node:test';
import assert from 'node:assert/strict';
import { MAKING_QUESTION, NOTICE_LEAD, WORDS_RE, localWords, noticeOf, oneQuestion, runChatTurn } from './chat.mjs';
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

// The loop-8 quotes (runs/nc-8.report.md, items 4, 5, 8 and 9), each a whole reply or a sentence in one.
const QUOTES = [
  'Julie\'s description didn\'t stick that time, so I\'m holding it again.',
  'The kitchen is noted, since the last save didn\'t stick.',
  'The cover check shows a finished story.',
  'Opening the project didn\'t finish, so that isn\'t saved yet.',
];

test('the loop-8 self-narration is flagged by the word guard', () => {
  for (const q of QUOTES) assert.ok(WORDS_RE.test(q), q);
});

test('a sentence about the chat\'s own saving work is dropped; the other sentences stay', () => {
  for (const q of QUOTES) {
    const out = localWords(q);
    assert.equal(out, '', `dropped whole: ${q}`);
    assert.doesNotMatch(out, WORDS_RE);
  }
  const mixed = localWords('Your story is ready. The cover check shows a finished story. Which look fits Julie?');
  assert.equal(mixed, 'Your story is ready. Which look fits Julie?');
  assert.doesNotMatch(mixed, WORDS_RE);
});

test('plain "noted" and "saved" are kept when they are true', () => {
  const plain = 'The lighthouse look is noted, and the cover is saved. Which place fits?';
  assert.equal(localWords(plain), plain);
  assert.ok(!WORDS_RE.test(plain));
});

test('NOTICE_LEAD: each step line is plain, with no build words; the build steps have none (EJ: never announced)', () => {
  for (const step of ['learning', 'relating', 'verifying']) assert.equal(NOTICE_LEAD[step], '', step);
  for (const [step, line] of Object.entries(NOTICE_LEAD).filter(([, l]) => l !== '')) {
    assert.match(line, /\.$/, step);
    assert.doesNotMatch(line, /\bbuild\b|\bbuilt\b|\bnode\b|\bgraph\b/i, step);
  }
  assert.deepEqual(Object.keys(NOTICE_LEAD).filter(s => NOTICE_LEAD[s] !== ''), ['started', 'complete', 'open', 'skill-success', 'skill-pending', 'skill-failure']);
  assert.equal(NOTICE_LEAD.complete, 'Your story is complete.');
});

test('Complete notice + timed-out final call -> the reply starts with the step line and ends with the making question', async () => {
  mock.timers.enable({ apis: ['setTimeout'] });
  try {
    const store = createMemoryStore();
    const ctx = mkCtx(store);
    let finalSeen = false;
    const callModel = ({ tools, signal }) => {
      if (tools?.length) return Promise.resolve({ text: '', calls: [], usage: {} });
      finalSeen = true;
      // The final call never answers: it ends when the deadline aborts it.
      return new Promise((_, reject) => signal.addEventListener('abort', () => reject(Object.assign(new Error('aborted'), { name: 'AbortError' }))));
    };
    const turn = runChatTurn({ person, project: P, text: '', notice: noticeOf({ run: 'pg_1', step: 'complete' }), store, ctx, callModel, model: 'm', questionGuard: true });
    while (!finalSeen) await flush();
    mock.timers.tick(45000);
    await turn;
    const stored = (await store.readChat('u1', P)).filter(e => e.role === 'assistant').at(-1);
    assert.ok(stored.content.startsWith('Your story is complete.'), stored.content);
    assert.ok(stored.content.endsWith(MAKING_QUESTION), stored.content);
    assert.ok(oneQuestion(stored.content), stored.content);
    assert.equal(stored.unsaved, undefined, 'a notice carries no person answer');
  } finally {
    mock.timers.reset();
  }
});
