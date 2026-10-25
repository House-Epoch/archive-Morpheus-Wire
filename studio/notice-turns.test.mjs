// Build notices (N1): the card's Approve and each green ticker step reach the chat as a hidden turn, answered once per run and step.
import test from 'node:test';
import assert from 'node:assert/strict';
import { NOTICE_STEPS, PLACE_QUESTION, noticeOf, oneQuestion, runChatTurn, transcript } from './chat.mjs';
import { personTurns as coverTurns } from './chat-tools/create-cover.mjs';
import { personTurns as graphEditTurns } from './skills/graph-edit/index.mjs';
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

test('noticeOf: accepts a run id and a known step, rejects anything else', () => {
  assert.deepEqual(noticeOf({ run: 'pg_abc-1', step: 'learning' }), { key: 'pg_abc-1:learning', step: 'learning' });
  assert.equal(noticeOf({ run: 'pg_abc', step: 'started' }).key, 'pg_abc:started');
  assert.equal(noticeOf({ run: 'pg abc', step: 'learning' }), null, 'a space is not a run id');
  assert.equal(noticeOf({ run: '', step: 'learning' }), null);
  assert.equal(noticeOf({ run: 'pg_1', step: 'done' }), null, 'only the card steps are notices');
  assert.equal(noticeOf({ run: 'pg_1' }), null);
  assert.equal(noticeOf('pg_1'), null);
  assert.deepEqual(NOTICE_STEPS, ['started', 'learning', 'relating', 'verifying', 'complete']);
});

test('a notice turn: the model reads the Studio line, the reply ends in one question, and no person bubble is shown', async () => {
  const store = createMemoryStore();
  const seen = [];
  const script = [{ text: 'Learning is done, your story is taking shape. What look do you want for Julie?', calls: [], usage: {} }];
  const callModel = async ({ messages }) => { seen.push(messages); return script.shift(); };
  const notice = noticeOf({ run: 'pg_1', step: 'learning' });
  await runChatTurn({ person, project: P, text: '', notice, store, ctx: mkCtx(store), callModel, model: 'm', questionGuard: true });
  const last = seen[0].at(-1);
  assert.equal(last.role, 'user');
  assert.match(last.content, /^\[Build notice, from the Studio, not the person\] The Learning step is done/);
  const entries = await store.readChat('u1', P);
  assert.equal(entries[0].role, 'user');
  assert.equal(entries[0].notice, true);
  assert.equal(entries[0].notice_key, 'pg_1:learning');
  const ui = transcript(entries);
  assert.equal(ui.filter(m => m.role === 'user').length, 0, 'the notice is not a person bubble');
  assert.equal(ui.length, 1);
  assert.match(ui[0].content, /\?$/);
});

test('the started notice asks an interview question, not the media type', async () => {
  const store = createMemoryStore();
  const seen = [];
  const callModel = async ({ messages }) => { seen.push(messages); return { text: 'The build has started. What should the look and style feel like?', calls: [], usage: {} }; };
  await runChatTurn({ person, project: P, text: '', notice: noticeOf({ run: 'pg_1', step: 'started' }), store, ctx: mkCtx(store), callModel, model: 'm' });
  assert.match(seen[0].at(-1).content, /look and style/);
  assert.doesNotMatch(seen[0].at(-1).content, /media type/);
});

test('the complete notice asks what we are making: a comic, a storyboard or a video', async () => {
  const store = createMemoryStore();
  const seen = [];
  const callModel = async ({ messages }) => { seen.push(messages); return { text: 'The build is complete. What are we making: a comic, a storyboard or a video?', calls: [], usage: {} }; };
  await runChatTurn({ person, project: P, text: '', notice: noticeOf({ run: 'pg_1', step: 'complete' }), store, ctx: mkCtx(store), callModel, model: 'm' });
  assert.match(seen[0].at(-1).content, /what are we making, a comic, a storyboard or a video\?/);
});

test('a notice reply with no question is rewritten once so the turn ends in one question', async () => {
  const store = createMemoryStore();
  const script = [{ text: 'Verifying is done.', calls: [], usage: {} }, { text: 'Verifying is done. Who is the lead, Julie or Mara?', calls: [], usage: {} }];
  const callModel = async () => script.shift();
  await runChatTurn({ person, project: P, text: '', notice: noticeOf({ run: 'pg_1', step: 'verifying' }), store, ctx: mkCtx(store), callModel, model: 'm', questionGuard: true });
  const entries = await store.readChat('u1', P);
  assert.equal(entries.at(-1).role, 'assistant');
  assert.equal(entries.at(-1).content, 'Verifying is done. Who is the lead, Julie or Mara?');
});

