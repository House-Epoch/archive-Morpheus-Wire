// N20: a reply never contains its own text twice. A guard retry supersedes the text-only reply it follows, and a repeated sentence is kept once.
import test from 'node:test';
import assert from 'node:assert/strict';
import { runChatTurn, transcript, oneQuestion } from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_julie_opening';
const person = { id: 'u1', email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
// The page's view of the stream: text deltas are appended, a replace swaps the whole suffix it names (as replaceText does).
const pageOf = events => events.reduce((content, [e, d]) => {
  if (e === 'text') return content + d.delta;
  if (e === 'replace' && d.from && content.endsWith(d.from)) return content.slice(0, content.length - d.from.length) + (d.text ?? '');
  return content;
}, '');
const mkCtx = (store, running = () => false) => ({
  person, project: P, store,
  sa: async (name) => (name === 'story_atom_projects' ? ok({ projects: [{ project_id: P, name: 'Julie Opening' }], time_points: 0 }) : ok({})),
  activeBuild: async () => (running() ? { project: P, status: 'running' } : { project: P, status: 'awaiting_approval' }),
  morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_1', project_id: P, status: 'awaiting_approval' }),
  pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
});
// Each fake model call streams its text through onText, as the OpenAI caller does.
const streamed = (onText, text) => { if (onText && text) onText(text); return text; };
const storedAssistant = async store => (await store.readChat('u1', P)).filter(e => e.role === 'assistant');

// The B1 shape: a build_graph-style call, the run flips to running, then the final reply still says Press Approve and has three "?".
const B1_DRAFT = 'Your story is ready. Press Approve on the card to start the build.\n\nWhich tone fits? Which look is closest? Which of those is closest?';
const B1_RETRY = 'Your story is ready. Press Approve on the card to start the build.\n\nWhich of those is closest?';

test('B1 shape: the final reply is stored and shown once, with one question and no Press Approve', async () => {
  const store = createMemoryStore();
  let running = false;
  const events = [];
  let call = 0;
  const callModel = async ({ onText }) => {
    call += 1;
    if (call === 1) return { text: '', calls: [{ id: 'c1', name: 'projects', args: JSON.stringify({ action: 'list' }) }], usage: {} };
    if (call === 2) { running = true; return { text: streamed(onText, B1_DRAFT), calls: [], usage: {} }; }
    return { text: streamed(onText, B1_RETRY), calls: [], usage: {} };
  };
  await runChatTurn({ person, project: P, text: 'Here is my script, build it.', store, ctx: mkCtx(store, () => running), callModel, model: 'm', questionGuard: true, send: (e, d) => events.push([e, d]) });
  const rows = await storedAssistant(store);
  const stored = transcript(await store.readChat('u1', P)).at(-1).content;
  assert.equal(stored.split('Which of those is closest?').length - 1, 1, stored);
  assert.equal((stored.match(/\?/g) || []).length, 1, stored);
  assert.doesNotMatch(stored, /press approve/i);
  assert.ok(oneQuestion(stored), stored);
  // The stored rows hold the same text (the tool-call row has no text of its own).
  assert.equal(rows.map(r => r.content).filter(Boolean).join('\n\n'), stored);
  // The page ends with the same text the store holds.
  assert.equal(pageOf(events), stored);
});

test('a rewrite that returns the original text is stored once, and the local fix swaps the whole reply once', async () => {
  const store = createMemoryStore();
  // The internal word is flagged; the rewrite comes back identical (still flagged), so the local word fix applies to the whole reply.
  const reply = 'Your graph is in. Which look fits?';
  const events = [];
  const callModel = async ({ messages, onText }) => {
    if (messages[0].content.startsWith('Rewrite the reply below')) return { text: streamed(undefined, reply), calls: [], usage: {} };
    return { text: streamed(onText, reply), calls: [], usage: {} };
  };
  await runChatTurn({ person, project: P, text: 'Julie is seventeen.', store, ctx: mkCtx(store), callModel, model: 'm', questionGuard: true, send: (e, d) => events.push([e, d]) });
  const stored = transcript(await store.readChat('u1', P)).at(-1).content;
  assert.equal(stored, 'Your story is in. Which look fits?');
  assert.equal(pageOf(events), stored);
  assert.equal(events.filter(([e]) => e === 'replace').length, 1);
});

test('a rewrite replace carries the whole reply, and the page ends with the stored text', async () => {
  const store = createMemoryStore();
  const reply = 'Your story is in. Which look fits? Which tone is it?';
  const fixed = 'Your story is in. Which look fits?';
  const events = [];
  const callModel = async ({ messages, onText }) => {
    if (messages[0].content.startsWith('Rewrite the reply below')) return { text: fixed, calls: [], usage: {} };
    return { text: streamed(onText, reply), calls: [], usage: {} };
  };
  await runChatTurn({ person, project: P, text: 'Julie is seventeen.', store, ctx: mkCtx(store), callModel, model: 'm', questionGuard: true, send: (e, d) => events.push([e, d]) });
  const replace = events.find(([e]) => e === 'replace');
  assert.ok(replace, 'a replace event is sent');
  assert.equal(replace[1].from, reply);
  assert.equal(replace[1].text, fixed);
  const stored = transcript(await store.readChat('u1', P)).at(-1).content;
  assert.equal(stored, fixed);
  assert.equal(pageOf(events), fixed);
});

test('a sentence of 25 characters or more that repeats in one reply is kept once (first occurrence)', async () => {
  const store = createMemoryStore();
  // A statement repeated (not a question, so the one-question rule does not touch it), then one closing question.
  const dup = 'Your story is being built now.';
  const reply = `The story is in. ${dup}\n\n${dup}\n\nWhich of those is closest?`;
  const events = [];
  const callModel = async ({ onText }) => ({ text: streamed(onText, reply), calls: [], usage: {} });
  await runChatTurn({ person, project: P, text: 'Julie is seventeen.', store, ctx: mkCtx(store), callModel, model: 'm', questionGuard: true, send: (e, d) => events.push([e, d]) });
  const stored = transcript(await store.readChat('u1', P)).at(-1).content;
  assert.equal(stored.split(dup).length - 1, 1, stored);
  assert.ok(oneQuestion(stored), stored);
  assert.equal(pageOf(events), stored);
});
