// N23: no self-narration about saving (the loop-8 quotes are dropped or mapped), and a timed-out notice turn says its step.
import test, { mock } from 'node:test';
import assert from 'node:assert/strict';
import { MAKING_QUESTION, NOTICE_LEAD, WORDS_RE, noticeOf, oneQuestion, runChatTurn } from './chat.mjs';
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

test('NOTICE_LEAD: each step line is plain, with no build words; the build steps have none (EJ: never announced)', () => {
  for (const step of ['learning', 'relating', 'verifying']) assert.equal(NOTICE_LEAD[step], '', step);
  for (const [step, line] of Object.entries(NOTICE_LEAD).filter(([, l]) => l !== '')) {
    assert.match(line, /\.$/, step);
    assert.doesNotMatch(line, /\bbuild\b|\bbuilt\b|\bnode\b|\bgraph\b/i, step);
  }
  assert.deepEqual(Object.keys(NOTICE_LEAD).filter(s => NOTICE_LEAD[s] !== ''), ['started', 'complete', 'open', 'skill-success', 'skill-pending', 'skill-failure']);
  assert.equal(NOTICE_LEAD.complete, 'Your story is complete.');
});