test('a notice is answered once per run and step: a repeat is dropped before any model call', async () => {
  const store = createMemoryStore();
  let calls = 0;
  const callModel = async () => { calls++; return { text: 'Done. What next?', calls: [], usage: {} }; };
  const notice = noticeOf({ run: 'pg_1', step: 'complete' });
  const base = { person, project: P, store, ctx: mkCtx(store), callModel, model: 'm' };
  const first = await runChatTurn({ ...base, text: '', notice });
  assert.equal(first.skipped, undefined);
  const before = (await store.readChat('u1', P)).length;
  const again = await runChatTurn({ ...base, text: '', notice });
  assert.equal(again.skipped, true);
  assert.equal(calls, 1, 'the model was called once');
  assert.equal((await store.readChat('u1', P)).length, before, 'nothing was appended');
  // Another step of the same run is a new answer, and another run is too.
  await runChatTurn({ ...base, text: '', notice: noticeOf({ run: 'pg_1', step: 'learning' }) });
  await runChatTurn({ ...base, text: '', notice: noticeOf({ run: 'pg_2', step: 'complete' }) });
  assert.equal(calls, 3);
});

test('notices are not person turns: the cover and graph-edit counts skip them', async () => {
  const store = createMemoryStore();
  const callModel = async () => ({ text: 'Done. What next?', calls: [], usage: {} });
  await runChatTurn({ person, project: P, text: 'Julie is the lead.', store, ctx: mkCtx(store), callModel, model: 'm' });
  await runChatTurn({ person, project: P, text: '', notice: noticeOf({ run: 'pg_1', step: 'learning' }), store, ctx: mkCtx(store), callModel, model: 'm' });
  await runChatTurn({ person, project: P, text: '', notice: noticeOf({ run: 'pg_1', step: 'relating' }), store, ctx: mkCtx(store), callModel, model: 'm' });
  const ctx = { person, store };
  assert.equal(await coverTurns(ctx, P), 1);
  assert.equal(await graphEditTurns(ctx, P), 1);
});

// The Complete reply in the scorer's run had no "?": the one-question guard must cover notice turns like person turns.
test('a notice reply with no question and a rewrite with none either: the turn ends in exactly one question', async () => {
  const store = createMemoryStore();
  const reply = 'Your story is in. I will match what we already decided before we pick the form.';
  const script = [{ text: reply, calls: [], usage: {} }, { text: reply, calls: [], usage: {} }];
  const callModel = async () => script.shift();
  await runChatTurn({ person, project: P, text: '', notice: noticeOf({ run: 'pg_1', step: 'complete' }), store, ctx: mkCtx(store), callModel, model: 'm', questionGuard: true });
  const last = (await store.readChat('u1', P)).at(-1).content;
  assert.equal((last.match(/\?/g) || []).length, 1);
  assert.equal(oneQuestion(last), true);
  assert.ok(last.startsWith('Your story is in.'), last);
  assert.equal(last.endsWith(PLACE_QUESTION), true, last);
});

test('a notice turn whose last message is empty after a tool call is written by the final call and ends in one question', async () => {
  const store = createMemoryStore();
  const script = [
    { text: 'Your story is in. I will match what we already decided before we pick the form.', calls: [{ id: 'c1', name: 'no_such_tool', args: '{}' }], usage: {} },
    { text: '', calls: [], usage: {} },
    { text: '', calls: [], usage: {} },
  ];
  const callModel = async () => script.shift();
  await runChatTurn({ person, project: P, text: '', notice: noticeOf({ run: 'pg_1', step: 'complete' }), store, ctx: mkCtx(store), callModel, model: 'm', questionGuard: true });
  const entries = await store.readChat('u1', P);
  const replies = entries.filter(e => e.role === 'assistant' && !e.tool_calls && e.content);
  assert.equal(replies.length, 1, 'one written reply after the tool call');
  assert.equal(oneQuestion(replies[0].content), true, replies[0].content);
  assert.equal(replies[0].content, PLACE_QUESTION);
  assert.equal(script.length, 0, 'the final call ran');
});

test('two identical notices 1 s apart: the second is dropped before any model call', async () => {
  const store = createMemoryStore();
  let calls = 0;
  const callModel = async () => { calls++; return { text: 'Done. What next?', calls: [], usage: {} }; };
  const base = { person, project: P, store, ctx: mkCtx(store), callModel, model: 'm' };
  const notice = noticeOf({ run: 'pg_1', step: 'learning' });
  await runChatTurn({ ...base, text: '', notice });
  const after = (await store.readChat('u1', P)).length;
  await new Promise(resolve => setTimeout(resolve, 1000));
  const again = await runChatTurn({ ...base, text: '', notice });
  assert.equal(again.skipped, true);
  assert.equal(calls, 1, 'the model was called once for the two notices');
  assert.equal((await store.readChat('u1', P)).length, after, 'the repeat appended nothing');
});
